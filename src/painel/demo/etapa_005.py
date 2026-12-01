"""Etapa 005 da semente da demo: pré-diagnósticos gerados pela `gerar()` real com o adaptador `fixo`.

Para cada caso de `dados/005.yaml`: localiza o item da semente da 004 (pelo título, oficial e único), lê a
relevância em `relevancia.vigente` (só `media`/`alta`), confere que os trechos citados existem no texto, cria o
pedido e roda `servico.executar_ate_concluir` com um `ServicoIA` cujo adaptador `fixo` devolve as respostas do
caso. Tudo na transação da semente (o `ServicoIA` usa a mesma conexão, em savepoints). No fim, confere o
`esperado` de cada caso e que nenhum item complementar tem pedido (DIA-01).

Dados fictícios; só em dev/demo (o registro `painel.demo` recusa outros ambientes).
"""

from __future__ import annotations

import json
import logging
from datetime import date, time
from pathlib import Path
from typing import Any

import psycopg
import yaml

from painel.demo import ContextoSemente, SementeDemoRecusada, etapa
from painel.nucleo import fila, tempo
from painel.nucleo.texto import contem_trecho

log = logging.getLogger(__name__)

DADOS = Path(__file__).resolve().parent / "dados"
CHAVE_TRABALHO = "diagnostico:{item}:demo"


class _ConexaoCompartilhada:
    """`with factory() as con` devolve a conexão da semente sem fechá-la; `con.transaction()` vira savepoint."""

    def __init__(self, con: psycopg.Connection) -> None:
        self._con = con

    def __enter__(self) -> psycopg.Connection:
        return self._con

    def __exit__(self, *_: object) -> bool:
        return False


class _ContextoSemente(fila.ContextoTrabalho):
    def __init__(self, con: psycopg.Connection, relogio: Any, servicos: dict[str, Any]) -> None:
        super().__init__(url_banco="", relogio=relogio, servicos=servicos)
        self._con = con

    def conectar(self) -> psycopg.Connection:  # type: ignore[override]
        return _ConexaoCompartilhada(self._con)  # type: ignore[return-value]


def carregar_dados(caminho: Path = DADOS / "005.yaml") -> dict[str, Any]:
    dados = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    if dados.get("versao") != 1 or not dados.get("casos"):
        raise SementeDemoRecusada(f"{caminho.name}: formato inesperado (versao 1 com casos)")
    ids = [c["id"] for c in dados["casos"]]
    if len(ids) != len(set(ids)):
        raise SementeDemoRecusada(f"{caminho.name}: id de caso repetido")
    return dados


def titulos_004(caminho: Path = DADOS / "004.yaml") -> dict[str, dict[str, Any]]:
    """`id` do item da 004 → {titulo, natureza, texto}."""
    dados = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    return {i["id"]: i for i in dados["itens"]}


def _relogio(hoje: date) -> tempo.Relogio:
    agora = tempo.RelogioSistema().agora()
    if tempo.hoje_local_de(agora) == hoje:
        return tempo.RelogioSistema()
    return tempo.RelogioFalso(tempo.local_para_utc(hoje, time(9, 0)))


def _resposta(bruta: dict[str, Any], item_id: str) -> str:
    saida = json.loads(json.dumps(bruta))  # cópia profunda
    for f in saida.get("fundamento", []):
        f.setdefault("item_id", item_id)
    return json.dumps(saida, ensure_ascii=False)


def _item(con: psycopg.Connection, titulo: str, ref: str) -> dict[str, Any]:
    linhas = con.execute("SELECT id, papel, titulo FROM coleta.item WHERE titulo = %s", (titulo,)).fetchall()
    if len(linhas) != 1:
        raise SementeDemoRecusada(f"item {ref!r} da semente da 004: esperado 1 no banco, achados {len(linhas)}")
    if linhas[0]["papel"] != "oficial":
        raise SementeDemoRecusada(f"item {ref!r} não é oficial; complementar não gera diagnóstico (DIA-01)")
    return linhas[0]


def _relevancia(con: psycopg.Connection, item_id: str, ref: str) -> dict[str, Any]:
    if con.execute("SELECT to_regclass('relevancia.vigente') AS v").fetchone()["v"] is None:
        raise SementeDemoRecusada("relevancia.vigente não existe: a etapa 005 depende da 004")
    r = con.execute(
        "SELECT id, relevancia_final, papel FROM relevancia.vigente WHERE item_id = %s", (item_id,)
    ).fetchone()
    if r is None or r["relevancia_final"] not in ("media", "alta") or r["papel"] != "oficial":
        raise SementeDemoRecusada(
            f"item {ref!r} sem relevância oficial média/alta na 004 ({r['relevancia_final'] if r else 'sem avaliação'})"
        )
    return r


def _conferir(con: psycopg.Connection, caso: dict[str, Any], diag: dict[str, Any] | None, pedido_id: str) -> None:
    from painel.diagnostico import consulta

    esp = caso.get("esperado") or {}
    if diag is None:
        raise SementeDemoRecusada(f"caso {caso['id']}: diagnóstico não foi gerado")
    det = consulta.detalhe(con, diag["id"])
    assert det is not None
    descartes = con.execute(
        "SELECT motivo FROM diagnostico.descarte WHERE pedido_id = %s AND escopo = 'saida' ORDER BY id", (pedido_id,)
    ).fetchall()
    obtido = {
        "rn19": any(a["origem"] == "regra_rn19" for a in det["acoes"]),
        "briefing": det["briefing"] is not None,
        "prazo_pendente": bool(det["briefing"] and det["briefing"]["prazo_pendente"]),
        "baixa_confianca": det["baixa_confianca"],
        "juridico": det["juridico"]["requer"],
        "juridico_origem": det["juridico"]["origem"],
        "termo": det["juridico"]["termos"][0] if det["juridico"]["termos"] else None,
        "descartes": len(descartes),
        "descarte_motivo": descartes[0]["motivo"] if descartes else None,
        "tentativas": det["versao"]["tentativas"],
        "efeito": det["efeito"],
        "vigencia_pendente": det["vigencia_pendente"],
    }
    # `juridico_origem` usa os nomes da tela (`categoria` para a origem `regra` do banco)
    divergentes = {k: (v, obtido.get(k)) for k, v in esp.items() if obtido.get(k) != v}
    if divergentes:
        raise SementeDemoRecusada(f"caso {caso['id']}: diferente do esperado (esperado, obtido): {divergentes}")


