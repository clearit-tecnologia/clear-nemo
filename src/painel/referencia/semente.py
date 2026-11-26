"""Semente da versão 0 do Perfil Fiscal e do Mapa de Benefícios (plano 003 §7, ADR-31; CA003-01, CA003-05).

- Lê e valida `config/perfil_fiscal.v0.yaml` e `config/mapa_beneficios.v0.yaml` com os mesmos modelos da
  edição. Qualquer erro aborta tudo.
- Idempotente: grava cada parte só se ainda não existir.
- Se o YAML mudou depois de aplicado, **recusa** (como `nucleo.migracao`): mudança depois da instalação é
  nova versão, nunca semente. A comparação é pelo SHA-256 do conteúdo canônico (comentário e formatação do
  YAML não contam).
- Produção recusa subir perfil com `aprovado_pelo_fiscal: false` (D003-10): as palavras-chave são redigidas
  pela equipe e aprovadas pelo fiscal antes da carga em produção.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal

import psycopg
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from painel.referencia import mapa, perfil

ARQUIVO_PERFIL = "perfil_fiscal.v0.yaml"
ARQUIVO_MAPA = "mapa_beneficios.v0.yaml"
TRAVA_SEMENTE = 727_033


class SementeInvalida(ValueError):
    def __init__(self, erros: list[str]) -> None:
        super().__init__("Semente inválida; nada foi gravado:\n- " + "\n- ".join(erros))
        self.erros = erros


class SementeRecusada(RuntimeError):
    pass


class _BeneficioSemente(mapa.DadosBeneficio):
    status: Literal["em_duvida"] = "em_duvida"


class DocumentoMapa(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    versao_formato: Literal[1]
    beneficios: Annotated[list[_BeneficioSemente], Field(min_length=1)]


def _ler_yaml(caminho: Path) -> Any:
    try:
        return yaml.safe_load(caminho.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as erro:
        raise SementeInvalida([f"não foi possível ler {caminho}: {erro}"]) from None


def carregar_perfil(raiz: Path) -> perfil.DocumentoPerfil:
    caminho = Path(raiz) / ARQUIVO_PERFIL
    try:
        return perfil.validar(_ler_yaml(caminho))
    except perfil.PerfilInvalido as erro:
        raise SementeInvalida([f"{caminho.name}: {m}" for m in erro.erros]) from None


def carregar_mapa(raiz: Path) -> DocumentoMapa:
    caminho = Path(raiz) / ARQUIVO_MAPA
    try:
        doc = DocumentoMapa.model_validate(_ler_yaml(caminho))
    except ValidationError as erro:
        raise SementeInvalida([f"{caminho.name}: {m}" for e in erro.errors() for m in perfil.traduzir_erro(e)]) from None
    codigos = [b.codigo for b in doc.beneficios]
    repetidos = sorted({c for c in codigos if codigos.count(c) > 1})
    if repetidos:
        raise SementeInvalida([f"{caminho.name}: código repetido: {c}" for c in repetidos])
    return doc


def _mapa_gravado(con: psycopg.Connection) -> list[dict[str, Any]]:
    """Versão 1 dos benefícios de origem `semente`, no mesmo formato do YAML."""
    linhas = con.execute(
        """SELECT b.codigo, v.nome, v.tributo, v.operacao, v.regiao, v.base_legal, v.status
           FROM referencia.beneficio b JOIN referencia.beneficio_versao v ON v.beneficio_id = b.id AND v.numero = 1
           WHERE b.origem = 'semente' ORDER BY b.codigo"""
    ).fetchall()
    return [dict(r) | {"regiao": list(r["regiao"])} for r in linhas]


def _mapa_do_yaml(doc: DocumentoMapa) -> list[dict[str, Any]]:
    return sorted((b.model_dump(mode="json") for b in doc.beneficios), key=lambda b: b["codigo"])


def semear(
    con: psycopg.Connection,
    *,
    ator: str = "semente",
    producao: bool = False,
    raiz: Path = Path("config"),
) -> dict[str, Any]:
    """Grava o perfil v0 e o Mapa v0 se ainda não existirem. Devolve o que foi feito."""
    doc_perfil = carregar_perfil(raiz)
    doc_mapa = carregar_mapa(raiz)
    if producao and not doc_perfil.aprovado_pelo_fiscal:
        raise SementeRecusada(
            f"{ARQUIVO_PERFIL} está com aprovado_pelo_fiscal: false. Em produção, as palavras-chave dos temas, "
            "das exclusões e os termos da trilha Zona Franca precisam da aprovação do fiscal antes da carga "
            "(D003-10)."
        )
    resultado: dict[str, Any] = {}
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(%s)", (TRAVA_SEMENTE,))
        v0 = con.execute("SELECT conteudo_sha256 FROM referencia.perfil_versao WHERE numero = 0").fetchone()
        if v0 is None:
            justificativa = f"Versão 0 do Perfil Fiscal a partir de config/{ARQUIVO_PERFIL}" + (
                "" if doc_perfil.aprovado_pelo_fiscal else " (palavras-chave aguardando aprovação do fiscal, D003-10)"
            )
            perfil.gravar_semente(con, doc_perfil, ator=ator, justificativa=justificativa)
            resultado["perfil"] = "criado"
        elif v0["conteudo_sha256"] != perfil.sha256(doc_perfil):
            raise SementeRecusada(
                f"config/{ARQUIVO_PERFIL} mudou depois de aplicado. Depois da instalação, mudança no perfil é nova "
                "versão (edição com justificativa), nunca semente."
            )
        else:
            resultado["perfil"] = "existente"

        gravado = _mapa_gravado(con)
        do_yaml = _mapa_do_yaml(doc_mapa)
        if not gravado:
            for b in doc_mapa.beneficios:
                mapa.criar_beneficio(
                    con,
                    mapa.DadosBeneficio.model_validate(b.model_dump(exclude={"status"})),
                    origem_beneficio="semente",
                    ator=ator,
                    tipo_ator="sistema",
                    justificativa=f"Versão 0 do Mapa de Benefícios a partir de config/{ARQUIVO_MAPA}",
                    origem="semente",
                )
            resultado["mapa"] = "criado"
        elif gravado != do_yaml:
            raise SementeRecusada(
                f"config/{ARQUIVO_MAPA} mudou depois de aplicado. Depois da instalação, mudança no Mapa é feita "
                "pela mudança de status ou pelo cadastro de benefício, nunca pela semente."
            )
        else:
            resultado["mapa"] = "existente"
        resultado["perfil_numero"] = con.execute("SELECT numero FROM referencia.perfil_vigente").fetchone()["numero"]
        resultado["mapa_revisao"] = con.execute("SELECT revisao FROM referencia.mapa_revisao").fetchone()["revisao"]
        resultado["aprovado_pelo_fiscal"] = doc_perfil.aprovado_pelo_fiscal
    return resultado
