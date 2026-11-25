import psycopg
import pytest

from painel.nucleo import migracoes
from tests.conftest import MIGRACOES

TABELAS_SQL = """
SELECT c.oid::regclass::text AS tabela, obj_description(c.oid, 'pg_class') AS comentario
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'public')
  AND n.nspname NOT LIKE 'pg_%'
ORDER BY 1
"""


def _imutaveis(con) -> list[str]:
    return [r[0] for r in con.execute(TABELAS_SQL).fetchall() if not (r[1] or "").startswith("MUTÁVEL:")]


def test_toda_tabela_imutavel_tem_gatilhos_e_revogacao(banco):
    with psycopg.connect(banco.url_admin) as con:
        tabelas = _imutaveis(con)
        assert "nucleo.evento" in tabelas and "nucleo.auditoria" in tabelas
        for tabela in tabelas:
            gatilhos = {
                r[0]
                for r in con.execute(
                    "SELECT tgname FROM pg_trigger WHERE tgrelid = %s::regclass AND NOT tgisinternal",
                    (tabela,),
                )
            }
            assert {"imutavel_linha", "imutavel_trunc"} <= gatilhos, f"{tabela} sem gatilhos de imutabilidade"
            for privilegio in ("UPDATE", "DELETE", "TRUNCATE"):
                tem = con.execute(
                    "SELECT has_table_privilege('painel_app', %s, %s)", (tabela, privilegio)
                ).fetchone()[0]
                assert not tem, f"painel_app tem {privilegio} em {tabela}"


@pytest.mark.parametrize(
    "comando",
    ["UPDATE nucleo.auditoria SET ator = 'x'", "DELETE FROM nucleo.auditoria", "TRUNCATE nucleo.auditoria"],
)
def test_alteracao_recusada_inclusive_para_o_dono(banco, comando):
    with psycopg.connect(banco.url_admin) as con:
        con.execute(
            "INSERT INTO nucleo.auditoria (ator, tipo_ator, entidade, entidade_id, operacao, origem) "
            "VALUES ('teste', 'sistema', 'x', '1', 'criar', 'teste')"
        )
        con.commit()
        con.execute("SET ROLE painel_migracao")
        with pytest.raises(psycopg.errors.RaiseException, match="Registro imutável"):
            con.execute(comando)


def test_painel_app_nao_altera(banco):
    with psycopg.connect(banco.url_app) as con:
        con.execute("INSERT INTO nucleo.arquivo (sha256, tamanho) VALUES (%s, 1)", ("a" * 64,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            con.execute("UPDATE nucleo.arquivo SET tamanho = 2")


def test_migracao_alterada_e_recusada(banco, tmp_path):
    for arquivo in MIGRACOES.glob("*.sql"):
        (tmp_path / arquivo.name).write_bytes(arquivo.read_bytes())
    alvo = tmp_path / "0001_nucleo.sql"
    alvo.write_text(alvo.read_text() + "\n-- alterada\n")
    with pytest.raises(migracoes.MigracaoRecusada, match=r"0001_nucleo\.sql"):
        migracoes.aplicar(banco.url_admin, tmp_path)


def test_reaplicar_nao_faz_nada(banco):
    assert migracoes.aplicar(banco.url_admin, MIGRACOES) == []


def test_extensao_vector(banco):
    with psycopg.connect(banco.url_admin) as con:
        assert con.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'").fetchone()
