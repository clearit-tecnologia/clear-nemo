"""Etapa 003 da semente da demo: garante o Perfil Fiscal v0 e o Mapa v0 (idempotente, pela semente da 003).

Base mínima de que a 004 depende (temas, exclusões e termos da trilha). Depois, para as telas da 003
(`semear_telas_003`), dados **fictícios**:
- um item oficial da Suframa (fonte do catálogo, captura `refiltragem`) com texto extraído sobre a Zona Franca;
- uma sugestão de status pendente (`mapa.registrar_sugestao`) que cita um trecho literal desse texto;
- uma carga aprovada de `clientes_publicos` e uma de `fornecedores` (`dados/003_*.csv`, cópia das fixtures de
  `tests/fixtures/referencia/`; a imagem não leva `tests/`).

As cargas são gravadas direto (sem `cargas.carregar`/`decidir`): esses serviços exigem a conexão parada, e a
semente roda numa transação única. Validação, comparação e linhas usam o mesmo contrato do serviço.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from painel.demo import ContextoSemente, SementeDemoRecusada, etapa, id_demo

DADOS = Path(__file__).resolve().parent / "dados"
FONTE_ITEM = "suframa-resolucoes-cas"
TITULO_ITEM = "Resolução CAS/Suframa nº 905/2026 — IPI na revenda de equipamentos na Amazônia Ocidental (fictícia)"
TEXTO_ITEM = (
    "O Conselho de Administração da Suframa, no uso de suas atribuições, resolve:\n"
    "Art. 1º Fica mantida a isenção do IPI na compra de equipamentos de informática para revenda na Amazônia "
    "Ocidental, nas condições da legislação vigente.\n"
    "Art. 2º As empresas habilitadas na Zona Franca de Manaus devem manter o cadastro atualizado na Suframa.\n"
    "Art. 3º Esta Resolução entra em vigor na data de sua publicação."
)
TRECHO_SUGESTAO = (
    "Fica mantida a isenção do IPI na compra de equipamentos de informática para revenda na Amazônia Ocidental"
)
BENEFICIO_SUGESTAO = "zfm_compra_revenda_ao_ipi"
CARGAS = (("clientes_publicos", "003_clientes_publicos.csv"), ("fornecedores", "003_fornecedores.csv"))


@etapa("003")
def semear_003(ctx: ContextoSemente) -> dict[str, Any]:
    from painel.referencia import semente

    resultado = semente.semear(ctx.con, ator=ctx.ator, producao=False, raiz=Path("config"))
    resultado.update(semear_telas_003(ctx))
    return resultado


def semear_telas_003(ctx: ContextoSemente) -> dict[str, Any]:
    """Item oficial, sugestão pendente e cargas aprovadas (idempotente: o que já existe é mantido)."""
    item_id, item_criado = _item_oficial(ctx)
    return {
        "item_oficial": "criado" if item_criado else "existente",
        "sugestao": _sugestao(ctx, item_id),
        "cargas": {tabela: _carga(ctx, tabela, DADOS / nome) for tabela, nome in CARGAS},
    }


def _item_oficial(ctx: ContextoSemente) -> tuple[str, bool]:
    from painel.nucleo import tempo

    con = ctx.con
    item_id = str(id_demo("003", "item-zfm-ipi"))
    if con.execute("SELECT 1 FROM coleta.item WHERE id = %s", (item_id,)).fetchone():
        return item_id, False
    fonte = con.execute("SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = %s", (FONTE_ITEM,)).fetchone()
    if fonte is None:
        raise SementeDemoRecusada(
            f"fonte ausente no banco: {FONTE_ITEM}. Rode `painel fontes sincronizar` antes da semente."
        )
    if fonte["papel"] != "oficial":
        raise SementeDemoRecusada(f"a fonte {FONTE_ITEM} deveria ser oficial (Princípio 1)")
    agora = tempo.RelogioSistema().agora()
    captura = con.execute(
        """SELECT id FROM coleta.captura WHERE fonte_codigo = %s AND disparo = 'refiltragem'
             AND metadados @> '{"demo": true}' ORDER BY id LIMIT 1""",
        (FONTE_ITEM,),
    ).fetchone()
    if captura:
        captura_id = captura["id"]
    else:
        captura_id = con.execute(
            """INSERT INTO coleta.captura (fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em,
                 resultado, duracao_ms, hash_normalizado, metadados)
               VALUES (%s, %s, %s, 'refiltragem', %s, %s, 'sucesso', 0, %s, %s) RETURNING id""",
            (fonte["id"], FONTE_ITEM, fonte["url"], agora, agora, "0" * 64, Jsonb({"demo": True})),
        ).fetchone()["id"]
    con.execute(
        """INSERT INTO coleta.item (id, papel, natureza, trilha, titulo, publicado_em, linha_de_base, captura_id)
           VALUES (%s, 'oficial', 'documento', %s, %s, %s, false, %s)""",
        (item_id, fonte["trilha"], TITULO_ITEM, agora, captura_id),
    )
    con.execute(
        """INSERT INTO coleta.ocorrencia (item_id, fonte_versao_id, fonte_codigo, captura_id, url, titulo_na_fonte,
             publicado_em, capturado_em, metadados) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (item_id, fonte["id"], FONTE_ITEM, captura_id, "https://demo.invalid/003/item-zfm-ipi", TITULO_ITEM, agora,
         agora, Jsonb({"demo": True})),
    )  # fmt: skip
    corpo = {"paginas": [{"n": 1, "texto": TEXTO_ITEM, "tabelas": []}]}
    sha = ctx.armazenamento.salvar(con, json.dumps(corpo, ensure_ascii=False).encode(), tipo_mime="application/json")
    con.execute(
        """INSERT INTO classificacao.extracao (item_id, origem_texto, metodo, extrator_versao, resultado,
             texto_sha256, paginas, caracteres)
           VALUES (%s, 'metadados_item', 'texto', 'semente-demo-1', 'sucesso', %s, 1, %s)""",
        (item_id, sha, len(TEXTO_ITEM)),
    )
    return item_id, True


