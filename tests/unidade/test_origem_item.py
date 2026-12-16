"""Original arquivado (spec 008 CA008-08, ADR-92; T07): o que abre na aba e o que baixa como anexo com sandbox."""

from __future__ import annotations

from painel.dashboard.origem import CSP_ORIGINAL, exibivel, href_original, tipo_base

ABREM_NA_ABA = ("application/pdf", "text/plain; charset=utf-8", "IMAGE/PNG", "image/jpeg")
BAIXAM = (
    "text/html; charset=utf-8",
    "application/xhtml+xml",
    "image/svg+xml",  # SVG executa script
    "application/xml",
    "text/javascript",
    "application/octet-stream",
    "",
    None,
)


def test_tipos_que_abrem_na_aba():
    assert all(exibivel(t) for t in ABREM_NA_ABA)


def test_o_resto_baixa_como_anexo():
    assert not any(exibivel(t) for t in BAIXAM)


def test_tipo_base_e_href():
    assert tipo_base(" Text/HTML ; charset=iso-8859-1") == "text/html"
    assert href_original("abc", 7) == "/itens/abc/versoes/7/original"
    assert CSP_ORIGINAL.startswith("sandbox;") and "default-src 'none'" in CSP_ORIGINAL
