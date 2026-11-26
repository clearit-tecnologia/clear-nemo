"""Serviço `admin` do Compose e runbook da referência (auditoria de segurança/LGPD de 26/11/2026)."""

from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]


def _servicos() -> dict:
    return yaml.safe_load((RAIZ / "compose.yaml").read_text(encoding="utf-8"))["services"]


def test_servico_admin_so_por_perfil_com_entrada_somente_leitura():
    s = _servicos()
    admin, semear = s["admin"], s["semear"]
    assert admin["build"] == semear["build"] and admin["env_file"] == semear["env_file"]
    assert admin["profiles"] == ["admin"]  # `docker compose up` não sobe
    assert "restart" not in admin and "command" not in admin
    volumes_trabalhador = [v for v in s["trabalhador"]["volumes"] if v.startswith("originais:")]
    assert volumes_trabalhador and set(volumes_trabalhador) <= set(admin["volumes"])
    assert "./entrada:/entrada:ro" in admin["volumes"]
    assert all("profiles" not in svc for nome, svc in s.items() if nome != "admin")


def test_entrada_fora_do_git():
    linhas = (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "entrada/" in linhas


def test_runbook_usa_o_servico_admin():
    texto = (RAIZ / "docs" / "runbook-referencia.md").read_text(encoding="utf-8")
    assert "docker compose run --rm admin referencia carregar clientes_publicos /entrada/clientes.csv --ator" in texto
    assert "`docker compose run --rm admin ...`" in texto
    assert "run --rm semear" not in texto and "-v " not in texto
