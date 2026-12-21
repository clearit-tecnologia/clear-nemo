"""Formato do user-agent por fonte (20/12/2026): só as fontes que baixam do Planalto usam o formato compatível de
navegador (planalto-lc214; desde 22/12/2026 também as listas de legislação da Suframa, que apontam para o Planalto)."""

from pathlib import Path

import pytest

import painel
from painel.coleta import catalogo
from painel.coleta.http import TOKEN_UA, ClienteEducado, user_agent
from painel.coleta.parametros import ParametrosPlanalto


def test_formato_padrao_inalterado() -> None:
    assert user_agent("contato@exemplo.test") == f"{TOKEN_UA}/{painel.__version__} (+contato@exemplo.test)"


def test_formato_compativel_mantem_identificacao_e_contato() -> None:
    ua = user_agent("contato@exemplo.test", "navegador_compativel")
    assert ua == f"Mozilla/5.0 (compatible; {TOKEN_UA}/{painel.__version__}; +contato@exemplo.test)"
    assert TOKEN_UA in ua and "contato@exemplo.test" in ua


def test_formato_desconhecido_recusado() -> None:
    with pytest.raises(ValueError):
        user_agent("c", "chrome")


def test_cliente_envia_o_formato_pedido() -> None:
    c = ClienteEducado(url_banco="postgresql://x@/y", contato="c@exemplo.test", formato_ua="navegador_compativel")
    try:
        assert c.ua.startswith("Mozilla/5.0 (compatible; ")
    finally:
        c.fechar()


def test_parametro_padrao_e_so_o_planalto_usa_o_compativel() -> None:
    assert ParametrosPlanalto().formato_ua == "padrao"
    cat, _ = catalogo.carregar(Path(__file__).resolve().parents[2] / "config" / "fontes.yaml")
    compat = [f.codigo for f in cat.fontes if (f.parametros or {}).get("formato_ua") == "navegador_compativel"]
    assert compat == ["planalto-lc214", "suframa-decretos", "suframa-leis"]
