"""Configuração da IA: tarefas (`config/ia.yaml`) e adaptador (variáveis `PAINEL_LLM_*`).

`ConfigLLM` é própria deste pacote (não altera `nucleo.config`). A chave do provedor externo é
`SecretStr` e entra no filtro de log assim que a configuração é carregada (P4).

`PAINEL_LLM_*` é a IA do lote (002/004/005). O chatbot tem configuração própria (`PAINEL_CHAT_LLM_*`, em
`painel.chatbot.servidor_ia`); daqui ele usa `contexto_tls`, `exigir_https_com_chave`, `validar_corpo_extra`,
`url_base` e `CAMPOS_CORPO_EXTRA`.

Dois modos do adaptador `local` (decisão de 20/12/2026: o lote também pode usar o gateway LiteLLM do GX10):

- arquivo (como antes): `PAINEL_LLM_URL` + `PAINEL_LLM_MODELO_ARQUIVO` + `PAINEL_LLM_MODELO_SHA256` (llama-server);
- servidor: `PAINEL_LLM_URL` + `PAINEL_LLM_MODELO` (id no servidor) + `PAINEL_LLM_REVISAO` (revisão dos pesos; vai
  para `ia_chamada.parametros.modelo_revisao`), sem arquivo nem SHA-256. Usar os dois modos ao mesmo tempo: não sobe.

Opcionais dos dois modos: `PAINEL_LLM_CHAVE` (`Authorization: Bearer`; chave PRÓPRIA do lote: não há recurso a
`OPENAI_API_KEY` nem à chave do chat; com chave, só `https://`, exceto localhost), `PAINEL_LLM_CA_ARQUIVO` (PEM da CA,
só com `https://`; ausente = CAs do certifi do httpx, NÃO o bundle do sistema: para a CA interna instalada no
sistema, aponte para `/etc/ssl/certs/ca-certificates.crt`; a verificação nunca é desligada),
`PAINEL_LLM_CORPO_EXTRA` (objeto JSON, só com `CAMPOS_CORPO_EXTRA`), `PAINEL_LLM_SERVIDOR` (`openai` no modo
servidor, `llama` no modo arquivo),
`PAINEL_LLM_SAUDE_CAMINHO` (vazio no modo servidor = só `GET /v1/models`; `/health` no modo arquivo),
`PAINEL_LLM_CONEXAO_S=5`, `PAINEL_LLM_SIMULTANEAS=4` (teto de chamadas simultâneas deste processo ao servidor) e
`PAINEL_LLM_WORKERS=1` (laços da fila `ia` no trabalhador; nunca acima de `SIMULTANEAS`).

Fora de dev/demo, o modo servidor exige `https://` (exceto localhost) e `PAINEL_LLM_CHAVE`.

Mudanças de comportamento para quem já usava o modo arquivo (20/12/2026):
- `/v1` no fim de `PAINEL_LLM_URL` agora é removido (o adaptador acrescenta `/v1/...`); antes viraria `/v1/v1/...`;
- vale o teto `PAINEL_LLM_SIMULTANEAS` (padrão 4) também no modo arquivo: com vaga ocupada por mais que
  `min(CONEXAO_S, timeout da tarefa)`, a chamada vira `IAOcupada` e o trabalho é adiado sem consumir tentativa;
- informar `PAINEL_LLM_MODELO` ou `PAINEL_LLM_REVISAO` liga o modo servidor: junto com `MODELO_ARQUIVO`/`SHA256`,
  o processo não sobe;
- com `PAINEL_LLM_CHAVE`, o corpo de erro do servidor deixa de ir para mensagens e logs (só o status).

Temperatura e `top_p` por tarefa: `temperatura`/`top_p` opcionais em `config/ia.yaml` (acréscimo da 007; sem elas, o
comportamento anterior: temperatura 0 na 1ª tentativa e sem `top_p`).
"""

from __future__ import annotations

import json
import os
import ssl
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError

from painel.nucleo import logs
from painel.nucleo.config import ConfiguracaoInvalida

CONFIG_IA = Path("config/ia.yaml")
PREFIXO_LOTE = "PAINEL_LLM_"
CORPO_EXTRA_MAX = 2000  # caracteres do JSON de `CORPO_EXTRA`


class RefArtefato(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    nome: str = Field(pattern=r"^[a-z0-9_]+$")
    versao: int = Field(ge=1)


class ConfigTarefa(BaseModel):
    # `extra="allow"`: cada feature pode acrescentar chaves próprias (ex.: `complementares_llm`).
    model_config = ConfigDict(extra="allow", frozen=True)

    prompt: RefArtefato
    schema_: RefArtefato = Field(alias="schema")
    max_tokens_entrada: int = Field(default=2500, ge=1)
    max_tokens_saida: int = Field(ge=1)
    timeout_s: float = Field(gt=0)
    max_tentativas: int = Field(default=3, ge=1)
    prioridade: int = 50
    # 007: amostragem explícita (sem elas, o servidor usaria o padrão do modelo, ex.: 0.6/0.95 do Qwen3)
    temperatura: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, gt=0, le=1)


