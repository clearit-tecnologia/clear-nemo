"""Fábrica do adaptador de LLM a partir de `ConfigLLM` (plano 002 §7.3).

Falha alto (`ConfiguracaoInvalida`, o processo não sobe) quando:
- `externo` está habilitado sem retenção zero ou sem chave (vale mesmo com outro adaptador ativo);
- `externo` é escolhido sem estar habilitado;
- `local` não tem URL ou modelo: arquivo e SHA-256 (modo arquivo) ou modelo e revisão (modo servidor, gateway);
- `local` mistura os dois modos, tem chave com `http://` fora de localhost ou CA com `http://`;
- `local` no modo servidor fora de dev/demo sem `PAINEL_LLM_CHAVE` ou sem `https://` (exceto localhost);
- `fixo` é escolhido em produção.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia.adaptador import AdaptadorLLM
from painel.nucleo.ia.adaptadores.externo import AdaptadorExterno
from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal
from painel.nucleo.ia.configuracao import (
    HOSTS_LOCAIS,
    ConfigLLM,
    contexto_tls,
    exigir_https_com_chave,
    url_base,
)

AMBIENTES_SEM_EXIGENCIA = frozenset({"dev", "demo"})


def _conferir_externo(cfg: ConfigLLM) -> None:
    if not cfg.externo_habilitado:
        return
    faltas = []
    if not cfg.externo_retencao_zero:
        faltas.append("PAINEL_LLM_EXTERNO_RETENCAO_ZERO=true")
    if cfg.externo_chave is None or not cfg.externo_chave.get_secret_value():
        faltas.append("PAINEL_LLM_EXTERNO_CHAVE")
    if not cfg.externo_url:
        faltas.append("PAINEL_LLM_EXTERNO_URL")
    if not cfg.externo_modelo:
        faltas.append("PAINEL_LLM_EXTERNO_MODELO")
    if faltas:
        raise ConfiguracaoInvalida("adaptador externo habilitado sem: " + ", ".join(faltas) + "; o processo não sobe")


def criar_adaptador(cfg: ConfigLLM, ambiente: str) -> AdaptadorLLM:
    _conferir_externo(cfg)
    if cfg.adaptador == "externo":
        if not cfg.externo_habilitado:
            raise ConfiguracaoInvalida(
                "PAINEL_LLM_ADAPTADOR=externo, mas o adaptador externo está desligado (PAINEL_LLM_EXTERNO_HABILITADO)"
            )
        assert cfg.externo_url and cfg.externo_chave and cfg.externo_modelo
        return AdaptadorExterno(cfg.externo_url, chave=cfg.externo_chave, modelo=cfg.externo_modelo)
    if cfg.adaptador == "fixo":
        return AdaptadorFixo(ambiente=ambiente, diretorio=cfg.fixo_dir)
    return _criar_local(cfg, ambiente)


def _criar_local(cfg: ConfigLLM, ambiente: str) -> AdaptadorLocal:
    servidor_modo = cfg.modo_servidor
    if servidor_modo:
        exigidas = (("PAINEL_LLM_URL", cfg.url), ("PAINEL_LLM_MODELO", cfg.modelo), ("PAINEL_LLM_REVISAO", cfg.revisao))
        misturadas = [n for n, v in (("PAINEL_LLM_MODELO_ARQUIVO", cfg.modelo_arquivo),
                                     ("PAINEL_LLM_MODELO_SHA256", cfg.modelo_sha256)) if v]  # fmt: skip
        if misturadas:
            raise ConfiguracaoInvalida(
                "adaptador local com PAINEL_LLM_MODELO/REVISAO (servidor) e "
                + ", ".join(misturadas)
                + " (arquivo) ao mesmo tempo; use um modo só; o processo não sobe"
            )
    else:
        exigidas = (("PAINEL_LLM_URL", cfg.url), ("PAINEL_LLM_MODELO_ARQUIVO", cfg.modelo_arquivo),
                    ("PAINEL_LLM_MODELO_SHA256", cfg.modelo_sha256))  # fmt: skip
    faltas = [nome for nome, valor in exigidas if not valor]
    if faltas:
        raise ConfiguracaoInvalida("adaptador local sem: " + ", ".join(faltas) + "; o processo não sobe")
    assert cfg.url
    url = url_base(cfg.url)
    esquema = urlsplit(url).scheme
    if esquema not in ("http", "https"):
        raise ConfiguracaoInvalida("PAINEL_LLM_URL precisa ser http(s)://host:porta")
    exigir_https_com_chave(url, cfg.tem_chave, "PAINEL_LLM_URL")
    if servidor_modo and ambiente not in AMBIENTES_SEM_EXIGENCIA:
        # gateway fora de dev/demo: só com chave própria e TLS (localhost fica de fora, como nos testes)
        if not cfg.tem_chave:
            raise ConfiguracaoInvalida(
                f"modo servidor do lote em {ambiente} exige PAINEL_LLM_CHAVE; o processo não sobe"
            )
        if esquema != "https" and (urlsplit(url).hostname or "") not in HOSTS_LOCAIS:
            raise ConfiguracaoInvalida(
                f"modo servidor do lote em {ambiente} exige PAINEL_LLM_URL https://; o processo não sobe"
            )
    tls = None
    if cfg.ca_arquivo is not None:
        if esquema != "https":
            raise ConfiguracaoInvalida("PAINEL_LLM_CA_ARQUIVO só vale com PAINEL_LLM_URL https://")
        tls = contexto_tls(cfg.ca_arquivo, "PAINEL_LLM_CA_ARQUIVO")
    if servidor_modo:
        modelo, sha = cfg.modelo, None
    else:
        assert cfg.modelo_arquivo
        modelo, sha = cfg.modelo_arquivo.name, cfg.modelo_sha256
    saude = cfg.saude_caminho if cfg.saude_caminho is not None else ("" if servidor_modo else "/health")
    return AdaptadorLocal(
        url,
        modelo=modelo,
        modelo_sha256=sha,
        servidor=cfg.servidor or ("openai" if servidor_modo else "llama"),
        chave=cfg.chave,
        saude_caminho=saude,
        conexao_s=cfg.conexao_s,
        tls=tls,
        corpo_extra=cfg.corpo_extra,
        revisao=cfg.revisao,
        # gateway (ou servidor com chave): nada do corpo de erro em mensagem, log ou banco (só status e tipo)
        detalhar_erros=not (servidor_modo or cfg.tem_chave),
        variavel_ca="PAINEL_LLM_CA_ARQUIVO",
        simultaneas=cfg.simultaneas,
    )
