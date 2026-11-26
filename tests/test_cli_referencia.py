"""CLI da referência: leitura do arquivo com limite, ambiente e k só pela configuração validada (auditoria de
segurança/LGPD de 26/11/2026)."""

from __future__ import annotations

import os
import stat

import pytest

from painel import cli
from painel.nucleo import banco
from painel.referencia import cargas, csv_contrato, pendencias, resumo, semente
from painel.referencia.acesso import AcessoNegado


class _Con:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def sem_banco(monkeypatch):
    monkeypatch.setattr(cli, "_url_banco", lambda: "postgresql://ignorado")
    monkeypatch.setattr(cli, "_armazenamento", lambda: None)
    monkeypatch.setattr(banco, "conectar", lambda *a, **k: _Con())


@pytest.fixture
def chamadas(monkeypatch, sem_banco):
    """Registra autorização e carga; a carga devolve id 1 e a listagem mostra uma proposta."""
    feito: list[tuple[str, object]] = []
    monkeypatch.setattr(cargas, "autorizar_carga", lambda con, ator, **kw: feito.append(("autorizar", ator)))

    def carregar(con, arm, **kw):
        feito.append(("carregar", kw["conteudo"]))
        return 1

    monkeypatch.setattr(cargas, "carregar", carregar)
    monkeypatch.setattr(cargas, "listar", lambda con, tabela=None: [
        {"id": 1, "resultado": "aguardando_aprovacao", "aceitas": 1, "rejeitadas": 0, "pendencias": 0,
         "comparacao": {}}
    ])  # fmt: skip
    monkeypatch.setattr(cargas, "erros", lambda con, carga_id: [])
    return feito


def _carregar(caminho) -> int:
    return cli.main(["referencia", "carregar", "clientes_publicos", str(caminho), "--ator", "bianca"])


def test_carregar_le_o_arquivo_depois_de_autorizar(tmp_path, chamadas):
    arquivo = tmp_path / "clientes.csv"
    arquivo.write_bytes(b"cnpj,razao_social,esfera,uf,municipio\n")
    assert _carregar(arquivo) == 0
    assert chamadas == [("autorizar", "bianca"), ("carregar", arquivo.read_bytes())]


def test_carregar_autoriza_antes_de_ler(tmp_path, monkeypatch, sem_banco, capsys):
    arquivo = tmp_path / "clientes.csv"
    arquivo.write_bytes(b"conteudo")
    arquivo.chmod(0)  # ler daria PermissionError (código 1); recusar antes de ler dá a mensagem de acesso

    def negar(con, ator, **kw):
        raise AcessoNegado("Somente administradoras podem carregar tabelas de referência.")

    monkeypatch.setattr(cargas, "autorizar_carga", negar)
    try:
        assert _carregar(arquivo) == 2
    finally:
        arquivo.chmod(0o600)
    assert "Somente administradoras" in capsys.readouterr().err


@pytest.mark.parametrize("tipo", ["diretorio", "fifo"])
def test_carregar_aceita_so_arquivo_regular(tmp_path, chamadas, capsys, tipo):
    import signal

    caminho = tmp_path / "entrada"
    if tipo == "diretorio":
        caminho.mkdir()
    else:
        os.mkfifo(caminho)  # abrir para leitura bloquearia: a recusa vem do stat, antes de abrir

    def travou(*a):
        raise TimeoutError("a CLI tentou ler o FIFO e travou")

    anterior = signal.signal(signal.SIGALRM, travou)
    signal.alarm(10)
    try:
        assert _carregar(caminho) == 2
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, anterior)
    assert "não é um arquivo regular" in capsys.readouterr().err
    assert chamadas == []


def test_carregar_recusa_arquivo_acima_do_limite_antes_de_ler(tmp_path, chamadas, capsys):
    arquivo = tmp_path / "grande.csv"
    with arquivo.open("wb") as f:
        f.truncate(csv_contrato.MAX_BYTES_PADRAO + 1)  # esparso: não ocupa disco
    assert _carregar(arquivo) == 2
    assert f"o limite é {csv_contrato.MAX_BYTES_PADRAO} bytes" in capsys.readouterr().err
    assert chamadas == []


