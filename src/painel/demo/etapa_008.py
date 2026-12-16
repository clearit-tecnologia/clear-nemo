"""Etapa 008 da semente da demo: dois itens fictícios a mais para os blocos do Dashboard.

Usa o mesmo mecanismo da etapa 004 (`etapa_004`: item, classificação pela 002 e avaliação pela lógica real da 004,
camada 2 pelo adaptador `fixo`), com os dados de `dados/008.yaml` e ids `uuid5("demo:008:<id>")`:
- um item `alta` com vigência em 3 dias → "Prioridades da semana";
- um item com vigência não identificada → "Pendências de processamento" (fila de revisão da 002).
No fim confere o `esperado` de cada item e os blocos do Dashboard; divergência desfaz a semente inteira.
"""

from __future__ import annotations

import dataclasses
import logging
from pathlib import Path
from typing import Any

from painel.demo import ContextoSemente, SementeDemoRecusada, etapa, id_demo
from painel.demo import etapa_004 as e004

log = logging.getLogger(__name__)
DADOS = Path(__file__).resolve().parent / "dados" / "008.yaml"
ID_ALTA = "d008-01-locacao-recolhimento-segregado"
ID_SEM_VIGENCIA = "d008-02-cclasstrib-servicos-ti"


def item_id(id_: str) -> str:
    return str(id_demo("008", id_))


def _servico_ia(ctx: ContextoSemente):
    from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
    from painel.nucleo.ia.configuracao import carregar_tarefas
    from painel.nucleo.ia.privacidade import GuardaPrivacidade
    from painel.nucleo.ia.servico import ServicoIA
    from painel.nucleo.tempo import RelogioSistema

    servico = ServicoIA(
        AdaptadorFixo(ambiente=ctx.ambiente, respostas=[]),
        e004._MesmaConexao(ctx.con),
        ctx.armazenamento,
        RelogioSistema(),
        carregar_tarefas(),
        GuardaPrivacidade(),
    )
    servico.registrar_artefatos()
    return servico


def _resumo_referencia(ctx: ContextoSemente) -> str:
    from painel.nucleo.config import AMBIENTES
    from painel.referencia import resumo as rresumo
    from painel.referencia.fontes import criar_fonte

    ambiente_fonte = ctx.ambiente if ctx.ambiente in AMBIENTES else "dev"
    return rresumo.resumo_agregado(
        ctx.con, criar_fonte(ambiente=ambiente_fonte), rresumo.k_minimo_configurado()
    ).como_texto()


def conferir_blocos(ctx: ContextoSemente) -> list[str]:
    """Os itens da 008 aparecem onde o Dashboard promete: o `alta` nas Prioridades (ou como diagnóstico pendente)
    e o sem vigência na fila de revisão contada nas Pendências; os dois na linha do tempo de vigências."""
    from painel.dashboard import servico as dashboard

    erros = []
    alta = item_id(ID_ALTA)
    pr = dashboard.prioridades(ctx.con, ctx.hoje)
    if not any(linha.item_id == alta for linha in pr.linhas):
        erros.append(f"{ID_ALTA}: fora das Prioridades da semana")
    p = dashboard.pendencias(ctx.con)
    na_fila = ctx.con.execute(
        "SELECT 1 FROM classificacao.fila_revisao WHERE item_id = %s AND motivo = 'vigencia_nao_identificada'",
        (item_id(ID_SEM_VIGENCIA),),
    ).fetchone()
    if not na_fila or p.fila.vigencia_nao_identificada < 1:
        erros.append(f"{ID_SEM_VIGENCIA}: fora da fila de vigência não identificada")
    linha = dashboard.linha_do_tempo(ctx.con, ctx.hoje)
    if not any(d.item_id == alta for d in linha.proximos):
        erros.append(f"{ID_ALTA}: fora da linha do tempo de vigências")
    if not any(s.item_id == item_id(ID_SEM_VIGENCIA) for s in linha.nao_identificadas):
        erros.append(f'{ID_SEM_VIGENCIA}: fora da seção "Vigência não identificada"')
    return erros


@etapa("008", depende=("004", "005"))
def semear_008(ctx: ContextoSemente) -> dict[str, Any]:
    from painel.referencia.perfil import LeitorPerfil
    from painel.relevancia import config as rconfig
    from painel.relevancia.tipos import PerfilRelevancia

    con = ctx.con
    dados = e004.carregar_dados(DADOS)
    cfg = rconfig.carregar()
    perfil = PerfilRelevancia.de_vigente(LeitorPerfil().vigente(con))
    fontes = e004._fontes(con, {i.fonte for i in dados.itens})
    agora = ctx.con.execute("SELECT now() AS agora").fetchone()["agora"]
    itens = [dataclasses.replace(e004.resolver(y, ctx.hoje), item_id=item_id(y.id)) for y in dados.itens]
    novos = [it for it in itens if not con.execute("SELECT 1 FROM coleta.item WHERE id = %s", (it.item_id,)).fetchone()]
    if novos:
        servico, resumo = _servico_ia(ctx), _resumo_referencia(ctx)
        capturas: dict[str, int] = {}
        for it in novos:
            fonte = fontes[it.y.fonte]
            if fonte["fonte_codigo"] not in capturas:
                capturas[fonte["fonte_codigo"]] = e004._captura(con, fonte, agora)
            e004._gravar_item(ctx, it, fonte, capturas[fonte["fonte_codigo"]], agora)
            e004._gravar_classificacao(ctx, it, fonte["papel"], perfil.versao)
            e004._avaliar(ctx, it, servico, perfil, cfg, resumo)
    erros = [e for it in itens for e in e004._conferir(ctx, it, cfg)] + conferir_blocos(ctx)
    if erros:
        raise SementeDemoRecusada("semente da 008 diverge do esperado; nada foi gravado:\n- " + "\n- ".join(erros))
    return {"itens_criados": len(novos), "itens_existentes": len(itens) - len(novos)}
