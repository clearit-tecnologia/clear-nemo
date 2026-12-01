"""Configuração por variáveis de ambiente (prefixo PAINEL_).

O processo não sobe se faltar variável obrigatória (Princípio 5). Segredos são `SecretStr`
e são registrados no filtro de log assim que a configuração é carregada (Princípio 4).
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, get_args

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from painel.nucleo import logs

# `demo`: ambiente de demonstração com dados fictícios (spec 010, fase A); aceita o provedor de login de teste.
Ambiente = Literal["dev", "demo", "homologacao", "producao"]
AMBIENTES: tuple[str, ...] = get_args(Ambiente)


class ConfiguracaoInvalida(RuntimeError):
    """Variável obrigatória ausente ou inválida; o processo não deve subir."""


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAINEL_", extra="ignore", frozen=True)

    ambiente: Ambiente
    banco_url: SecretStr
    arquivos_dir: Path
    contato_ua: str = Field(min_length=3)
    catalogo: Path = Path("config/fontes.yaml")


class _SoAmbiente(BaseSettings):
    """Só `PAINEL_AMBIENTE`, para comandos que não precisam do resto da `Config` (resumo, pendências, semente)."""

    model_config = SettingsConfigDict(env_prefix="PAINEL_", extra="ignore", frozen=True)

    ambiente: Ambiente


class SegredosInlabs(BaseSettings):
    """Credenciais do INLABS; ausência não impede o processo de subir, mas a fonte DOU falha."""

    model_config = SettingsConfigDict(env_prefix="INLABS_", extra="ignore", frozen=True)

    email: SecretStr | None = None
    senha: SecretStr | None = None


def _nomes_ausentes(erro: ValidationError, prefixo: str) -> str:
    nomes = []
    for e in erro.errors():
        campo = ".".join(str(p) for p in e["loc"])
        nomes.append(f"{prefixo}{campo.upper()} ({e['msg']})")
    return "; ".join(nomes)


def carregar() -> Config:
    try:
        cfg = Config()  # type: ignore[call-arg]
    except ValidationError as erro:
        raise ConfiguracaoInvalida(
            "Configuração inválida; o processo não sobe. Verifique: " + _nomes_ausentes(erro, "PAINEL_")
        ) from None
    registrar_url_banco(cfg.banco_url.get_secret_value())
    return cfg


def carregar_ambiente() -> Ambiente:
    """`PAINEL_AMBIENTE` validado pelo mesmo Literal da `Config`. Ausente ou inválido → `ConfiguracaoInvalida`
    (falha fechada: nunca se presume `dev`)."""
    try:
        return _SoAmbiente().ambiente  # type: ignore[call-arg]
    except ValidationError as erro:
        raise ConfiguracaoInvalida(
            "Configuração inválida; o processo não sobe. Verifique: " + _nomes_ausentes(erro, "PAINEL_")
        ) from None


def registrar_url_banco(url: str) -> None:
    """Mascara a URL inteira e também a senha isolada (crua e decodificada) que vier nela."""
    from urllib.parse import unquote, urlsplit

    logs.registrar_segredo(url)
    try:
        senha = urlsplit(url).password
    except ValueError:
        senha = None
    if senha:
        logs.registrar_segredo(senha)
        logs.registrar_segredo(unquote(senha))


def carregar_segredos_inlabs() -> SegredosInlabs:
    seg = SegredosInlabs()
    for valor in (seg.email, seg.senha):
        if valor is not None:
            logs.registrar_segredo(valor.get_secret_value())
    return seg
