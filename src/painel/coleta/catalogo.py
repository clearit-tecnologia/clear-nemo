"""Catálogo de fontes: `config/fontes.yaml` versionado → `coleta.fonte_versao` (ADR-10, §7.2).

- Valida o arquivo inteiro (inclusive os parâmetros pelo esquema do tipo de coletor).
- Cria nova `fonte_versao` só para o que mudou, com auditoria antes/depois e justificativa.
- Fonte que sai do arquivo vira versão inativa (nunca é apagada).
- Qualquer erro aborta tudo, sem aplicação parcial.

D001-05 (em aberto): o catálogo é mantido pela equipe ClearAI por configuração versionada.
`registrar_versao` é o serviço que a interface (008/010) poderá chamar com `origem='interface'`.
"""

from __future__ import annotations

from datetime import date, time, timedelta
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import psycopg
import yaml
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from painel.coleta.parametros import PARAMETROS_POR_TIPO, duracao
from painel.nucleo import auditoria


class CatalogoInvalido(ValueError):
    def __init__(self, erros: list[str]) -> None:
        super().__init__("Catálogo inválido; nada foi aplicado:\n- " + "\n- ".join(erros))
        self.erros = erros


interpretar_duracao = duracao


class Frequencia(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    intervalo: timedelta | None = None
    diaria_apos: time | None = None

    @field_validator("intervalo", mode="before")
    @classmethod
    def _intervalo(cls, v: Any) -> Any:
        return interpretar_duracao(v) if isinstance(v, str) else v

    @field_validator("diaria_apos", mode="before")
    @classmethod
    def _diaria(cls, v: Any) -> Any:
        if isinstance(v, int):  # YAML 1.1 lê 06:30 sem aspas como sexagesimal
            raise ValueError('escreva o horário entre aspas, por exemplo "06:30"')
        return v

    @model_validator(mode="after")
    def _um_so(self) -> Frequencia:
        if (self.intervalo is None) == (self.diaria_apos is None):
            raise ValueError("informe exatamente um entre 'intervalo' e 'diaria_apos'")
        if self.intervalo is not None and self.intervalo < timedelta(minutes=5):
            raise ValueError("intervalo mínimo é 5min")
        return self


class FonteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    codigo: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    nome: str = Field(min_length=3)
    url: str = Field(pattern=r"^https?://")
    tipo: Literal["html", "rss", "inlabs", "planalto_capitulos", "calculadora_versao", "tabela", "api_legislativo"]
    papel: Literal["oficial", "complementar"]
    trilha: Literal["geral", "zona_franca"] = "geral"
    frequencia: Frequencia
    ativa: bool = False
    validada_em: date | None = None
    parametros: dict[str, Any] = {}

    @model_validator(mode="after")
    def _ativa_exige_validacao(self) -> FonteConfig:
        if self.ativa and self.validada_em is None:
            raise ValueError("fonte ativa exige 'validada_em' (D001-02)")
        return self


class Catalogo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    versao_formato: Literal[1]
    padroes: dict[str, Any] = {}
    dominios_proibidos: list[str] = ["in.gov.br", "www.in.gov.br"]
    fontes: list[FonteConfig]


def carregar(caminho: Path) -> tuple[Catalogo, dict[str, dict[str, Any]]]:
    """Lê e valida o catálogo. Devolve o catálogo e os parâmetros efetivos (padrões + fonte)."""
    erros: list[str] = []
    try:
        bruto = yaml.safe_load(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as erro:
        raise CatalogoInvalido([f"não foi possível ler {caminho}: {erro}"]) from None
    try:
        cat = Catalogo.model_validate(bruto)
    except ValidationError as erro:
        raise CatalogoInvalido([_fmt(e) for e in erro.errors()]) from None

    vistos: set[str] = set()
    proibidos = {d.lower() for d in cat.dominios_proibidos}
    efetivos: dict[str, dict[str, Any]] = {}
    for f in cat.fontes:
        if f.codigo in vistos:
            erros.append(f"{f.codigo}: código repetido")
        vistos.add(f.codigo)
        host = (urlsplit(f.url).hostname or "").lower()
        if host in proibidos:
            erros.append(f"{f.codigo}: domínio proibido {host} (usar INLABS para o DOU)")
        modelo = PARAMETROS_POR_TIPO[f.tipo]
        aceitos = set(modelo.model_fields)
        base = {k: v for k, v in cat.padroes.items() if k in aceitos}
        try:
            efetivos[f.codigo] = modelo.model_validate(base | f.parametros).model_dump(mode="json")
        except ValidationError as erro:
            erros.extend(f"{f.codigo}: parâmetros: {_fmt(e)}" for e in erro.errors())
    if erros:
        raise CatalogoInvalido(erros)
    return cat, efetivos


def _fmt(e: dict[str, Any]) -> str:
    local = ".".join(str(p) for p in e.get("loc", ()))
    return f"{local}: {e.get('msg')}" if local else str(e.get("msg"))


_CAMPOS = (
    "nome",
    "url",
    "tipo_coletor",
    "papel",
    "trilha",
    "intervalo",
    "diaria_apos",
    "parametros",
    "ativa",
    "validada_em",
)


def _estado(linha: dict[str, Any]) -> dict[str, Any]:
    return {
        "nome": linha["nome"],
        "url": linha["url"],
        "tipo_coletor": linha["tipo_coletor"],
        "papel": linha["papel"],
        "trilha": linha["trilha"],
        "intervalo": str(linha["intervalo"]) if linha["intervalo"] is not None else None,
        "diaria_apos": linha["diaria_apos"].strftime("%H:%M") if linha["diaria_apos"] is not None else None,
        "parametros": linha["parametros"],
        "ativa": linha["ativa"],
        "validada_em": linha["validada_em"].isoformat() if linha["validada_em"] else None,
    }


# D001-05: campos de negócio que as administradoras mantêm pela interface; o YAML (equipe ClearAI)
# continua dono de URL, tipo, papel, trilha e parâmetros técnicos.
CAMPOS_DA_INTERFACE = ("intervalo", "diaria_apos", "ativa", "validada_em")


def registrar_versao(
    con: psycopg.Connection,
    codigo: str,
    novo: dict[str, Any],
    *,
    ator: str,
    justificativa: str,
    origem: Literal["config", "interface"],
) -> int | None:
    """Cria nova versão se `novo` difere da vigente. Devolve o id criado ou None se igual."""
    if not justificativa or not justificativa.strip():
        raise CatalogoInvalido(["justificativa obrigatória para alterar o catálogo"])
    vigente = con.execute("SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = %s", (codigo,)).fetchone()
    antes = _estado(vigente) if vigente else None
    if antes is not None and antes == novo:
        return None
    con.execute("INSERT INTO coleta.fonte (codigo) VALUES (%s) ON CONFLICT DO NOTHING", (codigo,))
    numero = (vigente["numero"] + 1) if vigente else 1
    linha = con.execute(
        """INSERT INTO coleta.fonte_versao (fonte_codigo, numero, nome, url, tipo_coletor, papel, trilha,
             intervalo, diaria_apos, parametros, ativa, validada_em, origem, alterado_por, justificativa)
           VALUES (%(codigo)s, %(numero)s, %(nome)s, %(url)s, %(tipo_coletor)s, %(papel)s, %(trilha)s,
             %(intervalo)s::interval, %(diaria_apos)s::time, %(parametros)s, %(ativa)s, %(validada_em)s::date,
             %(origem)s, %(ator)s, %(justificativa)s)
           RETURNING id""",
        novo
        | {
            "codigo": codigo,
            "numero": numero,
            "parametros": Jsonb(novo["parametros"]),
            "origem": origem,
            "ator": ator,
            "justificativa": justificativa,
        },
    ).fetchone()
    vigente_nova = con.execute("SELECT * FROM coleta.fonte_versao WHERE id = %s", (linha["id"],)).fetchone()
    auditoria.registrar(
        con,
        ator=ator,
        tipo_ator="pessoa",
        entidade="coleta.fonte",
        entidade_id=codigo,
        operacao="criar" if antes is None else "alterar",
        antes=antes,
        depois=_estado(vigente_nova) | {"numero": numero},
        justificativa=justificativa,
        origem=origem,
    )
    return linha["id"]


def sincronizar(con: psycopg.Connection, caminho: Path, *, ator: str, justificativa: str) -> dict[str, list[str]]:
    """Aplica o catálogo numa transação única. Devolve as fontes criadas, alteradas e desativadas."""
    if not justificativa or not justificativa.strip():
        raise CatalogoInvalido(["justificativa obrigatória (--justificativa)"])
    if not ator or not ator.strip():
        raise CatalogoInvalido(["autor obrigatório (--ator)"])
    cat, efetivos = carregar(caminho)
    resumo: dict[str, list[str]] = {
        "criadas": [],
        "alteradas": [],
        "desativadas": [],
        "sem_mudanca": [],
        "preservadas_interface": [],
    }
    with con.transaction():
        existentes = {r["fonte_codigo"]: r for r in con.execute("SELECT * FROM coleta.fonte_vigente")}
        donos = _donos_dos_campos_de_negocio(con)
        for f in cat.fontes:
            novo = {
                "nome": f.nome,
                "url": f.url,
                "tipo_coletor": f.tipo,
                "papel": f.papel,
                "trilha": f.trilha,
                "intervalo": _intervalo_pg(f.frequencia.intervalo),
                "diaria_apos": f.frequencia.diaria_apos.strftime("%H:%M") if f.frequencia.diaria_apos else None,
                "parametros": efetivos[f.codigo],
                "ativa": f.ativa,
                "validada_em": f.validada_em.isoformat() if f.validada_em else None,
            }
            novo["intervalo"] = _normalizar_intervalo(con, novo["intervalo"])
            dono = donos.get(f.codigo)
            if dono is not None and dono["origem"] == "interface":
                # D001-05: a última mudança de frequência/ativação veio da tela das administradoras. Ela vale,
                # a menos que a equipe tenha mudado esses campos no YAML depois (YAML ≠ o que o YAML aplicou por
                # último), caso em que o YAML passa a valer de novo.
                yaml_negocio = {c: novo[c] for c in CAMPOS_DA_INTERFACE}
                if dono["ultimo_yaml"] is None or yaml_negocio == dono["ultimo_yaml"]:
                    novo.update(dono["valores"])
                    resumo["preservadas_interface"].append(f.codigo)
            criado = registrar_versao(con, f.codigo, novo, ator=ator, justificativa=justificativa, origem="config")
            if criado is None:
                resumo["sem_mudanca"].append(f.codigo)
            else:
                resumo["criadas" if f.codigo not in existentes else "alteradas"].append(f.codigo)
        no_arquivo = {f.codigo for f in cat.fontes}
        for codigo, vig in existentes.items():
            if codigo not in no_arquivo and vig["ativa"]:
                novo = _estado(vig) | {"ativa": False}
                registrar_versao(
                    con,
                    codigo,
                    novo,
                    ator=ator,
                    origem="config",
                    justificativa=f"{justificativa} (fonte removida do catálogo)",
                )
                resumo["desativadas"].append(codigo)
    return resumo


def _donos_dos_campos_de_negocio(con: psycopg.Connection) -> dict[str, dict[str, Any]]:
    """Por fonte: origem da última versão que MUDOU frequência/ativação, os valores atuais desses campos e
    os valores que o YAML aplicou por último (para saber se a equipe mexeu no YAML depois)."""
    donos: dict[str, dict[str, Any]] = {}
    anterior: dict[str, dict[str, Any]] = {}
    for r in con.execute("SELECT * FROM coleta.fonte_versao ORDER BY fonte_codigo, numero"):
        valores = {c: _estado(r)[c] for c in CAMPOS_DA_INTERFACE}
        d = donos.setdefault(r["fonte_codigo"], {"origem": None, "valores": valores, "ultimo_yaml": None})
        if anterior.get(r["fonte_codigo"]) != valores:
            d["origem"] = r["origem"]
        if r["origem"] == "config":
            d["ultimo_yaml"] = valores
        d["valores"] = valores
        anterior[r["fonte_codigo"]] = valores
    return donos


def _intervalo_pg(td: timedelta | None) -> str | None:
    if td is None:
        return None
    return f"{int(td.total_seconds())} seconds"


def _normalizar_intervalo(con: psycopg.Connection, intervalo: str | None) -> str | None:
    """Converte para a mesma representação textual que o PostgreSQL devolve (comparação estável)."""
    if intervalo is None:
        return None
    return str(con.execute("SELECT %s::interval AS i", (intervalo,)).fetchone()["i"])
