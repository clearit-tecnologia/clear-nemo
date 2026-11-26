"""Erros esperados na CLI saem como mensagem curta (código 2), sem traceback."""

from painel import cli
from painel.nucleo import banco
from painel.referencia import cargas
from painel.referencia.acesso import AcessoNegado


class _Con:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_acesso_negado_mensagem_curta_sem_traceback(monkeypatch, capsys):
    def negar(*a, **k):
        raise AcessoNegado("Somente administradoras podem decidir cargas de referência.")

    monkeypatch.setattr(cargas, "decidir", negar)
    monkeypatch.setattr(cli, "_url_banco", lambda: "postgresql://ignorado")
    monkeypatch.setattr(banco, "conectar", lambda *a, **k: _Con())
    rc = cli.main(["referencia", "decidir", "1", "aprovada", "--ator", "x", "--justificativa", "y"])
    saida = capsys.readouterr()
    assert rc == 2
    assert "erro: Somente administradoras" in saida.err
    assert "Traceback" not in saida.err + saida.out


def test_erro_inesperado_continua_com_codigo_1(monkeypatch):
    def quebrar(*a, **k):
        raise RuntimeError("defeito")

    monkeypatch.setattr(cargas, "decidir", quebrar)
    monkeypatch.setattr(cli, "_url_banco", lambda: "postgresql://ignorado")
    monkeypatch.setattr(banco, "conectar", lambda *a, **k: _Con())
    assert cli.main(["referencia", "decidir", "1", "aprovada", "--ator", "x", "--justificativa", "y"]) == 1
