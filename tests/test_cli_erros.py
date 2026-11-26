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


def test_perfil_corrompido_mensagem_curta_sem_traceback(monkeypatch, capsys):
    from painel.referencia import perfil

    def corrompido(*a, **k):
        raise perfil.PerfilCorrompido("A versão 3 do Perfil Fiscal não confere com o SHA-256 gravado")

    monkeypatch.setattr(perfil.LeitorPerfil, "vigente", corrompido)
    monkeypatch.setattr(cli, "_url_banco", lambda: "postgresql://ignorado")
    monkeypatch.setattr(banco, "conectar", lambda *a, **k: _Con())
    rc = cli.main(["perfil", "mostrar"])
    saida = capsys.readouterr()
    assert rc == 2
    assert "erro: A versão 3 do Perfil Fiscal não confere" in saida.err
    assert "Traceback" not in saida.err + saida.out


def test_mapa_decidir_repassa_evidencia_substituto_e_base_legal(monkeypatch):
    import uuid

    from painel.referencia import mapa

    recebido: dict = {}
    monkeypatch.setattr(mapa, "decidir_sugestao", lambda con, arm, **kw: recebido.update(kw))
    monkeypatch.setattr(cli, "_url_banco", lambda: "postgresql://ignorado")
    monkeypatch.setattr(cli, "_armazenamento", lambda: None)
    monkeypatch.setattr(banco, "conectar", lambda *a, **k: _Con())
    sid, item = uuid.uuid4(), uuid.uuid4()
    rc = cli.main([
        "mapa", "decidir", str(sid), "aceitar", "--ator", "bianca", "--justificativa", "ok", "--item", str(item),
        "--trecho", "trecho literal", "--substituido-por", "zfm_b", "--base-legal", "Lei fictícia 1",
    ])  # fmt: skip
    assert rc == 0
    assert recebido == {
        "sugestao_id": sid, "decisao": "aceitar", "ator": "bianca", "justificativa": "ok", "evidencia_item_id": item,
        "evidencia_trecho": "trecho literal", "substituido_por": "zfm_b", "base_legal": "Lei fictícia 1",
    }  # fmt: skip


def test_mapa_status_repassa_a_sugestao(monkeypatch):
    import uuid

    from painel.referencia import mapa

    recebido: dict = {}

    def mudar(con, arm, **kw):
        recebido.update(kw)
        return 7

    monkeypatch.setattr(mapa, "mudar_status", mudar)
    monkeypatch.setattr(cli, "_url_banco", lambda: "postgresql://ignorado")
    monkeypatch.setattr(cli, "_armazenamento", lambda: None)
    monkeypatch.setattr(banco, "conectar", lambda *a, **k: _Con())
    sid = uuid.uuid4()
    rc = cli.main(["mapa", "status", "zfm_a", "extinto", "--ator", "bianca", "--justificativa", "ok",
                   "--sugestao", str(sid)])  # fmt: skip
    assert rc == 0 and recebido["sugestao_id"] == sid
