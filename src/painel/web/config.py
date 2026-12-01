"""Configuração do processo web (prefixo `PAINEL_`; plano 010 §7.1).

Falha fechada (Princípio 5): provedor de teste fora de dev/demo, contas de teste definidas em produção ou
URL pública sem `https://` fora de dev/demo impedem o processo de subir.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from painel.nucleo import logs
from painel.nucleo.config import Ambiente, ConfiguracaoInvalida, _nomes_ausentes, registrar_url_banco

AMBIENTES_COM_PROVEDOR_TESTE = frozenset({"dev", "demo"})


def _origem(url: str) -> str:
    """`esquema://host[:porta]`, sem barra final nem caminho."""
    from urllib.parse import urlsplit

    partes = urlsplit(url.strip())
    if partes.scheme not in ("http", "https") or not partes.netloc:
        raise ValueError(f"URL inválida (use http:// ou https:// com host): {url!r}")
    if partes.path not in ("", "/") or partes.query or partes.fragment:
        raise ValueError(f"Use só esquema, host e porta, sem caminho: {url!r}")
    return f"{partes.scheme}://{partes.netloc}".lower()


class ConfigWeb(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAINEL_", extra="ignore", frozen=True)

    ambiente: Ambiente
    banco_url: SecretStr
    auth_provedor: Literal["teste", "oidc"]
    # `usuario:perfil:hash,...` (hash de `painel web senha`); só com o provedor de teste
    login_teste_contas: SecretStr | None = None
    web_url_publica: str
    # Origens extras aceitas no CSRF (ex.: acesso por IP além do nome), separadas por vírgula
    web_origens: Annotated[tuple[str, ...], NoDecode] = ()
    # Suposição da D010-03 (aguarda o administrador do M365): 30 min sem uso, 8 h no máximo
    sessao_inatividade_min: int = Field(default=30, ge=1, le=24 * 60)
    sessao_maxima_h: int = Field(default=8, ge=1, le=24)

    @field_validator("web_url_publica")
    @classmethod
    def _url_publica(cls, valor: str) -> str:
        return _origem(valor)

    @field_validator("web_origens", mode="before")
    @classmethod
    def _origens(cls, valor: object) -> tuple[str, ...]:
        if valor is None or valor == "":
            return ()
        itens = valor.split(",") if isinstance(valor, str) else list(valor)  # type: ignore[arg-type]
        return tuple(_origem(str(x)) for x in itens if str(x).strip())

    @model_validator(mode="after")
    def _travas_de_ambiente(self) -> ConfigWeb:
        fora_de_dev = self.ambiente not in AMBIENTES_COM_PROVEDOR_TESTE
        if self.auth_provedor == "teste" and fora_de_dev:
            raise ConfiguracaoInvalida(
                f"PAINEL_AUTH_PROVEDOR=teste só é permitido em dev e demo (ambiente atual: {self.ambiente})"
            )
        if self.login_teste_contas is not None and self.ambiente == "producao":
            raise ConfiguracaoInvalida("PAINEL_LOGIN_TESTE_CONTAS não pode estar definida em produção; remova-a")
        if fora_de_dev:
            for origem in (self.web_url_publica, *self.web_origens):
                if not origem.startswith("https://"):
                    raise ConfiguracaoInvalida(
                        f"PAINEL_WEB_URL_PUBLICA e PAINEL_WEB_ORIGENS precisam de https:// fora de dev e demo: {origem}"
                    )
        return self

    @property
    def https(self) -> bool:
        return self.web_url_publica.startswith("https://")

    @property
    def origens_permitidas(self) -> frozenset[str]:
        return frozenset({self.web_url_publica, *self.web_origens})


def carregar() -> ConfigWeb:
    try:
        cfg = ConfigWeb()  # type: ignore[call-arg]
    except ValidationError as erro:
        raise ConfiguracaoInvalida(
            "Configuração web inválida; o processo não sobe. Verifique: " + _nomes_ausentes(erro, "PAINEL_")
        ) from None
    registrar_url_banco(cfg.banco_url.get_secret_value())
    if cfg.login_teste_contas is not None:
        logs.registrar_segredo(cfg.login_teste_contas.get_secret_value())
    return cfg