def test_leitura_limitada_le_no_maximo_limite_mais_um(tmp_path, monkeypatch):
    """Arquivo que cresce entre o stat e a leitura: a leitura para em limite + 1 e recusa."""
    arquivo = tmp_path / "cresce.csv"
    arquivo.write_bytes(b"x" * 100)
    real_fstat = os.fstat
    pequeno = os.stat_result((stat.S_IFREG | 0o600, 0, 0, 1, 0, 0, 5, 0, 0, 0))
    monkeypatch.setattr(cli.os, "stat", lambda *a, **k: pequeno)
    monkeypatch.setattr(cli.os, "fstat", lambda fd: pequeno if fd >= 0 else real_fstat(fd))
    lidos: list[int] = []
    real_read = os.read

    def ler(fd, n):
        lidos.append(n)
        return real_read(fd, n)

    monkeypatch.setattr(cli.os, "read", ler)
    with pytest.raises(cargas.CargaInvalida, match="o limite é 10 bytes"):
        cli._ler_arquivo_limitado(arquivo, 10)
    assert sum(lidos) <= 11 + 1 and max(lidos) <= 11
    assert cli._ler_arquivo_limitado(arquivo, 200) == b"x" * 100


@pytest.mark.parametrize("comando", [["referencia", "resumo"], ["referencia", "pendencias"], ["referencia", "semear"]])
@pytest.mark.parametrize("ambiente", [None, "", "Producao", "prod"])
def test_ambiente_ausente_ou_invalido_falha_fechado(monkeypatch, sem_banco, capsys, comando, ambiente):
    chamado: list[str] = []
    monkeypatch.setattr(resumo, "resumo_agregado", lambda *a, **k: chamado.append("resumo"))
    monkeypatch.setattr(pendencias, "pendencias", lambda *a, **k: chamado.append("pendencias") or [])
    monkeypatch.setattr(semente, "semear", lambda *a, **k: chamado.append("semear") or {})
    if ambiente is None:
        monkeypatch.delenv("PAINEL_AMBIENTE", raising=False)
    else:
        monkeypatch.setenv("PAINEL_AMBIENTE", ambiente)
    assert cli.main(comando) == 2
    assert "PAINEL_AMBIENTE" in capsys.readouterr().err
    assert chamado == []


def test_semear_le_producao_do_config(monkeypatch, sem_banco):
    recebido: dict = {}
    monkeypatch.setattr(semente, "semear", lambda con, **kw: recebido.update(kw) or {})
    monkeypatch.setenv("PAINEL_AMBIENTE", "producao")
    assert cli.main(["referencia", "semear"]) == 0
    assert recebido["producao"] is True


@pytest.mark.parametrize(("k", "rc"), [("1", 2), ("2", 2), ("x", 2), ("3", 0), ("5", 0)])
def test_resumo_usa_k_configurado_e_recusa_menor_que_3(monkeypatch, sem_banco, capsys, k, rc):
    recebido: dict = {}

    def agregado(con, fonte, k_minimo):
        recebido["k"] = k_minimo
        return resumo.resumo_da_diferenca(k_minimo=k_minimo)

    monkeypatch.setattr(resumo, "resumo_agregado", agregado)
    monkeypatch.setenv("PAINEL_AMBIENTE", "dev")
    monkeypatch.delenv("PAINEL_REFERENCIA_FONTE", raising=False)
    monkeypatch.setenv("PAINEL_REFERENCIA_RESUMO_K_MINIMO", k)
    assert cli.main(["referencia", "resumo"]) == rc
    if rc == 0:
        assert recebido["k"] == int(k)
    else:
        assert recebido == {} and "PAINEL_REFERENCIA_RESUMO_K_MINIMO" in capsys.readouterr().err