def _sugestao(ctx: ContextoSemente, item_id: str) -> str:
    from painel.nucleo.texto import contem_trecho
    from painel.referencia import mapa

    con = ctx.con
    if con.execute("SELECT 1 FROM referencia.sugestao_beneficio WHERE item_id = %s", (item_id,)).fetchone():
        return "existente"
    if not contem_trecho(TEXTO_ITEM, TRECHO_SUGESTAO):
        raise SementeDemoRecusada("o trecho da sugestão da 003 não está no texto do item (deveria ser literal)")
    mapa.registrar_sugestao(
        con,
        beneficio_codigo=BENEFICIO_SUGESTAO,
        status_sugerido="mantido",
        trecho=TRECHO_SUGESTAO,
        diagnostico_id=None,
        item_id=item_id,  # type: ignore[arg-type]
    )
    return "criada"


def _carga(ctx: ContextoSemente, tabela: str, caminho: Path) -> str:
    """Carga aprovada a partir do CSV fictício. Tabela que já tem carga (de qualquer origem) não é tocada."""
    from painel.nucleo import auditoria, tempo
    from painel.nucleo.arquivos import sha256
    from painel.referencia import cargas, csv_contrato, resumo

    con = ctx.con
    con.execute("SELECT pg_advisory_xact_lock(727030, hashtext(%s))", (tabela,))  # a mesma trava de `cargas`
    if con.execute("SELECT 1 FROM referencia.carga WHERE tabela = %s LIMIT 1", (tabela,)).fetchone():
        return "existente"
    conteudo = caminho.read_bytes()
    leitura = csv_contrato.ler(tabela, conteudo)
    if leitura.rejeitada or leitura.erros:
        raise SementeDemoRecusada(f"{caminho.name}: o CSV fictício não passou no contrato da 003")
    agora = tempo.RelogioSistema().agora()
    hash_ = sha256(conteudo)
    arquivo = ctx.armazenamento.salvar(con, conteudo, tipo_mime="text/csv", nome_original=caminho.name)
    comparacao = cargas.comparar(con, tabela, leitura.registros, k_minimo=resumo.k_minimo_configurado())
    pendencias = csv_contrato.pendencias_de(tabela, leitura.registros)
    carga_id = con.execute(
        """INSERT INTO referencia.carga (tabela, numero, origem, arquivo_sha256, conteudo_sha256, conteudo_tamanho,
             nome_arquivo, codificacao, separador, resultado, linhas_lidas, aceitas, rejeitadas, pendencias, avisos,
             comparacao, autor, criado_em)
           VALUES (%s, 1, 'csv', %s, %s, %s, %s, %s, %s, 'aguardando_aprovacao', %s, %s, 0, %s, %s, %s, %s, %s)
           RETURNING id""",
        (tabela, arquivo, hash_, len(conteudo), caminho.name, leitura.codificacao, leitura.separador,
         leitura.linhas_lidas, len(leitura.registros), pendencias, Jsonb(leitura.avisos), Jsonb(comparacao),
         ctx.ator, agora),
    ).fetchone()["id"]  # fmt: skip
    cargas._inserir_linhas(con, tabela, carga_id, leitura.registros)
    justificativa = "Carga fictícia da semente da demonstração (dados de teste, sem cliente real)"
    con.execute(
        """INSERT INTO referencia.carga_aprovacao (carga_id, decisao, remover_ausentes, confirmou_queda, autor,
             justificativa, criado_em) VALUES (%s, 'aprovada', false, false, %s, %s, %s)""",
        (carga_id, ctx.ator, justificativa, agora),
    )
    auditoria.registrar(
        con,
        ator=ctx.ator,
        tipo_ator="sistema",
        entidade="referencia.carga",
        entidade_id=str(carga_id),
        operacao="semente",
        antes=None,
        depois={"tabela": tabela, "numero": 1, "sha256": hash_, "aceitas": len(leitura.registros),
                "pendencias": pendencias, "situacao": "aprovada"},
        justificativa=justificativa,
        origem="semente",
    )  # fmt: skip
    return "criada"
