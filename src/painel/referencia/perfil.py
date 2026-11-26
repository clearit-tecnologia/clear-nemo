"""Perfil Fiscal versionado (spec 003 §5.1, plano 003 §5.1, ADR-24; RF14).

- `DocumentoPerfil`: modelo pydantic (`extra="forbid"`) que é a fonte da verdade do formato. Erros saem em
  pt-BR com o caminho do campo (`temas[3].palavras_chave: informe ao menos uma palavra-chave`).
- `nova_versao`: só administradora, justificativa obrigatória, concorrência otimista por `numero_base`,
  auditoria com antes/depois e evento `perfil.nova_versao`, tudo na mesma transação. Tema existente nunca
  some: só pode passar a `ativo: false` (D003-13).
- `LeitorPerfil`: porta de leitura usada pela 002, 004, 005 e 008. Sem versão gravada -> `PerfilAusente`
  (falha alta, Princípio 5). Versão gravada que não passa na validação ou no SHA-256 -> `PerfilCorrompido`
  (não se resolve esperando: exige correção por uma nova versão).

`referencia.perfil_versao` é imutável (Princípio 7): editar é sempre gravar a versão N+1 inteira.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import TYPE_CHECKING, Annotated, Any, Literal

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, ValidationError, model_validator

from painel.coleta.termos import sem_acento
from painel.nucleo import auditoria, eventos
from painel.nucleo.eventos.esquemas import PerfilNovaVersao
from painel.referencia.acesso import exigir_administradora, exigir_texto_livre_seguro

if TYPE_CHECKING:  # importar painel.classificacao registra as tarefas da 002; por isso o import é sob demanda
    from painel.classificacao import regras

FORMATO_VERSAO = 1
TRAVA_PERFIL = 727_031  # pg_advisory_xact_lock: serializa a gravação de versões do perfil
ENTIDADE = "referencia.perfil"
UF = Literal[
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
    "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
]  # fmt: skip
SECOES = ("versao_formato", "aprovado_pelo_fiscal", "empresa", "operacoes", "temas", "exclusoes", "trilha_zona_franca")

Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Codigo = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z][a-z0-9_]*$")]


class PerfilInvalido(ValueError):
    """Documento ou edição recusada. `erros` traz uma mensagem em pt-BR por problema, com o caminho do campo."""

    def __init__(self, erros: list[str]) -> None:
        super().__init__("Perfil Fiscal inválido; nada foi gravado:\n- " + "\n- ".join(erros))
        self.erros = erros


class ConflitoDeVersao(RuntimeError):
    pass


class PerfilAusente(RuntimeError):
    """Não há versão do Perfil Fiscal gravada (ou a versão pedida não existe)."""


class PerfilCorrompido(RuntimeError):
    """A versão gravada não passa na validação do formato ou não confere com o SHA-256 gravado."""


# ---- modelo do documento -----------------------------------------------------------------------


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class InteresseSimples(_Modelo):
    emissao: Literal["interessa", "nao_interessa"]
    recebimento: Literal["interessa", "nao_interessa"]


class Empresa(_Modelo):
    regime: Literal["lucro_real", "lucro_presumido", "simples_nacional"]
    optante_simples: StrictBool
    simples: InteresseSimples
    matriz_uf: UF
    texto: Texto


class Operacao(_Modelo):
    codigo: Codigo
    documento: Literal["nfe", "nfse", "fatura", "nota_de_debito"]
    descricao: Texto


class TemaDoc(_Modelo):
    codigo: Codigo
    nome: Texto
    ativo: StrictBool = True
    palavras_chave: Annotated[list[Texto], Field(min_length=1)]


class ExclusaoDoc(_Modelo):
    codigo: Codigo
    nome: Texto
    palavras_chave: Annotated[list[Texto], Field(min_length=1)]


class TrilhaZonaFranca(_Modelo):
    termos: Annotated[list[Texto], Field(min_length=1)]


class DocumentoPerfil(_Modelo):
    versao_formato: Literal[1]
    aprovado_pelo_fiscal: StrictBool
    empresa: Empresa
    operacoes: Annotated[list[Operacao], Field(min_length=1)]
    temas: Annotated[list[TemaDoc], Field(min_length=1)]
    exclusoes: list[ExclusaoDoc]
    trilha_zona_franca: TrilhaZonaFranca

    @model_validator(mode="after")
    def _regras_cruzadas(self) -> DocumentoPerfil:
        erros: list[str] = []
        vistos: dict[str, str] = {}
        for secao, lista in (("temas", self.temas), ("exclusoes", self.exclusoes)):
            for i, x in enumerate(lista):
                if x.codigo in vistos:
                    erros.append(f"{secao}[{i}].codigo: o código '{x.codigo}' já está em uso em {vistos[x.codigo]}")
                else:
                    vistos[x.codigo] = f"{secao}[{i}]"
        ops: set[str] = set()
        for i, o in enumerate(self.operacoes):
            if o.codigo in ops:
                erros.append(f"operacoes[{i}].codigo: o código '{o.codigo}' está repetido")
            ops.add(o.codigo)
        # A palavra-chave casa sem acento nem caixa (coleta.termos), então a comparação também.
        dos_temas = {sem_acento(p): t.codigo for t in self.temas for p in t.palavras_chave}
        for i, x in enumerate(self.exclusoes):
            for j, p in enumerate(x.palavras_chave):
                if sem_acento(p) in dos_temas:
                    erros.append(
                        f"exclusoes[{i}].palavras_chave[{j}]: a palavra-chave '{p}' também está no tema "
                        f"'{dos_temas[sem_acento(p)]}'; um termo não pode incluir e excluir ao mesmo tempo"
                    )
        if erros:
            raise ValueError("\n".join(erros))
        return self


_MENSAGENS = {
    "missing": "campo obrigatório ausente",
    "extra_forbidden": "campo não previsto no formato do Perfil Fiscal",
    "bool_type": "informe verdadeiro ou falso (true/false)",
    "string_type": "informe um texto",
    "string_too_short": "o texto não pode ficar vazio",
    "list_type": "informe uma lista",
    "model_type": "informe uma seção com os campos esperados",
    "dict_type": "informe uma seção com os campos esperados",
    "model_attributes_type": "informe uma seção com os campos esperados",
    "string_pattern_mismatch": "use só letras minúsculas sem acento, números e '_', começando por letra",
}


def _caminho(loc: tuple[Any, ...]) -> str:
    saida = ""
    for parte in loc:
        saida += f"[{parte}]" if isinstance(parte, int) else (f".{parte}" if saida else str(parte))
    return saida


def traduzir_erro(e: dict[str, Any]) -> list[str]:
    caminho = _caminho(tuple(e.get("loc", ())))
    tipo = e.get("type")
    if tipo == "value_error":  # regras cruzadas: já vêm em pt-BR e com caminho
        return str(e["ctx"]["error"]).splitlines()
    if tipo == "too_short":
        ultimo = next((p for p in reversed(e.get("loc", ())) if isinstance(p, str)), "")
        msg = {
            "palavras_chave": "informe ao menos uma palavra-chave",
            "termos": "informe ao menos um termo da trilha Zona Franca",
        }.get(ultimo, "informe ao menos um item")
    elif tipo == "literal_error":
        msg = f"valor não permitido; use um destes: {e.get('ctx', {}).get('expected', '')}"
    else:
        msg = _MENSAGENS.get(tipo, f"valor inválido ({tipo})")
    return [f"{caminho}: {msg}" if caminho else msg]


def validar(documento: Any) -> DocumentoPerfil:
    """Valida o documento inteiro. Erro -> `PerfilInvalido` com todas as mensagens em pt-BR."""
    if isinstance(documento, DocumentoPerfil):
        return documento
    if not isinstance(documento, dict):
        raise PerfilInvalido(["o Perfil Fiscal deve ser um documento com seções (empresa, temas, exclusões...)"])
    try:
        return DocumentoPerfil.model_validate(documento)
    except ValidationError as erro:
        raise PerfilInvalido([m for e in erro.errors() for m in traduzir_erro(e)]) from None


def canonico(doc: DocumentoPerfil) -> bytes:
    return json.dumps(doc.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sha256(doc: DocumentoPerfil) -> str:
    return hashlib.sha256(canonico(doc)).hexdigest()


def secoes_alteradas(antes: DocumentoPerfil | None, depois: DocumentoPerfil) -> list[str]:
    a = antes.model_dump(mode="json") if antes is not None else {}
    d = depois.model_dump(mode="json")
    return [s for s in SECOES if a.get(s) != d.get(s)]


# ---- porta de leitura (plano 003 §6) -----------------------------------------------------------


@dataclass(frozen=True)
class Tema:
    codigo: str
    nome: str
    palavras_chave: tuple[str, ...]


@dataclass(frozen=True)
class Exclusao:
    codigo: str
    nome: str
    palavras_chave: tuple[str, ...]


@dataclass(frozen=True)
class PerfilVigente:
    numero: int
    sha256: str
    criado_em: datetime
    temas: Mapping[str, Tema]  # só os ativos, na ordem do documento
    exclusoes: Mapping[str, Exclusao]
    termos_zona_franca: tuple[str, ...]
    texto_para_ia: str  # empresa.texto + operações; sem dado de terceiros (Princípio 4)
    aprovado_pelo_fiscal: bool

    @property
    def versao(self) -> str:
        """Identificador gravado por quem consome o perfil (ex.: `classificacao.perfil_versao`)."""
        return f"perfil-{self.numero}/{self.sha256[:12]}"

    def para_regras(self) -> regras.Perfil:
        """Perfil no formato das regras da 002 (só temas ativos)."""
        from painel.classificacao import regras

        return regras.Perfil(self.versao, tuple(regras.Tema(t.codigo, t.palavras_chave) for t in self.temas.values()))


def _texto_para_ia(doc: DocumentoPerfil) -> str:
    linhas = [doc.empresa.texto.strip(), "", "Operações:"]
    linhas += [f"- {o.descricao} ({o.documento})" for o in doc.operacoes]
    return "\n".join(linhas)


def _vigente_de(linha: dict[str, Any]) -> PerfilVigente:
    try:
        doc = DocumentoPerfil.model_validate(linha["conteudo"])
    except ValidationError as erro:
        raise PerfilCorrompido(
            f"A versão {linha['numero']} do Perfil Fiscal gravada não passa na validação do formato: "
            + "; ".join(m for e in erro.errors() for m in traduzir_erro(e))
        ) from None
    calculado = sha256(doc)
    if calculado != linha["conteudo_sha256"]:
        raise PerfilCorrompido(f"A versão {linha['numero']} do Perfil Fiscal não confere com o SHA-256 gravado")
    return PerfilVigente(
        numero=linha["numero"],
        sha256=calculado,
        criado_em=linha["criado_em"],
        temas=MappingProxyType(
            {t.codigo: Tema(t.codigo, t.nome, tuple(t.palavras_chave)) for t in doc.temas if t.ativo}
        ),
        exclusoes=MappingProxyType(
            {x.codigo: Exclusao(x.codigo, x.nome, tuple(x.palavras_chave)) for x in doc.exclusoes}
        ),
        termos_zona_franca=tuple(doc.trilha_zona_franca.termos),
        texto_para_ia=_texto_para_ia(doc),
        aprovado_pelo_fiscal=doc.aprovado_pelo_fiscal,
    )


def _linha(con: psycopg.Connection, numero: int | None) -> dict[str, Any] | None:
    if numero is None:
        return con.execute("SELECT * FROM referencia.perfil_vigente").fetchone()
    return con.execute("SELECT * FROM referencia.perfil_versao WHERE numero = %s", (numero,)).fetchone()


class LeitorPerfil:
    """Leitor real do Perfil Fiscal (substitui o leitor falso da 002 sem mudar a interface)."""

    def vigente(self, con: psycopg.Connection) -> PerfilVigente:
        linha = _linha(con, None)
        if linha is None:
            raise PerfilAusente("Não há Perfil Fiscal gravado. Rode `painel referencia semear` antes de subir.")
        return _vigente_de(linha)

    def versao(self, con: psycopg.Connection, numero: int) -> PerfilVigente:
        linha = _linha(con, numero)
        if linha is None:
            raise PerfilAusente(f"A versão {numero} do Perfil Fiscal não existe")
        return _vigente_de(linha)


def documento(con: psycopg.Connection, numero: int | None = None) -> DocumentoPerfil:
    """Documento completo (inclusive temas inativos) da versão pedida ou da vigente; para edição e exportação."""
    linha = _linha(con, numero)
    if linha is None:
        raise PerfilAusente("Não há Perfil Fiscal gravado" if numero is None else f"A versão {numero} não existe")
    return DocumentoPerfil.model_validate(linha["conteudo"])


# ---- edição (RF14) -----------------------------------------------------------------------------


def nova_versao(
    con: psycopg.Connection,
    documento: dict[str, Any],
    *,
    numero_base: int,
    ator: str,
    justificativa: str,
    administradoras: frozenset[str] | None = None,
    origem: str = "cli",
) -> int:
    """Grava a versão N+1 do perfil e devolve o número dela.

    `numero_base` é a versão sobre a qual a pessoa editou: se outra versão foi salva depois, a edição é
    recusada (concorrência otimista). Chame fora de transação (a recusa de acesso é auditada na hora).
    """
    exigir_texto_livre_seguro(ator=ator, justificativa=justificativa)
    exigir_administradora(con, ator, "editar o Perfil Fiscal", lista=administradoras)
    if not justificativa or not justificativa.strip():
        raise PerfilInvalido(["justificativa: informe a justificativa da alteração (obrigatória)"])
    novo = validar(documento)
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(%s)", (TRAVA_PERFIL,))
        atual = _linha(con, None)
        if atual is None:
            raise PerfilAusente("Não há Perfil Fiscal gravado. Rode `painel referencia semear` antes de editar.")
        if atual["numero"] != numero_base:
            raise ConflitoDeVersao(
                f"Outra pessoa salvou uma versão mais nova do Perfil Fiscal (versão {atual['numero']}; "
                f"a edição partiu da versão {numero_base}). Recarregue e refaça a alteração."
            )
        anterior = DocumentoPerfil.model_validate(atual["conteudo"])
        codigos_novos = {t.codigo for t in novo.temas}
        removidos = [t.codigo for t in anterior.temas if t.codigo not in codigos_novos]
        if removidos:
            raise PerfilInvalido(
                [
                    f"temas: o tema '{c}' não pode ser removido; desative-o com ativo: false (D003-13)"
                    for c in removidos
                ]
            )
        hash_novo = sha256(novo)
        if hash_novo == atual["conteudo_sha256"]:
            raise PerfilInvalido([f"nenhuma alteração em relação à versão {atual['numero']}"])
        numero = atual["numero"] + 1
        conteudo = novo.model_dump(mode="json")
        con.execute(
            """INSERT INTO referencia.perfil_versao (numero, versao_anterior_id, formato_versao, conteudo,
                 conteudo_sha256, origem, autor, justificativa)
               VALUES (%s, %s, %s, %s, %s, 'humano', %s, %s)""",
            (numero, atual["id"], FORMATO_VERSAO, Jsonb(conteudo), hash_novo, ator.strip(), justificativa.strip()),
        )
        alteradas = secoes_alteradas(anterior, novo)
        auditoria.registrar(
            con,
            ator=ator,
            tipo_ator="pessoa",
            entidade=ENTIDADE,
            entidade_id=str(numero),
            operacao="nova_versao",
            antes=atual["conteudo"],
            depois=conteudo,
            justificativa=justificativa.strip(),
            origem=origem,
        )
        eventos.publicar(
            con,
            PerfilNovaVersao(
                numero=numero, numero_anterior=atual["numero"], sha256=hash_novo, secoes_alteradas=alteradas
            ),
            origem="referencia",
        )
    return numero


def gravar_semente(con: psycopg.Connection, doc: DocumentoPerfil, *, ator: str, justificativa: str) -> int:
    """Versão 0 (usada só por `semente.semear`, dentro da transação dele)."""
    hash_ = sha256(doc)
    conteudo = doc.model_dump(mode="json")
    con.execute(
        """INSERT INTO referencia.perfil_versao (numero, versao_anterior_id, formato_versao, conteudo,
             conteudo_sha256, origem, autor, justificativa)
           VALUES (0, NULL, %s, %s, %s, 'semente', %s, %s)""",
        (FORMATO_VERSAO, Jsonb(conteudo), hash_, ator, justificativa),
    )
    auditoria.registrar(
        con,
        ator=ator,
        tipo_ator="sistema",
        entidade=ENTIDADE,
        entidade_id="0",
        operacao="semente",
        antes=None,
        depois=conteudo,
        justificativa=justificativa,
        origem="semente",
    )
    eventos.publicar(
        con,
        PerfilNovaVersao(numero=0, numero_anterior=None, sha256=hash_, secoes_alteradas=list(SECOES)),
        origem="referencia",
    )
    return 0
