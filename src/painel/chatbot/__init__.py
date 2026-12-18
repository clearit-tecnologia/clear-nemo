"""Chatbot RAG sobre a base oficial (spec 007).

Fluxo de uma pergunta (`resposta.responder`):
1. máscara de CPF/CNPJ e de nomes de clientes e fornecedores (D007-08, D007-18; `privacidade`) antes de buscar,
   gravar e montar o prompt;
2. intenções por código: tabelas do SVRS (D007-06) e pedido de cálculo (CA007-06);
3. busca híbrida (tsvector + vetor, RRF) só na versão vigente de itens oficiais e em diagnósticos aprovados vigentes
   (`chatbot.trecho_buscavel`, D007-21); nada acima do critério → "não sei", sem chamar a IA (CA007-02);
4. resposta pelo `ServicoIA` (`chat_resposta`), registrada em `nucleo.ia_chamada` e validada pelo pydantic. Na demo,
   o "modelo" é o gerador extrativo (frases tiradas dos próprios trechos) entregue ao `AdaptadorFixo`;
5. validação pós-resposta por código (citação em 1..k, sem "R$", números presentes no trecho citado).

Fontes complementares ficam fora (D007-02, 15/12/2026): não há mais bloco de sinais de mercado.

`config/chatbot.yaml` é lido aqui (`carregar`); arquivo ausente ou inválido levanta `ConfiguracaoInvalida`.
"""

from __future__ import annotations

import hashlib
import re
from functools import cached_property
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from painel.nucleo.config import ConfiguracaoInvalida

CONFIG_CHATBOT = Path("config/chatbot.yaml")
CONFIG_TEXTO = "chatbot.painel_pt"


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Fatiador(_Modelo):
    versao: int = Field(ge=1)
    alvo_tokens: int = Field(ge=16)
    maximo_tokens: int = Field(ge=16)
    sobreposicao_tokens: int = Field(ge=0)
    cortes: list[str]

    @field_validator("cortes")
    @classmethod
    def _regex(cls, v: list[str]) -> list[str]:
        for p in v:
            re.compile(p)
        return v


class Busca(_Modelo):
    k_prompt: int = Field(ge=1, le=12)
    max_por_documento: int = Field(ge=1)
    candidatos: int = Field(ge=1, le=200)
    rrf_k: int = Field(ge=1)
    cobertura_minima: float = Field(gt=0, le=1)
    ignorar_lexemas: frozenset[str] = frozenset()
    # PRESUMIDO(fis-d007-similaridade-minima): limiar de cosseno com embeddings reais; null = só o critério textual
    similaridade_minima: float | None = Field(default=None, gt=0, le=1)


class Pergunta(_Modelo):
    max_caracteres: int = Field(ge=1, le=1000)


class TabelasSvrs(_Modelo):
    padrao: str
    link: str = Field(pattern=r"^https://")
    presumido: str | None = None


class RotulosPrivacidade(_Modelo):
    cliente_publico: str = Field(min_length=3)
    cliente_privado: str = Field(min_length=3)
    fornecedor: str = Field(min_length=3)


class Privacidade(_Modelo):
    """Máscara de nomes (D007-18) e de CPF/CNPJ com dígito errado (D007-26) na pergunta."""

    rotulos: RotulosPrivacidade
    # PRESUMIDO(fis-d007-18-nomes): só nomes com ao menos `minimo_palavras` palavras ou `minimo_caracteres` letras
    minimo_caracteres: int = Field(ge=1, le=100)
    minimo_palavras: int = Field(ge=1, le=10)
    # PRESUMIDO(fis-d007-26-dv): sequência no formato de CPF/CNPJ é mascarada mesmo com dígito verificador errado
    mascarar_dv_invalido: bool
    # PRESUMIDO(fis-d007-18-nomes): termos que nunca são mascarados, mesmo iguais a nome de cliente ou fornecedor
    nunca_mascarar: frozenset[str] = frozenset()