class ConfigTarefas(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    versao_formato: Literal[1] = 1
    # M1 (plano 004): da 2ª tentativa em diante, temperatura > 0 e seed = 42 + tentativa.
    nova_tentativa_temperatura: float = Field(default=0.3, ge=0, le=2)
    tarefas: dict[str, ConfigTarefa]

    def tarefa(self, nome: str) -> ConfigTarefa:
        try:
            return self.tarefas[nome]
        except KeyError:
            raise ConfiguracaoInvalida(f"tarefa de IA {nome!r} não está configurada em ia.yaml") from None


def carregar_tarefas(caminho: Path | None = CONFIG_IA, padrao: dict[str, Any] | None = None) -> ConfigTarefas:
    """Lê `caminho` (padrão `config/ia.yaml`) se existir; senão usa o dicionário `padrao`."""
    if caminho is not None and Path(caminho).is_file():
        dados = yaml.safe_load(Path(caminho).read_text(encoding="utf-8"))
        origem = str(caminho)
    elif padrao is not None:
        dados, origem = padrao, "dicionário"
    else:
        raise ConfiguracaoInvalida(f"configuração de IA ausente: {caminho}")
    try:
        return ConfigTarefas.model_validate(dados)
    except ValidationError as erro:
        raise ConfiguracaoInvalida(f"configuração de IA inválida ({origem}): {erro}") from None


class ConfigLLM(BaseSettings):
    model_config = SettingsConfigDict(env_prefix=PREFIXO_LOTE, extra="ignore", frozen=True)

    adaptador: Literal["local", "externo", "fixo"] = "local"
    url: str | None = None
    modelo_arquivo: Path | None = None
    modelo_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    externo_habilitado: bool = False
    externo_retencao_zero: bool = False
    externo_url: str | None = None
    externo_modelo: str | None = None
    externo_chave: SecretStr | None = None
    fixo_dir: Path | None = None
    # Modo servidor (gateway compatível com OpenAI, sem arquivo local). Nome e revisão vêm sempre daqui.
    modelo: str | None = Field(default=None, min_length=1, max_length=200)
    revisao: str | None = Field(default=None, min_length=1, max_length=200)
    servidor: Literal["llama", "openai"] | None = None  # None: `openai` no modo servidor, `llama` no modo arquivo
    # Só `PAINEL_LLM_CHAVE` (env_prefix): o lote tem chave própria no gateway, sem recurso a `OPENAI_API_KEY`.
    chave: SecretStr | None = Field(default=None, repr=False)
    ca_arquivo: Path | None = None
    corpo_extra: dict[str, Any] = Field(default_factory=dict)
    saude_caminho: str | None = Field(default=None, pattern=r"^(/\S*)?$", max_length=200)
    conexao_s: float = Field(default=5.0, ge=1, le=60)
    simultaneas: int = Field(default=4, ge=1, le=64)
    # PRESUMIDO(ti-lote-gateway-workers): 1 = "um por vez" (P6); com o gateway, a infra pede 4 laços.
    workers: int = Field(default=1, ge=1, le=16)

    @field_validator("corpo_extra")
    @classmethod
    def _corpo_extra(cls, v: dict[str, Any]) -> dict[str, Any]:
        return validar_corpo_extra(v, f"{PREFIXO_LOTE}CORPO_EXTRA")

    @model_validator(mode="after")
    def _workers_ate_simultaneas(self) -> ConfigLLM:
        if self.workers > self.simultaneas:
            raise ValueError(
                f"{PREFIXO_LOTE}WORKERS ({self.workers}) acima de {PREFIXO_LOTE}SIMULTANEAS ({self.simultaneas}): "
                "workers sem vaga ficariam adiando trabalho"
            )
        return self

    def model_post_init(self, __context: Any) -> None:
        if self.externo_chave is not None:
            logs.registrar_segredo(self.externo_chave.get_secret_value())
        if self.tem_chave:
            assert self.chave is not None
            logs.registrar_segredo(self.chave.get_secret_value())

    @property
    def tem_chave(self) -> bool:
        return self.chave is not None and bool(self.chave.get_secret_value())

    @property
    def modo_servidor(self) -> bool:
        """Modo servidor (gateway): basta `MODELO` ou `REVISAO` informado; a fábrica exige o conjunto completo."""
        return self.modelo is not None or self.revisao is not None


def carregar_config_llm() -> ConfigLLM:
    try:
        return ConfigLLM()
    except ValidationError as erro:
        # só os nomes das variáveis (o valor pode ser a chave ou vir do corpo extra)
        campos = sorted({PREFIXO_LOTE + str(e["loc"][0]).upper() for e in erro.errors() if e["loc"]}) or ["(geral)"]
        motivos = sorted({e["msg"] for e in erro.errors(include_input=False, include_url=False)})
        raise ConfiguracaoInvalida(
            f"configuração {PREFIXO_LOTE}* inválida ({', '.join(campos)}: {'; '.join(motivos)}); o processo não sobe"
        ) from None
    except SettingsError:
        # JSON inválido em variável de objeto (ex.: CORPO_EXTRA); a mensagem original pode trazer o valor
        raise ConfiguracaoInvalida(
            f"configuração {PREFIXO_LOTE}* inválida (variável de objeto sem JSON válido, ex.: "
            f"{PREFIXO_LOTE}CORPO_EXTRA); o processo não sobe"
        ) from None


# ---- apoio ao servidor de IA (chatbot 007 e lote) ------------------------------------------------------------------

# Campos do corpo do pedido que a configuração (`CORPO_EXTRA`) não pode trocar: o contrato do pedido é do adaptador.
CAMPOS_RESERVADOS_CORPO = frozenset(
    {"model", "messages", "response_format", "stream", "stream_options", "max_tokens", "temperature", "seed", "top_p",
     "priority"}
)  # fmt: skip
# Campos que `CORPO_EXTRA` (lote e chat) PODE acrescentar ao pedido: lista de permitidos (o resto é recusado).
CAMPOS_CORPO_EXTRA = frozenset(
    {"chat_template_kwargs", "top_k", "min_p", "repetition_penalty", "presence_penalty", "frequency_penalty"}
)
HOSTS_LOCAIS = frozenset({"localhost", "127.0.0.1", "::1"})


def contexto_tls(caminho: Path | str | None, variavel: str) -> ssl.SSLContext | None:
    """Contexto TLS com a CA do arquivo (verificação sempre ligada); None = verificação padrão do sistema.
    Arquivo inexistente, ilegível ou que não é CA em PEM → `ConfiguracaoInvalida` (o processo não sobe)."""
    if caminho is None or str(caminho).strip() == "":
        return None
    arquivo = Path(caminho)
    if not arquivo.is_file() or not os.access(arquivo, os.R_OK):
        raise ConfiguracaoInvalida(
            f"{variavel}: arquivo de CA inexistente ou ilegível ({arquivo}); o processo não sobe"
        )
    try:
        return ssl.create_default_context(cafile=str(arquivo))
    except (ssl.SSLError, OSError, ValueError) as erro:
        raise ConfiguracaoInvalida(
            f"{variavel}: o arquivo {arquivo} não é uma CA válida em PEM ({type(erro).__name__}); o processo não sobe"
        ) from None


def exigir_https_com_chave(url: str, com_chave: bool, variavel: str) -> None:
    """Chave só trafega em `https://` (a não ser para localhost/127.0.0.1, usado nos testes)."""
    partes = urlsplit(url)
    if com_chave and partes.scheme != "https" and (partes.hostname or "") not in HOSTS_LOCAIS:
        raise ConfiguracaoInvalida(f"{variavel} precisa ser https:// quando há chave; o processo não sobe")


def validar_corpo_extra(v: dict[str, Any], variavel: str) -> dict[str, Any]:
    """`CORPO_EXTRA` só com `CAMPOS_CORPO_EXTRA` (nunca troca campos do pedido, `CAMPOS_RESERVADOS_CORPO`) e no máximo
    `CORPO_EXTRA_MAX` caracteres. Erro → `ValueError` (vira erro de validação da configuração)."""
    proibidos = sorted(set(v) - CAMPOS_CORPO_EXTRA)
    reservados = sorted(set(proibidos) & CAMPOS_RESERVADOS_CORPO)
    if reservados:
        raise ValueError(f"{variavel} não pode trocar campos do pedido: {reservados}")
    if proibidos:
        raise ValueError(
            f"{variavel} só aceita {sorted(CAMPOS_CORPO_EXTRA)}; recusados: {[str(c)[:40] for c in proibidos]}"
        )
    if len(json.dumps(v)) > CORPO_EXTRA_MAX:
        raise ValueError(f"{variavel} grande demais (máximo {CORPO_EXTRA_MAX} caracteres)")
    return v


def url_base(url: str) -> str:
    """URL sem barra final e sem o `/v1` final (o adaptador acrescenta `/v1/...`)."""
    url = url.strip().rstrip("/")
    return url[: -len("/v1")] if url.endswith("/v1") else url
