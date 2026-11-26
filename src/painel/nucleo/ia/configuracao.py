"""Configuração da IA: tarefas (`config/ia.yaml`) e adaptador (variáveis `PAINEL_LLM_*`).

`ConfigLLM` é própria deste pacote (não altera `nucleo.config`). A chave do provedor externo é
`SecretStr` e entra no filtro de log assim que a configuração é carregada (P4).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from painel.nucleo import logs
from painel.nucleo.config import ConfiguracaoInvalida

CONFIG_IA = Path("config/ia.yaml")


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
    model_config = SettingsConfigDict(env_prefix="PAINEL_LLM_", extra="ignore", frozen=True)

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

    def model_post_init(self, __context: Any) -> None:
        if self.externo_chave is not None:
            logs.registrar_segredo(self.externo_chave.get_secret_value())


def carregar_config_llm() -> ConfigLLM:
    try:
        return ConfigLLM()
    except ValidationError as erro:
        raise ConfiguracaoInvalida(f"configuração PAINEL_LLM_* inválida; o processo não sobe: {erro}") from None
