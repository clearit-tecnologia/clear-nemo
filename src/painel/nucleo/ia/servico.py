"""`ServicoIA`: ponto de entrada único das features para o LLM (plano 002 §6.4, ADR-17, ADR-18).

Fluxo de `executar`:

1. prompt e schema por nome e versão vindos de `ConfigTarefas`, conferidos contra `nucleo.ia_artefato`;
2. privacidade (P4): texto de norma mascarado; contexto da ClearIT com CNPJ/CPF recusado;
3. renderização com `string.Template` (`$variavel`; `$$` para um `$` literal, ex.: `R$$`) e
   especialização do schema (enums dinâmicos), cujo SHA-256 é registrado;
4. chamada ao adaptador e registro em `nucleo.ia_chamada` numa **transação própria** (sobrevive ao
   rollback do trabalho), com entrada renderizada e saída bruta em `nucleo.arquivo`;
5. validação pelo modelo pydantic (`extra="forbid"`). Saída inválida vira
   `FalhaTemporaria("saida_invalida")` e **nunca** é consertada (P2).

Formato do prompt: o arquivo pode ter as seções `### SISTEMA` e `### USUÁRIO`, cada uma numa
linha sozinha; sem elas, o texto inteiro vai como uma única mensagem `user`.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
import string
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from painel.nucleo import logs
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.fila import FalhaTemporaria
from painel.nucleo.ia import artefatos
from painel.nucleo.ia.adaptador import AdaptadorLLM, entrada_canonica, json_canonico
from painel.nucleo.ia.artefatos import RECURSOS_IA, Artefato, ArtefatoInvalido
from painel.nucleo.ia.configuracao import ConfigTarefas
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from painel.nucleo.ia.tipos import (
    IAIndisponivel,
    IATimeout,
    M,
    Mensagem,
    PedidoEstruturado,
    RespostaBruta,
    SaidaValidada,
)
from painel.nucleo.tempo import Relogio

log = logging.getLogger(__name__)

SEED_BASE = 42
_SECAO = re.compile(r"^###[ \t]+(SISTEMA|USUÁRIO)[ \t]*$", re.MULTILINE)
_PAPEL = {"SISTEMA": "system", "USUÁRIO": "user"}


_MARCADOR_SECAO = re.compile(r"(?m)^([ \t]*)#{3,}[ \t]*")


def montar_mensagens(texto: str) -> list[Mensagem]:
    partes = _SECAO.split(texto)
    if len(partes) == 1:
        return [Mensagem("user", texto.strip())]
    if partes[0].strip():
        raise ArtefatoInvalido("prompt com texto antes da primeira seção ### SISTEMA/### USUÁRIO")
    return [Mensagem(_PAPEL[secao], corpo.strip()) for secao, corpo in zip(partes[1::2], partes[2::2], strict=True)]


def _resumo_validacao(erro: ValidationError) -> str:
    """Resumo do erro sem repetir a entrada (pode conter texto de norma)."""
    itens = erro.errors(include_input=False, include_url=False)
    partes = [f"{'.'.join(str(p) for p in e['loc']) or '(raiz)'}: {e['msg']}" for e in itens[:3]]
    resto = f" (+{len(itens) - 3})" if len(itens) > 3 else ""
    return f"{len(itens)} erro(s) de validação: " + "; ".join(partes) + resto


class ServicoIA:
    def __init__(
        self,
        adaptador: AdaptadorLLM,
        con_factory: Callable[[], psycopg.Connection],
        armazenamento: Armazenamento,
        relogio: Relogio,
        tarefas: ConfigTarefas,
        guarda: GuardaPrivacidade,
        raiz_recursos: Path = RECURSOS_IA,
    ) -> None:
        self.adaptador = adaptador
        self._con_factory = con_factory
        self.armazenamento = armazenamento
        self.relogio = relogio
        self.tarefas = tarefas
        self.guarda = guarda
        self.raiz_recursos = Path(raiz_recursos)
        self._registrados: dict[tuple[str, str, int], tuple[int, Artefato]] | None = None
        self._trava = threading.Lock()

    # ---- artefatos ---------------------------------------------------------------------------

    def registrar_artefatos(self) -> None:
        """Registra prompts e schemas do repositório; mesma versão com hash diferente → erro."""
        lidos = artefatos.ler(self.raiz_recursos)
        with self._con_factory() as con, con.transaction():
            ids = artefatos.registrar(con, lidos)
        with self._trava:
            self._registrados = {(a.tipo, a.nome, a.versao): (ids[(a.tipo, a.nome, a.versao)], a) for a in lidos}
        log.info("artefatos de IA registrados", extra={"quantidade": len(lidos)})

    def _artefato(self, tipo: str, nome: str, versao: int) -> tuple[int, Artefato]:
        if self._registrados is None:
            self.registrar_artefatos()
        assert self._registrados is not None
        try:
            return self._registrados[(tipo, nome, versao)]
        except KeyError:
            raise ArtefatoInvalido(
                f"{tipo} {nome} v{versao} não existe em {self.raiz_recursos} (configurado em ia.yaml)"
            ) from None

    # ---- execução ----------------------------------------------------------------------------

    def executar(
        self,
        tarefa: str,
        *,
        texto_norma: dict[str, str],
        contexto: dict[str, str],
        Modelo: type[M],
        especializar: Callable[[dict], dict] | None = None,
        tentativa: int = 1,
    ) -> SaidaValidada[M]:
        if tentativa < 1:
            raise ValueError("tentativa começa em 1")
        if Modelo.model_config.get("extra") != "forbid":
            raise TypeError(f"{Modelo.__name__} precisa de model_config extra='forbid' (ADR-17)")
        repetidas = set(texto_norma) & set(contexto)
        if repetidas:
            raise ValueError(f"variáveis em texto_norma e contexto ao mesmo tempo: {sorted(repetidas)}")

        cfg = self.tarefas.tarefa(tarefa)
        prompt_id, prompt = self._artefato("prompt", cfg.prompt.nome, cfg.prompt.versao)
        schema_id, schema_art = self._artefato("schema", cfg.schema_.nome, cfg.schema_.versao)

        # P4: contexto da ClearIT recusado com CNPJ/CPF; texto de norma mascarado.
        for nome, valor in contexto.items():
            self.guarda.exigir_limpo(nome, valor)
        enviado: dict[str, str] = {}
        mascaras = {"cnpj": 0, "cpf": 0}
        for nome, valor in texto_norma.items():
            # Injeção de prompt vinda da norma (auditoria de 26/11): uma linha "### SISTEMA" no PDF não pode virar
            # uma mensagem de sistema. Marcadores de seção no texto externo são neutralizados antes da montagem.
            valor = _MARCADOR_SECAO.sub(lambda m: m.group(1) + "# ", valor)
            m = self.guarda.mascarar_norma(valor)
            enviado[nome] = m.texto
            mascaras["cnpj"] += m.cnpj
            mascaras["cpf"] += m.cpf

        try:
            renderizado = string.Template(prompt.conteudo).substitute(enviado | contexto)
        except KeyError as erro:
            raise ValueError(
                f"variável {erro.args[0]!r} do prompt {prompt.nome} v{prompt.versao} não informada"
            ) from None
        except ValueError as erro:
            raise ArtefatoInvalido(f"prompt {prompt.nome} v{prompt.versao} com '$' inválido ({erro})") from None
        mensagens = montar_mensagens(renderizado)

        schema = json.loads(schema_art.conteudo)
        if especializar is not None:
            schema = especializar(copy.deepcopy(schema))
            if not isinstance(schema, dict):
                raise TypeError("especializar precisa devolver o schema (dict)")
        # O schema especializado pode carregar dados do perfil (enums): mesma guarda do contexto.
        self.guarda.exigir_limpo("schema especializado", json_canonico(schema).decode("utf-8"))
        schema_sha = hashlib.sha256(json_canonico(schema)).hexdigest()

        temperatura = 0.0 if tentativa == 1 else self.tarefas.nova_tentativa_temperatura
        seed = SEED_BASE if tentativa == 1 else SEED_BASE + tentativa
        pedido = PedidoEstruturado(
            tarefa=tarefa,
            mensagens=mensagens,
            json_schema=schema,
            max_tokens=cfg.max_tokens_saida,
            timeout_s=cfg.timeout_s,
            temperatura=temperatura,
            seed=seed,
        )
        parametros: dict[str, Any] = {
            "temperatura": temperatura,
            "seed": seed,
            "max_tokens": cfg.max_tokens_saida,
            "timeout_s": cfg.timeout_s,
            "tentativa": tentativa,
            "mascaras": mascaras,
        }
        registro = {
            "tarefa": tarefa,
            "prompt_id": prompt_id,
            "schema_id": schema_id,
            "schema_sha": schema_sha,
            "entrada": entrada_canonica(mensagens, schema),
            "parametros": parametros,
        }

        t0 = time.monotonic()
        try:
            resposta = self.adaptador.gerar_estruturado(pedido)
        except IATimeout as erro:
            id_ = self._registrar(registro, None, "timeout", t0)
            raise self._falha("timeout", f"LLM passou de {cfg.timeout_s} s ({erro})", id_) from erro
        except IAIndisponivel as erro:
            id_ = self._registrar(registro, None, "indisponivel", t0)
            raise self._falha("indisponivel", logs.higienizar(str(erro)), id_) from erro
        except Exception as erro:
            parametros["erro"] = type(erro).__name__
            self._registrar(registro, None, "erro", t0)
            raise

        try:
            dados = Modelo.model_validate_json(resposta.texto)
        except ValidationError as erro:
            resumo = _resumo_validacao(erro)
            parametros["validacao"] = resumo
            id_ = self._registrar(registro, resposta, "invalida", t0)
            raise self._falha("saida_invalida", resumo, id_) from None
        id_ = self._registrar(registro, resposta, "valida", t0)
        return SaidaValidada(
            dados=dados,
            ia_chamada_id=id_,
            adaptador=self.adaptador.nome,
            modelo=resposta.modelo,
            prompt_versao=prompt.versao,
            schema_versao=schema_art.versao,
            texto_enviado=enviado,
        )

    @staticmethod
    def _falha(causa: str, detalhe: str, ia_chamada_id: int) -> FalhaTemporaria:
        falha = FalhaTemporaria(causa, detalhe)
        falha.ia_chamada_id = ia_chamada_id  # type: ignore[attr-defined]  # para trabalho_tentativa
        return falha

    def _registrar(self, r: dict[str, Any], resposta: RespostaBruta | None, resultado: str, t0: float) -> int:
        """Grava `nucleo.ia_chamada` em transação própria (não depende do trabalho que chamou)."""
        duracao = resposta.duracao_ms if resposta is not None else int((time.monotonic() - t0) * 1000)
        nome = self.adaptador.nome
        parametros = dict(r["parametros"])
        if getattr(self.adaptador, "espiao", False):
            parametros["espiao"] = True
        with self._con_factory() as con, con.transaction():
            entrada = self.armazenamento.salvar(con, r["entrada"], tipo_mime="application/json")
            saida = None
            if resposta is not None:
                saida = self.armazenamento.salvar(con, resposta.texto.encode("utf-8"), tipo_mime="text/plain")
            linha = con.execute(
                """INSERT INTO nucleo.ia_chamada (tarefa, adaptador, modelo, modelo_sha256, prompt_id, schema_id,
                     schema_especializado_sha256, entrada_sha256, saida_sha256, tokens_entrada, tokens_saida,
                     duracao_ms, resultado, parametros, criado_em)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (
                    r["tarefa"],
                    nome,
                    resposta.modelo if resposta else getattr(self.adaptador, "modelo", None),
                    resposta.modelo_sha256 if resposta else getattr(self.adaptador, "modelo_sha256", None),
                    r["prompt_id"],
                    r["schema_id"],
                    r["schema_sha"],
                    entrada,
                    saida,
                    resposta.tokens_entrada if resposta else None,
                    resposta.tokens_saida if resposta else None,
                    max(duracao, 0),
                    resultado,
                    Jsonb(parametros),
                    self.relogio.agora(),
                ),
            ).fetchone()
        id_ = linha["id"] if isinstance(linha, dict) else linha[0]
        nivel = logging.INFO if resultado == "valida" else logging.WARNING
        log.log(
            nivel,
            "chamada de IA registrada",
            extra={
                "ia_chamada": id_,
                "tarefa": r["tarefa"],
                "adaptador": nome,
                "resultado": resultado,
                "duracao_ms": duracao,
            },
        )
        return id_