class Fila(_Modelo):
    """Atendimento interativo (D007-09, spec §5.3): uma resposta gerada por vez, até 5 aguardando, uma por usuária."""

    # D007-09: "uma resposta é gerada por vez". Configurável (1–8) só para quando a spec mudar; o padrão é 1.
    simultaneas: int = Field(default=1, ge=1, le=8)
    max_aguardando: int = Field(default=5, ge=0, le=50)
    por_usuaria: int = Field(default=1, ge=1, le=1)  # D007-09: no máximo uma pergunta por usuária
    aviso_apos_s: int = Field(default=60, ge=1, le=600)  # aviso de espera com opção de cancelar (D007-04/D007-10)
    batimento_s: int = Field(default=15, ge=1, le=60)  # comentário ": ping" no SSE, mantém proxies abertos
    # Recusas (fila cheia, pergunta em andamento) gravadas por usuária por minuto; acima disso, 429 sem gravar (só log
    # com a contagem). Evita encher o histórico com cliques repetidos.
    max_recusas_gravadas_por_minuto: int = Field(default=10, ge=1, le=1000)


class Mensagens(_Modelo):
    sem_base: str
    calculo: str
    calculo_sem_regras: str
    tabelas_svrs: str
    privacidade: str
    independente: str
    erro: str
    # lote 2 (fila e IA real); padrões para não quebrar arquivos antigos
    # `{limite}` = `fila.max_aguardando` (ver `ConfigChatbot.mensagem_fila_cheia`)
    fila_cheia: str = "A fila do chatbot está cheia ({limite} perguntas aguardando). Tente novamente em alguns minutos."
    em_andamento: str = "Você já tem uma pergunta em andamento. Aguarde a resposta ou cancele-a para enviar outra."
    cancelada: str = "Pergunta cancelada."
    ia_indisponivel: str = "O assistente de IA está indisponível no momento. Tente novamente em instantes."
    ia_ocupada: str = "O serviço de IA está ocupado. Tente novamente em instantes."
    ia_timeout: str = "O assistente de IA demorou demais para responder. Tente novamente em instantes."
    ia_recusada: str = "O serviço de IA recusou a conexão; avise a equipe."


class ConfigChatbot(_Modelo):
    versao_formato: int = Field(ge=1, le=1)
    fatiador: Fatiador
    busca: Busca
    pergunta: Pergunta
    pedido_calculo: list[str] = Field(min_length=1)
    tabelas_svrs: TabelasSvrs
    privacidade: Privacidade
    mensagens: Mensagens
    fila: Fila = Fila()
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @field_validator("pedido_calculo")
    @classmethod
    def _padroes(cls, v: list[str]) -> list[str]:
        for p in v:
            re.compile(p)
        return v

    @cached_property
    def re_calculo(self) -> tuple[re.Pattern[str], ...]:
        return tuple(re.compile(p) for p in self.pedido_calculo)

    @cached_property
    def re_svrs(self) -> re.Pattern[str]:
        return re.compile(self.tabelas_svrs.padrao)

    @property
    def mensagem_fila_cheia(self) -> str:
        """`mensagens.fila_cheia` com o limite configurado no lugar de `{limite}`."""
        return self.mensagens.fila_cheia.replace("{limite}", str(self.fila.max_aguardando))


def carregar(caminho: Path = CONFIG_CHATBOT) -> ConfigChatbot:
    caminho = Path(caminho)
    try:
        bruto = caminho.read_bytes()
    except OSError as erro:
        raise ConfiguracaoInvalida(f"configuração do chatbot ausente: {caminho} ({erro})") from None
    try:
        dados = yaml.safe_load(bruto)
        if not isinstance(dados, dict):
            raise ValueError("o arquivo precisa ser um mapa YAML")
        return ConfigChatbot.model_validate(dados | {"sha256": hashlib.sha256(bruto).hexdigest()})
    except (ValidationError, ValueError, re.error, yaml.YAMLError) as erro:
        raise ConfiguracaoInvalida(f"configuração do chatbot inválida ({caminho}): {erro}") from None
