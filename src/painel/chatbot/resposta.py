"""Resposta a uma pergunta (spec 007 §5.2; plano 007 §4 e §7.4; versão da demo de 01/12/2026).

`responder` faz, nesta ordem: máscara (D007-08) → intenções (SVRS, cálculo) → busca → [IA] → validação → gravação.

A "IA" da demo é o **gerador extrativo**: o código monta o JSON da resposta a partir dos trechos recuperados (a frase
mais aderente à pergunta dos trechos [1] e [2]) e o entrega ao `ServicoIA.executar("chat_resposta", ...)` por
um `AdaptadorFixo` criado para esta pergunta. Assim a chamada fica em `nucleo.ia_chamada` e passa pela validação
pydantic como qualquer saída de LLM; trocar pelo modelo real é trocar o adaptador.
Sem trecho recuperado, a IA não é chamada (CA007-02).
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel, ConfigDict, Field

from painel.chatbot import ConfigChatbot, embeddings, fatiador, intencao, persistencia, sinais
from painel.chatbot import busca as cbusca
from painel.chatbot.busca import TrechoRecuperado
from painel.chatbot.embeddings import Embedder
from painel.nucleo import texto as ntexto
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.fila import FalhaTemporaria
from painel.nucleo.ia.configuracao import ConfigTarefas
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from painel.nucleo.tempo import Relogio

log = logging.getLogger(__name__)

TAREFA = "chat_resposta"
FRASES_EXTRATIVAS = 2
INSTRUCAO_CALCULO = "A pergunta pede cálculo. Não calcule; apenas indique as regras aplicáveis presentes nos trechos."

Resultado = Literal[
    "respondida",
    "sem_base_limiar",
    "sem_base_oficial",
    "substituida_citacao",
    "substituida_calculo",
    "sem_base_modelo",
    "tabela_svrs",
    "erro",
]


# ---- saída do modelo (schema chat_resposta v1) -----------------------------------------------------------------


class FraseChat(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    texto: str = Field(min_length=1, max_length=600)
    citacoes: list[int] = Field(min_length=1, max_length=4)


class SaidaChat(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    tipo: Literal["resposta", "sem_base"]
    frases: list[FraseChat] = Field(max_length=12)


def especializar(k: int) -> Callable[[dict], dict]:
    """Citações só em 1..k (CA007-03 também é conferido por código: o `fixo` não tem gramática)."""

    def aplicar(schema: dict) -> dict:
        schema["$defs"]["FraseChat"]["properties"]["citacoes"]["items"] = {
            "type": "integer",
            "enum": list(range(1, k + 1)),
        }
        return schema

    return aplicar


# ---- gerador extrativo -----------------------------------------------------------------------------------------

Gerador = Callable[[list[TrechoRecuperado], list[str]], str]


def _pontos(frase: str, lexemas: list[str]) -> int:
    """Quantos lexemas da pergunta aparecem como início de palavra da frase (sem acento e sem caixa)."""
    palavras = intencao.dobrar(frase).split()
    return sum(1 for lx in lexemas if any(p.lstrip("(\"'").startswith(lx) for p in palavras))


def melhor_frase(texto: str, lexemas: list[str]) -> str:
    """A frase do trecho com mais lexemas da pergunta; empate (ou sem lexemas) → a primeira."""
    fs = fatiador.frases(texto) or [fatiador.primeira_frase(texto)]
    return max(fs, key=lambda f: (_pontos(f, lexemas), -fs.index(f)))


def gerar_extrativo(trechos: list[TrechoRecuperado], lexemas: list[str]) -> str:
    """JSON `chat_resposta` com a frase mais aderente à pergunta de cada um dos primeiros trechos (1 ou 2 frases),
    cada uma citando o seu trecho. Não inventa texto: toda frase é cópia literal de um trecho recuperado."""
    frases: list[dict[str, Any]] = []
    vistas: set[str] = set()
    for n, t in enumerate(trechos, start=1):
        frase = melhor_frase(t.texto, lexemas)[:600]
        chave = ntexto.normalizar_para_comparacao(frase)
        if not frase or chave in vistas:
            continue
        vistas.add(chave)
        frases.append({"texto": frase, "citacoes": [n]})
        if len(frases) >= FRASES_EXTRATIVAS:
            break
    if not frases:
        return json.dumps({"tipo": "sem_base", "frases": []}, ensure_ascii=False)
    return json.dumps({"tipo": "resposta", "frases": frases}, ensure_ascii=False)


# ---- validação pós-resposta (plano 007 §7.4) ----------------------------------------------------------------------

_MARCADOR = re.compile(r"\s*\[\d+(?:\s*,\s*\d+)*\]")
_MONETARIO = re.compile(r"r\$|\breais\b|\d\s*(mil|milh[oõ]es|bilh[oõ]es)\b", re.IGNORECASE)
_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")


@dataclass(frozen=True)
class Validacao:
    resultado: Resultado
    frases: list[dict[str, Any]]
    motivo: str | None = None


def validar(saida: SaidaChat, trechos: list[TrechoRecuperado]) -> Validacao:
    k = len(trechos)
    if saida.tipo == "sem_base":
        return Validacao("sem_base_modelo", [], "o modelo respondeu sem_base")
    if not saida.frases:
        return Validacao("substituida_citacao", [], "resposta sem frases")
    frases = []
    for f in saida.frases:
        if not f.citacoes:
            return Validacao("substituida_citacao", [], "frase sem citação")
        fora = [n for n in f.citacoes if not 1 <= n <= k]
        if fora:
            return Validacao("substituida_citacao", [], f"citação fora de 1..{k}: {fora}")
        texto = _MARCADOR.sub("", f.texto).strip()  # as referências [n] saem de `citacoes` (contrato do template)
        if not texto:
            return Validacao("substituida_citacao", [], "frase vazia")
        if _MONETARIO.search(texto):
            return Validacao("substituida_calculo", [], "valor monetário na resposta")
        citados = " ".join(ntexto.normalizar_para_comparacao(trechos[n - 1].texto) for n in f.citacoes)
        ausentes = [x for x in _NUMERO.findall(texto) if x not in citados]
        if ausentes:
            return Validacao("substituida_calculo", [], "número ausente dos trechos citados")
        frases.append({"texto": texto, "citacoes": sorted(set(f.citacoes))})
    return Validacao("respondida", frases)


# ---- resposta ------------------------------------------------------------------------------------------------


class PerguntaInvalida(ValueError):
    """Pergunta vazia ou acima do limite de caracteres (mensagem pronta para a tela)."""


class _MesmaConexao:
    """`con_factory` do `ServicoIA` que devolve a conexão da requisição sem fechá-la (a `ia_chamada` entra numa
    transação ou savepoint dela)."""

    def __init__(self, con: psycopg.Connection) -> None:
        self.con = con

    def __call__(self) -> _MesmaConexao:
        return self

    def __enter__(self) -> psycopg.Connection:
        return self.con

    def __exit__(self, *exc: object) -> Literal[False]:
        return False


@dataclass
class Dependencias:
    con: psycopg.Connection
    armazenamento: Any
    relogio: Relogio
    ambiente: str
    cfg: ConfigChatbot
    tarefas: ConfigTarefas
    embedder: Embedder | None
    gerador: Gerador = gerar_extrativo


@dataclass
class RespostaChat:
    pergunta_id: UUID | None
    pergunta: str
    resultado: Resultado
    pedido_calculo: bool
    mensagens_fixas: list[str]
    link_svrs: str | None
    frases: list[dict[str, Any]]
    citacoes: list[dict[str, Any]]
    sinais: list[dict[str, Any]]
    total_ms: int
    chamadas_ia: int = 0
    mascaras: dict[str, int] = field(default_factory=dict)

    def para_template(self) -> dict[str, Any]:
        return {
            "resultado": self.resultado,
            "mensagens_fixas": self.mensagens_fixas,
            "link_svrs": self.link_svrs,
            "frases": self.frases,
            "citacoes": self.citacoes,
            "sinais": self.sinais,
            "total_ms": self.total_ms,
        }


def _citacao(n: int, t: TrechoRecuperado) -> dict[str, Any]:
    return {
        "n": n,
        "fonte_nome": t.fonte_nome or "Fonte oficial",
        "titulo": t.titulo,
        "item_href": t.url,
        "capturado_em": t.capturado_em,
        "pagina": t.pagina,
        "trecho": t.texto,
    }


def _trechos_prompt(trechos: list[TrechoRecuperado]) -> str:
    blocos = []
    for n, t in enumerate(trechos, start=1):
        cab = [f"[{n}] {t.fonte_nome or 'Fonte oficial'}", t.titulo]
        if t.capturado_em:
            cab.append(f"capturado em {t.capturado_em:%d/%m/%Y}")
        if t.pagina:
            cab.append(f"p. {t.pagina}")
        blocos.append(" · ".join(cab) + "\n" + t.texto)
    return "\n\n".join(blocos)


def _sinal_dict(s: sinais.Sinal) -> dict[str, Any]:
    url = s.url if s.url and re.match(r"^https?://", s.url) else None
    return {"titulo": s.titulo, "fonte_nome": s.fonte_nome, "publicado_em": s.publicado_em, "url": url}


def responder(dep: Dependencias, pergunta: str, autor: persistencia.Autor) -> RespostaChat:
    t0 = time.monotonic()
    cfg = dep.cfg
    m = cfg.mensagens
    bruta = (pergunta or "").strip()
    if not bruta:
        raise PerguntaInvalida("Escreva a pergunta.")
    if len(bruta) > cfg.pergunta.max_caracteres:
        raise PerguntaInvalida(f"A pergunta tem {len(bruta)} caracteres; o limite é {cfg.pergunta.max_caracteres}.")

    # D007-08: máscara antes de qualquer uso; só a versão mascarada segue (busca, prompt, gravação, tela).
    mascarado = GuardaPrivacidade().mascarar_norma(bruta)
    texto = mascarado.texto
    mascaras = {"cnpj": mascarado.cnpj, "cpf": mascarado.cpf}
    aviso_privacidade = [m.privacidade] if (mascarado.cnpj or mascarado.cpf) else []
    intento = intencao.reconhecer(texto, cfg)

    fixas: list[str] = []
    frases: list[dict[str, Any]] = []
    trechos: list[TrechoRecuperado] = []
    lista_sinais: list[dict[str, Any]] = []
    link_svrs = None
    motivo = None
    saida_ia: dict[str, Any] = {}
    chamadas = 0
    citados: set[int] = set()
    geracao_id = embeddings.geracao(dep.con, dep.embedder, cfg.fatiador.versao) if dep.embedder else None

    if intento.tabelas_svrs:
        resultado: Resultado = "tabela_svrs"
        fixas = [m.tabelas_svrs]
        link_svrs = cfg.tabelas_svrs.link
    else:
        lex, trechos = cbusca.buscar(dep.con, intento.texto_busca, cfg, dep.embedder)
        lista_sinais = [_sinal_dict(s) for s in sinais.buscar(dep.con, lex, cfg)]
        if not trechos:
            resultado = "sem_base_oficial" if lista_sinais else "sem_base_limiar"
            fixas = [m.sem_base_oficial if lista_sinais else m.sem_base]
            if intento.pedido_calculo:
                fixas.insert(0, m.calculo_sem_regras)
        else:
            resultado, frases, motivo, saida_ia = _gerar(dep, texto, intento, trechos, lex)
            chamadas = 1
            if resultado == "respondida":
                citados = {n for f in frases for n in f["citacoes"]}
                if intento.pedido_calculo:
                    fixas = [m.calculo]
            elif resultado == "substituida_calculo":
                fixas = [m.calculo_sem_regras, m.sem_base]
            elif resultado == "erro":
                fixas = [m.erro]
            else:
                fixas = [m.sem_base]
                if intento.pedido_calculo:
                    fixas.insert(0, m.calculo_sem_regras)
    fixas += aviso_privacidade

    total_ms = int((time.monotonic() - t0) * 1000)
    registro = persistencia.Registro(
        autor=autor,
        texto=texto,
        mascaras=mascaras,
        resultado=resultado,
        pedido_calculo=intento.pedido_calculo,
        mensagens_fixas=fixas,
        frases=frases,
        sinais=[s | {"publicado_em": s["publicado_em"].isoformat() if s["publicado_em"] else None}
                for s in lista_sinais],
        link_svrs=link_svrs,
        motivo_substituicao=motivo,
        ia_chamada_id=saida_ia.get("ia_chamada_id"),
        geracao_id=geracao_id,
        adaptador=saida_ia.get("adaptador"),
        modelo=saida_ia.get("modelo"),
        prompt_versao=saida_ia.get("prompt_versao"),
        schema_versao=saida_ia.get("schema_versao"),
        config_sha256=cfg.sha256,
        total_ms=total_ms,
        criado_em=dep.relogio.agora(),
        recuperados=[
            persistencia.Recuperado(n, t.trecho_id, t.cobertura, t.similaridade, t.rank_texto, t.rank_vetor, t.rrf,
                                    n in citados)
            for n, t in enumerate(trechos, start=1)
        ],
    )  # fmt: skip
    pergunta_id = persistencia.gravar(dep.con, registro)
    log.info(
        "pergunta ao chatbot respondida",
        extra={"resultado": resultado, "recuperados": len(trechos), "chamadas_ia": chamadas, "total_ms": total_ms},
    )
    return RespostaChat(
        pergunta_id=pergunta_id,
        pergunta=texto,
        resultado=resultado,
        pedido_calculo=intento.pedido_calculo,
        mensagens_fixas=fixas,
        link_svrs=link_svrs,
        frases=frases,
        citacoes=[_citacao(n, t) for n, t in enumerate(trechos, start=1)],
        sinais=lista_sinais,
        total_ms=total_ms,
        chamadas_ia=chamadas,
        mascaras=mascaras,
    )


def _gerar(
    dep: Dependencias, texto: str, intento: intencao.Intencao, trechos: list[TrechoRecuperado], lex: list[str]
) -> tuple[Resultado, list[dict[str, Any]], str | None, dict[str, Any]]:
    """Uma chamada ao `ServicoIA` (um serviço por pergunta) + validação pós-resposta."""
    from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
    from painel.nucleo.ia.servico import ServicoIA

    try:
        adaptador = AdaptadorFixo(ambiente=dep.ambiente, respostas=[dep.gerador(trechos, lex)])
    except ConfiguracaoInvalida as erro:
        log.error("chatbot sem gerador de resposta", extra={"erro": str(erro)})
        return "erro", [], "gerador indisponível neste ambiente", {}
    servico = ServicoIA(adaptador, _MesmaConexao(dep.con), dep.armazenamento, dep.relogio, dep.tarefas,
                        GuardaPrivacidade())  # fmt: skip
    try:
        s = servico.executar(
            TAREFA,
            texto_norma={"trechos": _trechos_prompt(trechos), "pergunta": texto},
            contexto={"instrucao_calculo": INSTRUCAO_CALCULO if intento.pedido_calculo else ""},
            Modelo=SaidaChat,
            especializar=especializar(len(trechos)),
        )
    except FalhaTemporaria as erro:
        info = {"ia_chamada_id": getattr(erro, "ia_chamada_id", None), "adaptador": adaptador.nome}
        if erro.causa == "saida_invalida":
            return "sem_base_modelo", [], "saída fora do schema", info
        return "erro", [], f"IA: {erro.causa}", info
    info = {
        "ia_chamada_id": s.ia_chamada_id,
        "adaptador": s.adaptador,
        "modelo": s.modelo,
        "prompt_versao": s.prompt_versao,
        "schema_versao": s.schema_versao,
    }
    v = validar(s.dados, trechos)
    return v.resultado, v.frases, v.motivo, info
