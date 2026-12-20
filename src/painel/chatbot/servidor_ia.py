"""Servidor de IA do chatbot (007): configuração própria `PAINEL_CHAT_LLM_*`, separada da IA do lote.

Decisão de 18/12/2026: o chatbot usa o servidor da DGX. Desde 20/12/2026 o lote (002/004/005) também pode usar o
gateway, mas com configuração e chave próprias (`PAINEL_LLM_*`, `painel.nucleo.ia.configuracao.ConfigLLM`); nada daqui
vale para ele.

Variáveis (todas opcionais; sem `ADAPTADOR`, dev/demo usam o gerador extrativo e os demais ambientes exigem o
servidor):

- `PAINEL_CHAT_LLM_ADAPTADOR=local|fixo`: `fixo` = gerador extrativo, só em dev/demo.
- `PAINEL_CHAT_LLM_URL`: base do servidor (com ou sem `/v1` no fim). Com chave, só `https://` (exceto localhost).
- `PAINEL_CHAT_LLM_MODELO`: id do modelo servido (ex.: `kaike-qwen3-8b`). `PAINEL_CHAT_LLM_REVISAO`: revisão dos
  pesos (texto livre; vai para o registro da pergunta e da chamada).
- `PAINEL_CHAT_LLM_SERVIDOR=openai|llama` (padrão `openai`: gateway compatível; sem `cache_prompt`; 429 = ocupado).
- `PAINEL_CHAT_LLM_CHAVE` (ou, na falta dela, `OPENAI_API_KEY`, só aqui no chatbot): `Authorization: Bearer`;
  `SecretStr`, registrada no filtro de log.
- `PAINEL_CHAT_LLM_CA_ARQUIVO`: PEM da CA interna (só com `https://`); ausente = verificação padrão do sistema. Não
  existe opção para desligar a verificação; arquivo inexistente ou ilegível: o processo não sobe.
- `PAINEL_CHAT_LLM_CORPO_EXTRA` (objeto JSON; ex. `{"chat_template_kwargs": {"enable_thinking": false}}`); só com os
  campos permitidos (`CAMPOS_CORPO_EXTRA`: `chat_template_kwargs` e parâmetros de amostragem extras).
- `PAINEL_CHAT_LLM_SAUDE_CAMINHO` (padrão vazio = só `GET /v1/models`, com a chave), `PAINEL_CHAT_LLM_CONEXAO_S=5`,
  `PAINEL_CHAT_LLM_SAUDE_INTERVALO_S=30`, `PAINEL_CHAT_LLM_PRIORIDADE` (inteiro; `priority` do vLLM),
  `PAINEL_CHAT_LLM_FIXO_ATRASO_MS=0` (streaming visível do gerador extrativo).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError

from painel.nucleo import logs
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal
from painel.nucleo.ia.configuracao import contexto_tls, exigir_https_com_chave, url_base, validar_corpo_extra

AMBIENTES_DEMO = frozenset({"dev", "demo"})
PREFIXO = "PAINEL_CHAT_LLM_"


class ConfigChatLLM(BaseSettings):
    model_config = SettingsConfigDict(env_prefix=PREFIXO, extra="ignore", frozen=True, populate_by_name=True)

    adaptador: Literal["local", "fixo"] | None = None
    url: str | None = None
    modelo: str | None = Field(default=None, min_length=1, max_length=200)
    revisao: str | None = Field(default=None, max_length=200)
    servidor: Literal["llama", "openai"] = "openai"
    chave: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("PAINEL_CHAT_LLM_CHAVE", "OPENAI_API_KEY")
    )
    ca_arquivo: Path | None = None
    corpo_extra: dict[str, Any] = Field(default_factory=dict)
    saude_caminho: str = Field(default="", pattern=r"^(/\S*)?$", max_length=200)
    conexao_s: float = Field(default=5.0, ge=1, le=60)
    saude_intervalo_s: float = Field(default=30.0, ge=5, le=600)
    prioridade: int | None = None
    fixo_atraso_ms: int = Field(default=0, ge=0, le=2000)

    @field_validator("corpo_extra")
    @classmethod
    def _corpo_extra(cls, v: dict[str, Any]) -> dict[str, Any]:
        return validar_corpo_extra(v, f"{PREFIXO}CORPO_EXTRA")

    def model_post_init(self, __context: Any) -> None:
        if self.chave is not None and self.chave.get_secret_value():
            logs.registrar_segredo(self.chave.get_secret_value())

    @property
    def tem_chave(self) -> bool:
        return self.chave is not None and bool(self.chave.get_secret_value())


def carregar_config() -> ConfigChatLLM:
    try:
        return ConfigChatLLM()
    except ValidationError as erro:
        # só os nomes das variáveis (o valor pode ser a chave)
        campos = sorted({PREFIXO + str(e["loc"][0]).upper() for e in erro.errors() if e["loc"]})
        lista = ", ".join(campos)
        raise ConfiguracaoInvalida(f"configuração {PREFIXO}* inválida ({lista}); o processo não sobe") from None
    except SettingsError:
        # JSON inválido em variável de objeto (ex.: CORPO_EXTRA); a mensagem original pode trazer o valor
        raise ConfiguracaoInvalida(
            f"configuração {PREFIXO}* inválida (variável de objeto sem JSON válido, ex.: {PREFIXO}CORPO_EXTRA); "
            "o processo não sobe"
        ) from None


def descrever_url(url: str | None) -> str:
    """Só esquema, host e porta (para log e `painel ia verificar`)."""
    if not url:
        return "não configurado"
    p = urlsplit(url)
    porta = f":{p.port}" if p.port else ""
    return f"{p.scheme}://{p.hostname or '?'}{porta}"


def host(url: str | None) -> str | None:
    return (urlsplit(url).hostname or None) if url else None


def criar_adaptador(ambiente: str, cfg: ConfigChatLLM | None = None) -> tuple[AdaptadorLocal | None, ConfigChatLLM]:
    """Adaptador do chatbot, criado uma vez na subida (sem contatar o servidor). None = gerador extrativo (demo).

    - `ADAPTADOR=fixo` → gerador extrativo; só em dev/demo (homologação/produção: não sobe).
    - Sem `ADAPTADOR`: dev/demo usam o gerador extrativo; nos demais ambientes vale `local`, que exige URL e modelo.
    """
    cfg = cfg or carregar_config()
    if cfg.adaptador == "fixo" or (cfg.adaptador is None and ambiente in AMBIENTES_DEMO):
        if ambiente not in AMBIENTES_DEMO:
            raise ConfiguracaoInvalida(
                f"o chatbot com o gerador extrativo ({PREFIXO}ADAPTADOR=fixo) é só para dev/demo "
                f"(ambiente {ambiente}); configure o servidor de IA ({PREFIXO}URL, {PREFIXO}MODELO); "
                "o processo não sobe"
            )
        return None, cfg
    faltas = [f"{PREFIXO}{n.upper()}" for n in ("url", "modelo") if not getattr(cfg, n)]
    if faltas:
        raise ConfiguracaoInvalida("servidor de IA do chatbot sem: " + ", ".join(faltas) + "; o processo não sobe")
    assert cfg.url
    url = url_base(cfg.url)
    esquema = urlsplit(url).scheme
    if esquema not in ("http", "https"):
        raise ConfiguracaoInvalida(f"{PREFIXO}URL precisa ser http(s)://host:porta")
    exigir_https_com_chave(url, cfg.tem_chave, f"{PREFIXO}URL")
    tls = None
    if cfg.ca_arquivo is not None:
        if esquema != "https":
            raise ConfiguracaoInvalida(f"{PREFIXO}CA_ARQUIVO só vale com {PREFIXO}URL https://")
        tls = contexto_tls(cfg.ca_arquivo, f"{PREFIXO}CA_ARQUIVO")
    adaptador = AdaptadorLocal(
        url,
        modelo=cfg.modelo,
        servidor=cfg.servidor,
        chave=cfg.chave,
        saude_caminho=cfg.saude_caminho,
        conexao_s=cfg.conexao_s,
        tls=tls,
        corpo_extra=cfg.corpo_extra,
        revisao=cfg.revisao,
        detalhar_erros=False,  # nada do corpo de erro do gateway em mensagem, log ou banco
        variavel_ca=f"{PREFIXO}CA_ARQUIVO",
    )
    return adaptador, cfg
