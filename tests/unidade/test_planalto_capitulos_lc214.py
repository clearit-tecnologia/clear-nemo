"""Divisor de capítulos da LC 214 (planalto-lc214) contra trechos reais do HTML compilado do Planalto.

Bug de 20/12/2026 (painel_homolog2): remissões quebradas no início da linha ("Título V deste Livro") e texto
riscado por estilo trocavam o TÍTULO do caminho ("LIVRO I > TÍTULO V > CAPÍTULO III" logo após o Capítulo II
do Título I). A fixture `planalto/lc214_estrutura.html` preserva as quebras de linha e a codificação (cp1252)
do original.
"""

from pathlib import Path

from painel.coleta import normalizacao
from painel.coleta.coletores import planalto_capitulos as pc
from painel.coleta.parametros import ParametrosPlanalto

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "planalto" / "lc214_estrutura.html"


def _capitulos(html: bytes | str):
    soup = normalizacao.limpar_html(normalizacao.html_para_soup(html))
    return pc.segmentar(pc.texto_vigente(soup.body), ParametrosPlanalto())


def test_sequencia_livro_titulo_capitulo_do_html_real():
    caps = _capitulos(FIXTURE.read_bytes())
    assert [(c.rotulo, c.titulo) for c in caps] == [
        ("LIVRO I > TÍTULO I > CAPÍTULO I", "DISPOSIÇÕES PRELIMINARES"),
        ("LIVRO I > TÍTULO I > CAPÍTULO II", "DO IBS E DA CBS SOBRE OPERAÇÕES com bens e serviços"),
        ("LIVRO I > TÍTULO I > CAPÍTULO III", "DA OPERACIONALIZAÇÃO DO IBS E DA CBS"),
        ("LIVRO I > TÍTULO II > CAPÍTULO I", "DA DEVOLUÇÃO PERSONALIZADA DO IBS E DA CBS (CASHBACK)"),
        ("LIVRO I > TÍTULO II > CAPÍTULO II-A", "DA INTEGRAÇÃO DO CONTENCIOSO DE IBS E CBS"),
        ("LIVRO II > TÍTULO I", "DISPOSIÇÕES PRELIMINARES"),  # título sem capítulo: segmento próprio
        ("LIVRO II > TÍTULO II > CAPÍTULO I", "DO MOMENTO DE OCORRÊNCIA DO FATO GERADOR"),
        ("LIVRO III > TÍTULO I > CAPÍTULO I", "DA ZONA FRANCA DE MANAUS"),
        ("LIVRO III > TÍTULO I > CAPÍTULO III", "DA DEVOLUÇÃO DO IBS E DA CBS AO TURISTA ESTRANGEIRO"),
        ("LIVRO III > TÍTULO IV", "DISPOSIÇÕES FINAIS"),
    ]
    assert [c.ordem for c in caps] == list(range(1, len(caps) + 1))
    assert [c.trilha for c in caps].count("zona_franca") == 1 and caps[7].trilha == "zona_franca"


def test_remissao_no_meio_do_artigo_nao_muda_o_caminho():
    caps = {c.rotulo: c for c in _capitulos(FIXTURE.read_bytes())}
    # a linha começa com "Título V deste Livro" e "Capítulo III deste Título;": continuam no Capítulo II
    assert "Título V deste Livro" in caps["LIVRO I > TÍTULO I > CAPÍTULO II"].texto
    assert "Capítulo III deste Título;" in caps["LIVRO I > TÍTULO I > CAPÍTULO II"].texto
    assert not any("TÍTULO V" in r or "TÍTULO IX" in r for r in caps)


def test_texto_riscado_por_estilo_fica_fora():
    caps = {c.rotulo: c for c in _capitulos(FIXTURE.read_bytes())}
    cap2 = caps["LIVRO I > TÍTULO I > CAPÍTULO II"].texto
    assert "operações onerosas" in cap2
    assert "qualquer operação com bem" not in cap2  # § 4º riscado (text-decoration:line-through)
    assert "TÍTULO IX" not in cap2  # cabeçalho riscado não abre título


def test_cabecalho_repetido_pela_lc_227_continua_no_capitulo():
    caps = {c.rotulo: c for c in _capitulos(FIXTURE.read_bytes())}
    cap3 = caps["LIVRO III > TÍTULO I > CAPÍTULO III"]
    assert "Art. 471." in cap3.texto  # o artigo vem depois do "LIVRO III / TÍTULO I" reescrito
    assert not any(r.endswith(")") and "(2)" in r for r in caps)  # sem rótulo duplicado


def test_mudanca_so_no_riscado_nao_muda_hash():
    html = FIXTURE.read_bytes()
    antes = [c.hash_normalizado for c in _capitulos(html)]
    depois = [
        c.hash_normalizado for c in _capitulos(html.replace(b"pelo contribuinte.", b"pelo contribuinte em 2026."))
    ]
    assert antes == depois
