import stat

import pytest

from painel.nucleo import banco as nbanco
from painel.nucleo.arquivos import Armazenamento, ArquivoCorrompido, sha256


def test_salvar_abrir_verificar(banco, tmp_path):
    arm = Armazenamento(tmp_path)
    conteudo = b"%PDF-1.7 resolucao cgibs"
    with nbanco.transacao(banco.url_app) as con:
        h = arm.salvar(con, conteudo, tipo_mime="application/pdf", nome_original="r.pdf")
        h2 = arm.salvar(con, conteudo)
    assert h == h2 == sha256(conteudo)
    caminho = arm.caminho(h)
    assert caminho == tmp_path / "sha256" / h[:2] / h[2:4] / h
    assert not caminho.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    assert arm.abrir(h) == conteudo
    assert arm.verificar(h)
    with nbanco.conectar(banco.url_app) as con:
        linhas = con.execute("SELECT sha256, tamanho, tipo_mime FROM nucleo.arquivo").fetchall()
    assert linhas == [{"sha256": h, "tamanho": len(conteudo), "tipo_mime": "application/pdf"}]
    assert len(list((tmp_path / "sha256").rglob("*"))) == 3  # ab/, ab/cd/, arquivo


def test_arquivo_adulterado_e_detectado(banco, tmp_path):
    arm = Armazenamento(tmp_path)
    with nbanco.transacao(banco.url_app) as con:
        h = arm.salvar(con, b"original")
    caminho = arm.caminho(h)
    caminho.chmod(0o644)
    caminho.write_bytes(b"adulterado")
    assert not arm.verificar(h)
    with pytest.raises(ArquivoCorrompido):
        arm.abrir(h)
    with pytest.raises(ArquivoCorrompido), nbanco.transacao(banco.url_app) as con:
        arm.salvar(con, b"original")


def test_hash_invalido_recusado(tmp_path):
    with pytest.raises(ValueError):
        Armazenamento(tmp_path).caminho("../../etc/passwd")
