"""Fábrica do adaptador de LLM a partir de `ConfigLLM` (plano 002 §7.3).

Falha alto (`ConfiguracaoInvalida`, o processo não sobe) quando:
- `externo` está habilitado sem retenção zero ou sem chave (vale mesmo com outro adaptador ativo);
- `externo` é escolhido sem estar habilitado;
- `local` não tem URL ou modelo (arquivo e SHA-256);
- `fixo` é escolhido em produção.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia.adaptador import AdaptadorLLM
from painel.nucleo.ia.adaptadores.externo import AdaptadorExterno
from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal
from painel.nucleo.ia.configuracao import ConfigLLM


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
    faltas = [
        nome
        for nome, valor in (
            ("PAINEL_LLM_URL", cfg.url),
            ("PAINEL_LLM_MODELO_ARQUIVO", cfg.modelo_arquivo),
            ("PAINEL_LLM_MODELO_SHA256", cfg.modelo_sha256),
        )
        if not valor
    ]
    if faltas:
        raise ConfiguracaoInvalida("adaptador local sem: " + ", ".join(faltas) + "; o processo não sobe")
    assert cfg.url and cfg.modelo_arquivo
    if urlsplit(cfg.url).scheme not in ("http", "https"):
        raise ConfiguracaoInvalida("PAINEL_LLM_URL precisa ser http(s)://host:porta")
    return AdaptadorLocal(cfg.url, modelo=cfg.modelo_arquivo.name, modelo_sha256=cfg.modelo_sha256)
