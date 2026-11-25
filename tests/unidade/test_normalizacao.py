from painel.coleta import normalizacao as n

PAGINA = """<html><head><script>var x = {t};</script><style>.a{{}}</style></head><body>
<main><h1>Resoluções</h1><p>Resolução CGIBS nº 5/2026</p><!-- gerado {t} --></main>
<footer>Acesso em 29/10/2026 {t}</footer></body></html>"""


def test_paginas_que_diferem_so_no_horario_de_acesso_tem_o_mesmo_hash():
    a = n.texto_de_html(PAGINA.format(t="10:31"))
    b = n.texto_de_html(PAGINA.format(t="14:05:59"))
    assert n.hash_texto(n.normalizar(a)) == n.hash_texto(n.normalizar(b))


def test_ruido_configurado_remove_data_de_acesso():
    a = n.texto_de_html(PAGINA.format(t="10:31"))
    b = n.texto_de_html(PAGINA.format(t="10:31").replace("29/10/2026", "30/10/2026"))
    assert n.normalizar(a) != n.normalizar(b)
    ruidos = [r"acesso em \d{2}/\d{2}/\d{4}"]
    assert n.normalizar(a, ruidos) == n.normalizar(b, ruidos)


def test_mudanca_real_muda_o_hash():
    a = n.texto_de_html(PAGINA.format(t="10:31"))
    b = n.texto_de_html(PAGINA.format(t="10:31").replace("5/2026", "6/2026"))
    assert n.normalizar(a) != n.normalizar(b)


def test_script_estilo_e_comentario_nao_contam():
    texto = n.texto_de_html(PAGINA.format(t="10:31"), "main")
    assert "var x" not in texto and "gerado" not in texto and "Resolução CGIBS" in texto


def test_seletor_ausente_devolve_none():
    assert n.texto_de_html("<html><body><p>x</p></body></html>", "main") is None


def test_nfc_espacos_e_caixa():
    assert n.normalizar("Resolução   CGIBS\n\tNº 5") == n.normalizar("resoluçãO cgibs nº 5")


def test_versao_muda_com_os_ruidos():
    assert n.versao([]) != n.versao(["x"])
    assert n.versao(None) == n.versao([])
