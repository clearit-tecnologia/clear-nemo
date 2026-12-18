"""Etapa 007 da semente da demo: base do chatbot e 3 perguntas de exemplo, pela lógica real (`painel.chatbot`).

1. Indexa os itens oficiais da semente 004 (trechos, `tsvector` e vetores `fixo`), de forma incremental, e os
   diagnósticos aprovados ou ajustados que já existirem (semente 006, quando rodada antes; CA007-08).
2. Grava 3 perguntas de exemplo (origem `semente`), respondidas pelo gerador extrativo via `ServicoIA`:
   - split payment nas compras públicas → `respondida`, citando a Resolução CGIBS nº 41/2026;
   - "quanto vou pagar de CBS sobre R$ 50 mil" → pedido de cálculo: a mensagem vem primeiro e as regras aparecem;
   - "regras do IPVA" → `sem_base_limiar` (nenhuma chamada à IA).
Idempotente: pergunta da semente com o mesmo texto não é gravada de novo. Divergência do esperado desfaz a semente.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from painel.demo import ATOR, ContextoSemente, SementeDemoRecusada, etapa, id_demo


@dataclass(frozen=True)
class PerguntaDemo:
    texto: str
    resultado: str
    pedido_calculo: bool = False
    cita_item: str | None = None  # id do item na semente 004


PERGUNTAS = (
    PerguntaDemo("Como funciona o split payment nas compras públicas?", "respondida",
                 cita_item="07-split-payment-compras-publicas"),
    PerguntaDemo("Quanto vou pagar de CBS sobre R$ 50 mil?", "respondida",
                 pedido_calculo=True),
    PerguntaDemo("Quais são as regras do IPVA?", "sem_base_limiar"),
)  # fmt: skip


@etapa("007", depende=("004",))
def semear_007(ctx: ContextoSemente) -> dict[str, Any]:
    from painel import chatbot
    from painel.chatbot import embeddings, indice, persistencia, privacidade, resposta
    from painel.demo import etapa_004
    from painel.nucleo.ia.configuracao import carregar_tarefas
    from painel.nucleo.tempo import RelogioSistema
    from painel.referencia.fontes import criar_fonte

    con = ctx.con
    cfg = chatbot.carregar()
    embedder = embeddings.carregar(ambiente=ctx.ambiente)
    itens = [str(id_demo("004", y.id)) for y in etapa_004.carregar_dados().itens]
    r = indice.indexar_oficiais(con, ctx.armazenamento, cfg, embedder, itens=itens)
    fonte = criar_fonte(ambiente=ctx.ambiente)
    catalogo = privacidade.catalogo(con, fonte, cfg.privacidade, ambiente=ctx.ambiente)
    rd = indice.indexar_diagnosticos_aprovados(con, cfg, embedder, catalogo=catalogo)

    dep = resposta.Dependencias(
        con=con,
        armazenamento=ctx.armazenamento,
        relogio=RelogioSistema(),
        ambiente=ctx.ambiente,
        cfg=cfg,
        tarefas=carregar_tarefas(),
        embedder=embedder,
    )
    autor = persistencia.Autor(origem="semente", ator_id=ATOR, ator_nome="Semente da demo", perfil="administradora")
    gravadas, erros = 0, []
    for p in PERGUNTAS:
        if con.execute("SELECT 1 FROM chatbot.pergunta WHERE origem = 'semente' AND texto = %s", (p.texto,)).fetchone():
            continue
        rc = resposta.responder(dep, p.texto, autor)
        gravadas += 1
        if rc.resultado != p.resultado or rc.pedido_calculo != p.pedido_calculo:
            erros.append(f"{p.texto!r}: {rc.resultado} (cálculo={rc.pedido_calculo}), esperado {p.resultado}")
        if p.cita_item is not None:
            alvo = str(id_demo("004", p.cita_item))
            citados = {rc.citacoes[n - 1]["item_href"] for f in rc.frases for n in f["citacoes"]}
            if f"/itens/{alvo}" not in citados:
                erros.append(f"{p.texto!r}: não cita o item {p.cita_item}")
    if erros:
        raise SementeDemoRecusada("semente da 007 diverge do esperado; nada foi gravado:\n- " + "\n- ".join(erros))
    return {
        "extracoes": r.extracoes,
        "trechos_novos": r.trechos_novos,
        "vetores_novos": r.vetores_novos,
        "diagnosticos": rd.extracoes,
        "diagnosticos_trechos_novos": rd.trechos_novos,
        "perguntas_gravadas": gravadas,
    }
