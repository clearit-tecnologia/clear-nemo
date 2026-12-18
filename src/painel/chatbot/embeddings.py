"""Embeddings do chatbot (plano 007 §7.1).

Interface (lote 2): `vetores_documentos([(texto, lexemas), ...])` e `vetor_consulta(texto, lexemas)`. Cada adaptador
usa o que lhe serve: o `fixo` usa os lexemas, o `local` usa o texto.

- `fixo`: determinístico, sem modelo. Cada lexema (o mesmo do `tsvector`, `chatbot.painel_pt`) vai para uma das 1024
  dimensões por hashing assinado (SHA-256: índice e sinal), e o vetor é normalizado em L2. Serve para a demo e para os
  testes; a similaridade de cosseno mede a sobreposição de lexemas. Só em dev/demo.
- `nenhum`: sem vetores; a busca usa só o `tsvector`.
- `local`: servidor compatível com OpenAI (`POST /v1/embeddings`, em lotes), ex.: Qwen3-Embedding atrás do gateway.

`PAINEL_EMBED_ADAPTADOR` escolhe (`fixo` é o padrão). Fora de dev/demo, `fixo` é proibido (`ConfiguracaoInvalida`).
PRESUMIDO(ti-d007-embed-pendente): o modelo de embeddings ainda não existe no gateway; até lá, `nenhum` é aceito em
homologação/produção (busca só textual), com aviso no log na subida e em `painel ia verificar`.

Variáveis (não estão no `.env.exemplo`, que depende de confirmação): `PAINEL_EMBED_URL`, `PAINEL_EMBED_MODELO`
(obrigatórias com `local`), `PAINEL_EMBED_CHAVE` (`OPENAI_API_KEY` só vale se o host for o mesmo do chat,
`PAINEL_CHAT_LLM_URL`; com chave, só `https://`, exceto localhost), `PAINEL_EMBED_CA_ARQUIVO`,
`PAINEL_EMBED_DIMENSAO=1024` (tem de ser a da coluna `vector(1024)`, senão o processo não sobe),
`PAINEL_EMBED_ENVIAR_DIMENSOES=false` (manda `dimensions` no pedido), `PAINEL_EMBED_PREFIXO_CONSULTA=""` (instrução
antes da pergunta, ≤ 500), `PAINEL_EMBED_REVISAO=""`, `PAINEL_EMBED_LOTE=16` (1–256), `PAINEL_EMBED_TIMEOUT_S=30`
(1–300), `PAINEL_EMBED_CONEXAO_S=5` (1–60).

Geração (`chatbot.geracao`): `modelo_sha256` do `local` = SHA-256 de `modelo|revisão|dimensão` (o hash dos pesos ainda
não foi entregue; PRESUMIDO(ti-d007-embed-geracao)). Trocar modelo, revisão ou dimensão = geração nova; a busca usa a
geração atual e, enquanto ela não tiver vetores, fica só no texto (`painel chatbot revetorizar`).
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Literal, Protocol
from urllib.parse import urlsplit

import httpx
import psycopg
from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from painel.nucleo import logs
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia.adaptadores.local import MENSAGEM_TLS, falha_tls
from painel.nucleo.ia.configuracao import contexto_tls, exigir_https_com_chave
from painel.nucleo.ia.tipos import Saude

log = logging.getLogger(__name__)

DIMENSAO = 1024  # coluna `chatbot.vetor.embedding vector(1024)` e CHECK de `chatbot.geracao.dimensao` (0020)
VERSAO_FIXO = "fixo-hash-lexemas-1"
AMBIENTES_FIXO = frozenset({"dev", "demo"})
PRESUMIDO_EMBED_PENDENTE = "ti-d007-embed-pendente"
PRESUMIDO_EMBED_GERACAO = "ti-d007-embed-geracao"


class EmbeddingErro(Exception):
    """Resposta inesperada do serviço de embeddings (HTTP de erro, protocolo inválido)."""


class EmbeddingIndisponivel(EmbeddingErro):
    """Serviço de embeddings fora do ar, ocupado ou sem resposta no prazo (vale tentar de novo)."""


class DimensaoDivergente(EmbeddingErro):
    """O modelo devolveu vetores com dimensão diferente da configurada (e da coluna): não adianta tentar de novo."""


class Embedder(Protocol):
    nome: str
    modelo: str
    modelo_sha256: str
    dimensao: int

    def vetores_documentos(self, itens: Sequence[tuple[str, Sequence[str]]]) -> list[list[float]]: ...

    def vetor_consulta(self, texto: str, lexemas: Sequence[str]) -> list[float]: ...


@dataclass(frozen=True)
class EmbedderFixo:
    nome: str = "fixo"
    modelo: str = VERSAO_FIXO
    modelo_sha256: str = hashlib.sha256(VERSAO_FIXO.encode()).hexdigest()
    dimensao: int = DIMENSAO

    def vetor(self, lexemas: Iterable[str]) -> list[float]:
        v = [0.0] * DIMENSAO
        for lexema in sorted(set(lexemas)):
            h = hashlib.sha256(lexema.encode("utf-8")).digest()
            indice = int.from_bytes(h[:4], "big") % DIMENSAO
            v[indice] += 1.0 if h[4] & 1 else -1.0
        norma = math.sqrt(sum(x * x for x in v))
        return [x / norma for x in v] if norma else v

    def vetores_documentos(self, itens: Sequence[tuple[str, Sequence[str]]]) -> list[list[float]]:
        return [self.vetor(lexemas) for _texto, lexemas in itens]

    def vetor_consulta(self, texto: str, lexemas: Sequence[str]) -> list[float]:
        return self.vetor(lexemas)


def sha_geracao(modelo: str, revisao: str, dimensao: int) -> str:
    # PRESUMIDO(ti-d007-embed-geracao): sem o hash dos pesos, a identidade da geração é modelo + revisão + dimensão.
    return hashlib.sha256(f"{modelo}|{revisao}|{dimensao}".encode()).hexdigest()


@dataclass
class EmbedderLocal:
    """`POST {url}/v1/embeddings` (API OpenAI) em lotes. A ordem da saída segue o `index` de cada item."""

    url: str
    modelo: str
    dimensao: int = DIMENSAO
    chave: SecretStr | None = None
    tls: Any = None  # ssl.SSLContext | None (None = verificação padrão do sistema; nunca desligada)
    enviar_dimensoes: bool = False
    prefixo_consulta: str = ""
    revisao: str = ""
    lote: int = 16
    timeout_s: float = 30.0
    conexao_s: float = 5.0
    nome: ClassVar[str] = "local"
    modelo_sha256: str = field(init=False)

    def __post_init__(self) -> None:
        self.url = self.url.strip().rstrip("/")
        if self.url.endswith("/v1"):
            self.url = self.url[: -len("/v1")]
        self.modelo_sha256 = sha_geracao(self.modelo, self.revisao, self.dimensao)
        cabecalhos = {}
        if self.chave is not None and self.chave.get_secret_value():
            logs.registrar_segredo(self.chave.get_secret_value())
            cabecalhos["Authorization"] = f"Bearer {self.chave.get_secret_value()}"
        self._cliente = httpx.Client(
            headers=cabecalhos,
            follow_redirects=False,
            trust_env=False,
            verify=self.tls if self.tls is not None else True,
        )

    def fechar(self) -> None:
        self._cliente.close()

    def _pedir(self, textos: list[str]) -> list[list[float]]:
        corpo: dict[str, Any] = {"model": self.modelo, "input": textos}
        if self.enviar_dimensoes:
            corpo["dimensions"] = self.dimensao
        tempo = httpx.Timeout(self.timeout_s, connect=min(self.conexao_s, self.timeout_s))
        try:
            r = self._cliente.post(f"{self.url}/v1/embeddings", json=corpo, timeout=tempo)
        except (httpx.ConnectError, httpx.ConnectTimeout) as erro:
            if falha_tls(erro):
                motivo = MENSAGEM_TLS.format(variavel="PAINEL_EMBED_CA_ARQUIVO")
            else:
                motivo = f"sem conexão com o serviço de embeddings ({type(erro).__name__})"
            raise EmbeddingIndisponivel(motivo) from None
        except httpx.TimeoutException as erro:
            motivo = f"embeddings sem resposta em {self.timeout_s} s ({type(erro).__name__})"
            raise EmbeddingIndisponivel(motivo) from None
        except httpx.TransportError as erro:
            motivo = f"conexão com o serviço de embeddings caiu ({type(erro).__name__})"
            raise EmbeddingIndisponivel(motivo) from None
        if r.status_code == 429 or r.status_code >= 500:
            raise EmbeddingIndisponivel(f"serviço de embeddings respondeu HTTP {r.status_code}")
        if r.status_code >= 400:  # só o status: o corpo do erro não vai para mensagem, log nem banco
            raise EmbeddingErro(f"serviço de embeddings respondeu HTTP {r.status_code}")
        try:
            dados = r.json().get("data")
            itens = sorted(dados, key=lambda d: int(d.get("index", 0)))
            vetores = [[float(x) for x in d["embedding"]] for d in itens]
        except (ValueError, TypeError, KeyError, AttributeError):
            raise EmbeddingErro("resposta de /v1/embeddings fora do formato OpenAI") from None
        if len(vetores) != len(textos):
            raise EmbeddingErro(f"/v1/embeddings devolveu {len(vetores)} vetores para {len(textos)} textos")
        for v in vetores:
            if len(v) != self.dimensao:
                raise DimensaoDivergente(
                    f"o modelo de embeddings {self.modelo!r} devolveu dimensão {len(v)}; configurada {self.dimensao} "
                    f"(coluna vector({DIMENSAO}))"
                )
        return vetores

    def vetores_documentos(self, itens: Sequence[tuple[str, Sequence[str]]]) -> list[list[float]]:
        textos = [texto for texto, _lex in itens]
        saida: list[list[float]] = []
        for i in range(0, len(textos), self.lote):
            saida += self._pedir(textos[i : i + self.lote])
        return saida

    def vetor_consulta(self, texto: str, lexemas: Sequence[str]) -> list[float]:
        return self._pedir([f"{self.prefixo_consulta}{texto}" if self.prefixo_consulta else texto])[0]

    def saude(self) -> Saude:
        try:
            v = self.vetor_consulta("verificação", [])
        except EmbeddingErro as erro:
            return Saude(False, logs.higienizar(str(erro)))
        return Saude(True, f"dimensão {len(v)}")


class ConfigEmbed(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAINEL_EMBED_", extra="ignore", frozen=True, populate_by_name=True)

    adaptador: Literal["fixo", "nenhum", "local"] = "fixo"
    url: str | None = None
    modelo: str | None = Field(default=None, min_length=1, max_length=200)
    chave: SecretStr | None = None
    ca_arquivo: Path | None = None
    dimensao: int = Field(default=DIMENSAO, ge=1, le=8192)
    enviar_dimensoes: bool = False
    prefixo_consulta: str = Field(default="", max_length=500)
    revisao: str = Field(default="", max_length=200)
    lote: int = Field(default=16, ge=1, le=256)
    timeout_s: float = Field(default=30.0, ge=1, le=300)
    conexao_s: float = Field(default=5.0, ge=1, le=60)


def carregar(valor: str | None = None, *, ambiente: str | None = None) -> Embedder | None:
    """Embedder conforme `PAINEL_EMBED_*` (`valor` troca o adaptador, para testes); `nenhum` → None (só texto).

    `ambiente` aplica as regras de ambiente (`fixo` só em dev/demo; `nenhum` fora de dev/demo com aviso). Quem roda
    em serviço (web, trabalhador, CLI, semente) sempre informa; sem ele (testes de unidade), essas regras não valem.
    """
    try:
        cfg = ConfigEmbed()
    except ValidationError as erro:
        raise ConfiguracaoInvalida(f"configuração PAINEL_EMBED_* inválida; o processo não sobe: {erro}") from None
    if cfg.chave is not None and cfg.chave.get_secret_value():
        logs.registrar_segredo(cfg.chave.get_secret_value())
    escolha = (valor if valor is not None else cfg.adaptador).strip() or "fixo"
    restrito = ambiente is not None and ambiente not in AMBIENTES_FIXO
    if escolha == "fixo":
        if restrito:
            raise ConfiguracaoInvalida(
                f"PAINEL_EMBED_ADAPTADOR=fixo é só para dev/demo (ambiente {ambiente}); use 'local' (ou 'nenhum' "
                "enquanto o modelo de embeddings não existir); o processo não sobe"
            )
        return EmbedderFixo()
    if escolha == "nenhum":
        if restrito:
            # PRESUMIDO(ti-d007-embed-pendente): sem modelo de embeddings no gateway, busca só textual.
            log.warning(
                "chatbot sem embeddings: busca só textual (PAINEL_EMBED_ADAPTADOR=nenhum; modelo pendente)",
                extra={"ambiente": ambiente, "presumido": PRESUMIDO_EMBED_PENDENTE},
            )
        return None
    if escolha != "local":
        raise ConfiguracaoInvalida(f"PAINEL_EMBED_ADAPTADOR={escolha!r} inválido (use 'fixo', 'nenhum' ou 'local')")
    faltas = [n for n, v in (("PAINEL_EMBED_URL", cfg.url), ("PAINEL_EMBED_MODELO", cfg.modelo)) if not v]
    if faltas:
        raise ConfiguracaoInvalida("embeddings 'local' sem: " + ", ".join(faltas) + "; o processo não sobe")
    if cfg.dimensao != DIMENSAO:
        raise ConfiguracaoInvalida(
            f"PAINEL_EMBED_DIMENSAO={cfg.dimensao} difere da coluna vector({DIMENSAO}); trocar exige migração; "
            "o processo não sobe"
        )
    assert cfg.url and cfg.modelo
    esquema = urlsplit(cfg.url.strip()).scheme
    if esquema not in ("http", "https"):
        raise ConfiguracaoInvalida("PAINEL_EMBED_URL precisa ser http(s)://host:porta")
    chave = _chave(cfg)
    exigir_https_com_chave(cfg.url.strip(), chave is not None, "PAINEL_EMBED_URL")
    tls = None
    if cfg.ca_arquivo is not None:
        if esquema != "https":
            raise ConfiguracaoInvalida("PAINEL_EMBED_CA_ARQUIVO só vale com PAINEL_EMBED_URL https://")
        tls = contexto_tls(cfg.ca_arquivo, "PAINEL_EMBED_CA_ARQUIVO")
    return EmbedderLocal(
        url=cfg.url,
        modelo=cfg.modelo,
        dimensao=cfg.dimensao,
        chave=chave,
        tls=tls,
        enviar_dimensoes=cfg.enviar_dimensoes,
        prefixo_consulta=cfg.prefixo_consulta,
        revisao=cfg.revisao,
        lote=cfg.lote,
        timeout_s=cfg.timeout_s,
        conexao_s=cfg.conexao_s,
    )


def _chave(cfg: ConfigEmbed) -> SecretStr | None:
    """`PAINEL_EMBED_CHAVE`; na falta dela, `OPENAI_API_KEY` só se o host for o mesmo do servidor do chat (a chave do
    gateway não vai para outro host). Outro host com só `OPENAI_API_KEY` → exige `PAINEL_EMBED_CHAVE`."""
    if cfg.chave is not None and cfg.chave.get_secret_value():
        return cfg.chave
    geral = os.environ.get("OPENAI_API_KEY", "")
    if not geral:
        return None
    assert cfg.url
    from painel.chatbot import servidor_ia

    if servidor_ia.host(cfg.url) != servidor_ia.host(os.environ.get(servidor_ia.PREFIXO + "URL")):
        raise ConfiguracaoInvalida(
            "PAINEL_EMBED_URL está em outro host que o servidor do chat: OPENAI_API_KEY não vale para ele; informe "
            "PAINEL_EMBED_CHAVE; o processo não sobe"
        )
    logs.registrar_segredo(geral)
    return SecretStr(geral)


def literal(v: Sequence[float]) -> str:
    """Texto aceito pelo tipo `vector` do pgvector (`'[0.1,0.2]'::vector`)."""
    return "[" + ",".join(f"{x:.6g}" for x in v) + "]"


def geracao(con: psycopg.Connection, embedder: Embedder, fatiador_versao: int) -> int:
    """Id da geração ativa (modelo + fatiador), criada se ainda não existir."""
    con.execute(
        """INSERT INTO chatbot.geracao (modelo_embedding, modelo_sha256, dimensao, fatiador_versao)
           VALUES (%s, %s, %s, %s) ON CONFLICT (modelo_sha256, fatiador_versao) DO NOTHING""",
        (embedder.modelo, embedder.modelo_sha256, DIMENSAO, fatiador_versao),
    )
    linha = con.execute(
        "SELECT id FROM chatbot.geracao WHERE modelo_sha256 = %s AND fatiador_versao = %s",
        (embedder.modelo_sha256, fatiador_versao),
    ).fetchone()
    return linha["id"]
