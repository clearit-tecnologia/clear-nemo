"""Auxiliares dos testes da 003 (Perfil Fiscal e Mapa): semente, itens com texto extraído e consultas."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from uuid import UUID

import yaml

from painel.nucleo import banco as nbanco
from painel.nucleo.arquivos import Armazenamento
from painel.referencia import semente
from tests.integracao.auxiliares import criar_captura, criar_fonte

RAIZ = Path(__file__).resolve().parents[2]
CONFIG = RAIZ / "config"
ADMS = frozenset({"bianca", "katiane"})
TEXTO_NORMA = (
    "Art. 1º Fica mantido o crédito presumido de IBS na aquisição de bens por estabelecimento situado na "
    "Zona Franca de Manaus.\nArt. 2º Fica extinto o benefício de IPI na compra de equipamentos para revenda "
    "na Amazônia Ocidental, a partir de 1º de janeiro de 2027."
)


def conectar(banco):
    """Conexão em autocommit: os serviços abrem a própria transação e auditam a recusa de acesso na hora."""
    return nbanco.conectar(banco.url_app, autocommit=True)


def documento_v0() -> dict:
    return copy.deepcopy(yaml.safe_load((CONFIG / semente.ARQUIVO_PERFIL).read_text(encoding="utf-8")))


def semear(banco, **kw) -> dict:
    with conectar(banco) as con:
        return semente.semear(con, raiz=kw.pop("raiz", CONFIG), **kw)


def copiar_config(destino: Path) -> Path:
    destino.mkdir(parents=True, exist_ok=True)
    for nome in (semente.ARQUIVO_PERFIL, semente.ARQUIVO_MAPA):
        (destino / nome).write_bytes((CONFIG / nome).read_bytes())
    return destino


_contador = iter(range(1, 10_000))


def criar_item(
    con,
    armazenamento: Armazenamento,
    *,
    papel: str = "oficial",
    texto: str | None = TEXTO_NORMA,
    extracao_falhou: bool = False,
) -> UUID:
    """Item da fonte com o papel pedido; com `texto`, grava a extração bem-sucedida em `classificacao.extracao`."""
    n = next(_contador)
    codigo = f"fonte-{papel}-{n}"
    tipo = "html" if papel == "oficial" else "rss"
    cap = criar_captura(con, criar_fonte(con, codigo, papel=papel, tipo=tipo, url=f"https://exemplo.gov.br/{n}"))
    natureza = "documento" if papel == "oficial" else "manchete"
    item_id = con.execute(
        "INSERT INTO coleta.item (papel, natureza, trilha, titulo, captura_id) "
        "VALUES (%s, %s, 'zona_franca', %s, %s) RETURNING id",
        (papel, natureza, f"Ato de teste {n}", cap),
    ).fetchone()["id"]
    if extracao_falhou:
        con.execute(
            """INSERT INTO classificacao.extracao (item_id, origem_texto, metodo, extrator_versao, resultado,
                 tipo_falha) VALUES (%s, 'documento', 'pdf_ocr', 'teste-1', 'falha', 'texto_nao_extraivel')""",
            (item_id,),
        )
    elif texto is not None:
        conteudo = json.dumps({"paginas": [{"n": 1, "texto": texto}]}, ensure_ascii=False).encode()
        hash_ = armazenamento.salvar(con, conteudo, tipo_mime="application/json")
        con.execute(
            """INSERT INTO classificacao.extracao (item_id, origem_texto, metodo, extrator_versao, resultado,
                 texto_sha256, paginas, caracteres)
               VALUES (%s, 'documento', 'html', 'teste-1', 'sucesso', %s, 1, %s)""",
            (item_id, hash_, len(texto)),
        )
    return item_id


def consulta(banco, sql: str, *params):
    with conectar(banco) as con:
        return con.execute(sql, params or None).fetchall()
