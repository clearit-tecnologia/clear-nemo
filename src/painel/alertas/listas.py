"""Listas versionadas e conferência da composição entre agendamento e entrega."""

import hashlib
import re
from pathlib import Path

import yaml

from painel.alertas.regras import LISTAS
from painel.nucleo import auditoria
from painel.nucleo.config import ConfiguracaoInvalida


def ler(caminho: Path):
    try:
        dados = yaml.safe_load(caminho.read_text())
    except (OSError, yaml.YAMLError):
        raise ConfiguracaoInvalida("Não foi possível ler as listas de alertas.") from None
    if (
        not isinstance(dados, dict)
        or set(dados) != {"listas", "versao_formato"}
        or dados["versao_formato"] != 2
        or not isinstance(dados["listas"], dict)
        or set(dados["listas"]) != set(LISTAS)
    ):
        raise ConfiguracaoInvalida("Formato de listas inválido.")
    for nome, lista in dados["listas"].items():
        if (
            not isinstance(lista, dict)
            or set(lista) - {"permitidos", "ativos", "teams"}
            or "permitidos" not in lista
            or lista.get("teams", []) not in ([], [nome])
        ):
            raise ConfiguracaoInvalida("Campos inválidos na lista de alertas.")
        lista.setdefault("ativos", lista["permitidos"])
        for k in ("permitidos", "ativos"):
            valores = lista[k]
            if (
                not isinstance(valores, list)
                or not all(
                    isinstance(v, str) and re.fullmatch(r"[a-z0-9._+-]+@[a-z0-9.-]+[.][a-z]+", v) for v in valores
                )
                or len(set(valores)) != len(valores)
            ):
                raise ConfiguracaoInvalida("Endereço inválido ou repetido.")
            lista[k] = sorted(valores)
        for v in lista["ativos"]:
            if v not in lista["permitidos"]:
                raise ConfiguracaoInvalida(f"Destinatário fora da lista permitida: {v}")
    return dados["listas"]


def estado(con, nome):
    v = con.execute("SELECT numero,permitidos FROM alertas.lista_vigente WHERE lista=%s", (nome,)).fetchone()
    ativos = con.execute(
        "SELECT endereco,ator_id FROM alertas.destinatario WHERE lista=%s AND ativo ORDER BY endereco", (nome,)
    ).fetchall()
    return {
        "numero": v["numero"] if v else 0,
        "permitidos": v["permitidos"] if v else [],
        "ativos": [x["endereco"] for x in ativos],
        "atores": [x["ator_id"] for x in ativos],
    }


def assinatura(con, nome):
    atual = estado(con, nome)
    if not atual["numero"]:
        return None
    if set(atual["ativos"]) - set(atual["permitidos"]):
        return "invalida"
    return hashlib.sha256(repr(atual).encode()).hexdigest()


def sincronizar(con, caminho: Path, ator: str, justificativa: str):
    listas = ler(caminho)
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(727009, 5)")
        for nome, lista in listas.items():
            antes = estado(con, nome)
            if not antes["numero"] or any(antes[k] != lista[k] for k in ("permitidos", "ativos")):
                con.execute(
                    """INSERT INTO alertas.lista_versao(lista,numero,permitidos,autor,justificativa)
                            VALUES (%s,%s,%s,%s,%s)""",
                    (nome, antes["numero"] + 1, lista["permitidos"], ator, justificativa),
                )
                con.execute("UPDATE alertas.destinatario SET ativo=false WHERE lista=%s AND ativo", (nome,))
                for endereco in lista["ativos"]:
                    con.execute(
                        """INSERT INTO alertas.destinatario(lista,endereco,nome,criado_por)
                          VALUES (%s,%s,%s,%s) ON CONFLICT (lista,endereco) DO UPDATE SET ativo=true""",
                        (nome, endereco, endereco.split("@")[0], ator),
                    )
            auditoria.registrar(
                con,
                ator=ator,
                tipo_ator="pessoa",
                entidade="alertas.lista",
                entidade_id=nome,
                operacao="sincronizar",
                antes=antes,
                depois=estado(con, nome),
                justificativa=justificativa,
                origem="cli",
            )