def semear_005(
    con: psycopg.Connection,
    hoje: date,
    *,
    armazenamento: Any,
    ambiente: str = "demo",
    dados: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """`dados`: casos no formato de `005.yaml` (padrão: o próprio arquivo); a etapa 006 acrescenta um caso."""
    from painel.diagnostico import configuracao, persistencia, servico
    from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
    from painel.nucleo.ia.configuracao import carregar_tarefas
    from painel.nucleo.ia.privacidade import GuardaPrivacidade
    from painel.nucleo.ia.servico import ServicoIA

    dados = dados if dados is not None else carregar_dados()
    itens_004 = titulos_004()
    cfg = configuracao.carregar()
    tarefas = carregar_tarefas(Path("config/ia.yaml"))
    relogio = _relogio(hoje)
    resumo: dict[str, Any] = {"gerados": [], "ja_existentes": [], "complementares_com_pedido": 0}

    for caso in dados["casos"]:
        ref = caso["item"]
        if ref not in itens_004:
            raise SementeDemoRecusada(f"caso {caso['id']}: item {ref!r} não está em dados/004.yaml")
        item = _item(con, itens_004[ref]["titulo"], ref)
        item_id = str(item["id"])
        chave = CHAVE_TRABALHO.format(item=item_id)
        existente = con.execute(
            """SELECT p.id, d.id AS diagnostico_id FROM diagnostico.pedido p
               LEFT JOIN diagnostico.diagnostico d ON d.pedido_id = p.id WHERE p.chave_trabalho = %s""",
            (chave,),
        ).fetchone()
        if existente is not None:  # idempotente: a semente já rodou para este item
            resumo["ja_existentes"].append(caso["id"])
            continue
        rel = _relevancia(con, item_id, ref)
        if len(caso["respostas"]) > cfg.max_tentativas:
            raise SementeDemoRecusada(f"caso {caso['id']}: mais respostas que tentativas ({cfg.max_tentativas})")

        from painel.classificacao.tarefas import carregar_item

        texto = carregar_item(con, armazenamento, item_id)[0]
        completo = f"{texto.titulo}\n{texto.texto}"
        for r in caso["respostas"]:
            for f in r.get("fundamento", []):
                if f.get("item_id", item_id) == item_id and not contem_trecho(completo, f["trecho"]):
                    raise SementeDemoRecusada(f"caso {caso['id']}: trecho não literal no item {ref!r}: {f['trecho']!r}")

        agora = relogio.agora()
        pedido_id = persistencia.criar_pedido(
            con,
            item_id=item_id,
            relevancia=rel["relevancia_final"],
            motivo="relevancia",
            referencia_sla_em=agora,
            agora=agora,
            sla_min=cfg.sla_min,
            chave_trabalho=chave,
            avaliacao_id=str(rel["id"]),
        )
        ia = ServicoIA(
            AdaptadorFixo(ambiente=ambiente, respostas=[_resposta(r, item_id) for r in caso["respostas"]]),
            lambda: _ConexaoCompartilhada(con),
            armazenamento,
            relogio,
            tarefas,
            GuardaPrivacidade(),
        )
        ctx = _ContextoSemente(con, relogio, {"ia": ia, "armazenamento": armazenamento, "config_diagnostico": cfg})
        try:
            gerado, tentativas = servico.executar_ate_concluir(ctx, con, pedido_id, max_tentativas=cfg.max_tentativas)
        except fila.Adiar as erro:
            raise SementeDemoRecusada(f"caso {caso['id']}: {erro.detalhe} (rode a etapa 003 antes)") from None
        if not gerado:
            raise SementeDemoRecusada(f"caso {caso['id']}: diagnóstico falhou após {tentativas} tentativa(s)")
        diag = con.execute("SELECT id FROM diagnostico.diagnostico WHERE pedido_id = %s", (pedido_id,)).fetchone()
        _conferir(con, caso, diag, pedido_id)
        resumo["gerados"].append(caso["id"])

    complementares = con.execute(
        """SELECT count(*) AS n FROM diagnostico.pedido p JOIN coleta.item i ON i.id = p.item_id
           WHERE i.papel <> 'oficial'"""
    ).fetchone()["n"]
    if complementares:
        raise SementeDemoRecusada(f"{complementares} pedido(s) de diagnóstico para item complementar (DIA-01)")
    resumo["complementares_com_pedido"] = 0
    log.info("semente da demo 005", extra={"gerados": len(resumo["gerados"]), "ja": len(resumo["ja_existentes"])})
    return resumo


@etapa("005", depende=("004",))
def etapa_005(ctx: ContextoSemente) -> dict[str, Any]:
    return semear_005(ctx.con, ctx.hoje, armazenamento=ctx.armazenamento, ambiente=ctx.ambiente)
