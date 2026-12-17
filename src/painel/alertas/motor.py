"""Motor dos alertas: consome os eventos (`nucleo.evento`, consumidor `alertas`), aplica as regras, a rajada (C2),
a deduplicação e os episódios, e grava `alertas.alerta` + as entregas agendadas na mesma transação do consumo.

Cada evento é tratado num savepoint próprio: se falhar, fica pendente para a próxima passada e os demais seguem
(Princípio 5: a falha vai ao log com o id do evento, nunca é engolida). O resultado do consumo diz o que foi feito
(`alerta`, `sem_alerta`, `resumo_diario`, `deduplicado`, `agrupado`, `suprimido_episodio`...).

Chamado pela semente da demo e pelo laço do motor do despachante.
"""

from __future__ import annotations

import logging
import os
from collections import Counter
from collections.abc import Iterable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from painel.alertas import corpo as c
from painel.alertas import listas, rajada, regras
from painel.nucleo import eventos, logs, tempo
from painel.nucleo.eventos import esquemas

log = logging.getLogger(__name__)

CONSUMIDOR = "alertas"
CANAIS_PADRAO: tuple[str, ...] = ("arquivo",)  # PRESUMIDO(m365-email), PRESUMIDO(m365-teams): só o canal arquivo
CANAIS = ContextVar("canais_alertas", default=CANAIS_PADRAO)
JANELA_SEGURANCA = timedelta(hours=24)  # mesmo tipo e fonte em 24 h → agrupado no alerta aberto (plano 009 §6.1)

ROTULO_RELEVANCIA = {"alta": "Alta", "media": "Média", "baixa": "Baixa", "nao_se_aplica": "Não se aplica"}
ROTULO_FALHA = {
    "relevancia.pendente": "Avaliação de relevância pendente",
    "diagnostico.falhou": "Pré-diagnóstico não gerado",
    "classificacao.pendente": "Classificação pendente",
    "classificacao.extracao_falhou": "Texto não extraído",
    "classificacao.diff_nt_falhou": "Comparação de NT não gerada",
}


# ---- gravação -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class NovoAlerta:
    tipo_alerta: str
    categoria: str
    lista: str
    chave_dedup: str
    titulo: str
    corpo: c.Corpo
    link: str | None = None
    resumo: str | None = None
    prioridade: str | None = None
    para_ator: str | None = None
    chave_agrupamento: str | None = None
    alerta_pai_id: str | None = None
    item_id: str | None = None
    marcas: tuple[str, ...] = ()
    conteudo: Mapping[str, Any] = field(default_factory=dict)
    janela_inicio: datetime | None = None
    janela_fim: datetime | None = None
    previa: bool = False


def url_painel(caminho: str | None) -> str | None:
    """Link absoluto para o corpo do e-mail (`PAINEL_WEB_URL_PUBLICA`); sem a variável, o caminho do painel."""
    if not caminho:
        return None
    base = os.environ.get("PAINEL_WEB_URL_PUBLICA", "").strip().rstrip("/")
    return base + caminho if base else caminho


def gravar(
    con: psycopg.Connection,
    a: NovoAlerta,
    agora: datetime,
    *,
    evento_ids: Iterable[int] = (),
    canais: Iterable[str] | None = None,
) -> tuple[str, bool]:
    """Grava o alerta (ou acha o existente pela `chave_dedup`) e liga os eventos. Devolve (id, criado).
    Alerta novo que não é prévia ganha uma entrega `agendada` por canal (C4 no horário da equipe ClearAI)."""
    regras.conferir_trava(a.categoria, a.lista)
    if logs.higienizar(str(a)) != str(a):
        raise c.AlertaBloqueado("Credencial no alerta; conteúdo bloqueado")
    linha = con.execute(
        """INSERT INTO alertas.alerta (tipo_alerta, categoria, lista, para_ator, prioridade, chave_dedup,
               chave_agrupamento, alerta_pai_id, item_id, link, titulo, resumo, marcas, conteudo, corpo_texto,
               corpo_html, modelo_versao, janela_inicio, janela_fim, previa, criado_em)
           VALUES (%(tipo)s, %(cat)s, %(lista)s, %(para)s, %(prio)s, %(dedup)s, %(agrup)s, %(pai)s, %(item)s, %(link)s,
                   %(titulo)s, %(resumo)s, %(marcas)s, %(conteudo)s, %(texto)s, %(html)s, %(modelo)s, %(ji)s, %(jf)s,
                   %(previa)s, %(agora)s)
           ON CONFLICT (chave_dedup) DO NOTHING
           RETURNING id""",
        {
            "tipo": a.tipo_alerta,
            "cat": a.categoria,
            "lista": a.lista,
            "para": a.para_ator,
            "prio": a.prioridade,
            "dedup": a.chave_dedup,
            "agrup": a.chave_agrupamento,
            "pai": a.alerta_pai_id,
            "item": a.item_id,
            "link": a.link,
            "titulo": a.titulo[:300],
            "resumo": a.resumo,
            "marcas": list(a.marcas),
            "conteudo": Jsonb(dict(a.conteudo)),
            "texto": a.corpo.texto,
            "html": a.corpo.html,
            "modelo": f"{c.MODELO_VERSAO}:{a.tipo_alerta}",
            "ji": a.janela_inicio,
            "jf": a.janela_fim,
            "previa": a.previa,
            "agora": agora,
        },
    ).fetchone()
    criado = linha is not None
    if criado:
        alerta_id = str(linha["id"])
    else:
        alerta_id = str(
            con.execute("SELECT id FROM alertas.alerta WHERE chave_dedup = %s", (a.chave_dedup,)).fetchone()["id"]
        )
    ligar_eventos(con, alerta_id, evento_ids)
    if criado and not a.previa:
        quando = agora if a.tipo_alerta == "despachante_parado" else regras.momento_entrega(a.lista, a.categoria, agora)
        assinatura = listas.assinatura(con, a.lista)
        for canal in CANAIS.get() if canais is None else canais:
            con.execute(
                """INSERT INTO alertas.entrega (alerta_id, canal, destino, tentativa, agendada_para, resultado)
                   VALUES (%s, %s, %s, 0, %s, 'agendada')""",
                (alerta_id, canal, assinatura or a.lista, quando),
            )
    if criado:
        log.info(
            "alerta gravado",
            extra={"alerta": alerta_id, "tipo_alerta": a.tipo_alerta, "lista": a.lista, "previa": a.previa},
        )
    return alerta_id, criado


def ligar_eventos(con: psycopg.Connection, alerta_id: str, evento_ids: Iterable[int]) -> None:
    for evento_id in evento_ids:
        con.execute(
            "INSERT INTO alertas.alerta_evento (alerta_id, evento_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (alerta_id, evento_id),
        )


# ---- leitura de apoio ---------------------------------------------------------------------------------------------


def _item(con: psycopg.Connection, item_id: str) -> dict[str, Any] | None:
    return con.execute(
        """SELECT i.id, i.titulo, i.trilha, i.papel, i.natureza, fv.nome AS fonte_nome
             FROM coleta.item i
             LEFT JOIN LATERAL (SELECT fonte_codigo FROM coleta.ocorrencia WHERE item_id = i.id ORDER BY id LIMIT 1) o
                    ON true
             LEFT JOIN coleta.fonte_vigente fv ON fv.fonte_codigo = o.fonte_codigo
            WHERE i.id = %s""",
        (item_id,),
    ).fetchone()


def alerta_alta_do_item(con: psycopg.Connection, item_id: str, lista: str = "fiscal") -> str | None:
    """Alerta `alta` que já cobre o item: o individual (`alta:<item>:<lista>`) ou um agrupado com o evento do item."""
    linha = (
        con.execute("SELECT id FROM alertas.alerta WHERE chave_dedup = %s", (f"alta:{item_id}:{lista}",)).fetchone()
        or con.execute(
            """SELECT a.id FROM alertas.alerta a
             JOIN alertas.alerta_evento ae ON ae.alerta_id = a.id
             JOIN nucleo.evento e ON e.id = ae.evento_id
            WHERE a.tipo_alerta = 'relevancia_alta' AND a.lista = %s AND e.tipo = 'relevancia.avaliada'
              AND e.payload->>'item_id' = %s AND e.payload->>'relevancia_final' = 'alta'
            ORDER BY a.criado_em LIMIT 1""",
            (lista, item_id),
        ).fetchone()
    )
    return str(linha["id"]) if linha else None


def _individuais_na_janela(con: psycopg.Connection, lista: str, inicio: datetime) -> int:
    return con.execute(
        """SELECT count(*) AS n FROM alertas.alerta
            WHERE lista = %s AND tipo_alerta = 'relevancia_alta' AND janela_inicio = %s
              AND chave_dedup LIKE 'alta:%%'""",
        (lista, inicio),
    ).fetchone()["n"]


def _texto_motivo(codigo: str) -> str:
    from painel.relevancia.consultas import _TEXTO_MOTIVO

    return _TEXTO_MOTIVO.get(codigo, codigo.replace("_", " ").capitalize())


def _marcas_item(item: Mapping[str, Any] | None, payload: Mapping[str, Any]) -> list[str]:
    marcas = []
    natureza = (item or {}).get("natureza") or payload.get("natureza")
    papel = (item or {}).get("papel") or payload.get("papel")
    if natureza == "proposicao":
        marcas.append("proposicao_legislativa")
    elif papel == "complementar":
        marcas.append("sinal_mercado")
    if (item or {}).get("trilha") == "zona_franca":
        marcas.append("trilha_zona_franca")
    if payload.get("gatilho") == "reavaliacao_diaria":
        marcas.append("reavaliacao_diaria")
    return marcas


def _data(valor: Any) -> date | None:
    if valor is None or isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor))


# ---- relevância alta ------------------------------------------------------------------------------------------


def _alerta_alta(item: Mapping[str, Any] | None, p: Mapping[str, Any], janela: rajada.Classificacao) -> NovoAlerta:
    item_id = p["item_id"]
    titulo = (item or {}).get("titulo") or p.get("titulo") or "Item sem título"
    ref = _data(p.get("data_referencia"))
    link = f"/itens/{item_id}"
    motivo = _texto_motivo(p.get("motivo_principal", ""))
    marcas = _marcas_item(item, p)
    campos = [
        ("Fonte", (item or {}).get("fonte_nome") or "—"),
        ("Relevância", "Alta"),
        ("Motivo", motivo),
        ("Vigência", tempo.formatar_data(ref) if ref else "não identificada"),
    ]
    if "sinal_mercado" in marcas:
        campos.append(("Atenção", "Sinal de mercado: ato oficial ainda não localizado"))
    if "proposicao_legislativa" in marcas:
        campos.append(("Atenção", "Proposição legislativa: ainda não é norma"))
    corpo = c.renderizar(
        c.Dados(
            titulo=f"Relevância alta: {titulo}",
            campos=tuple(campos),
            link=url_painel(link),
            link_rotulo="Abrir o item no painel",
        )
    )
    return NovoAlerta(
        tipo_alerta="relevancia_alta",
        categoria="conteudo",
        lista="fiscal",
        chave_dedup=f"alta:{item_id}:fiscal",
        titulo=titulo,
        corpo=corpo,
        link=link,
        resumo=f"{motivo}. Vigência: {tempo.formatar_data(ref) if ref else 'não identificada'}.",
        prioridade="alta",
        item_id=item_id,
        marcas=tuple(marcas),
        conteudo={
            "motivo_principal": p.get("motivo_principal"),
            "data_referencia": ref.isoformat() if ref else None,
            "itens": [item_id],
        },
        janela_inicio=janela.janela_inicio,
        janela_fim=janela.janela_fim,
    )


def _alerta_agrupado(con: psycopg.Connection, chave: str, evs: list[Mapping[str, Any]], modo: str) -> NovoAlerta:
    itens: list[c.ItemCorpo] = []
    ids: list[str] = []
    datas: set[str] = set()
    for ev in evs:
        p = ev["payload"]
        if p["item_id"] in ids:
            continue
        ids.append(p["item_id"])
        item = _item(con, p["item_id"])
        ref = _data(p.get("data_referencia"))
        if ref:
            datas.add(tempo.formatar_data(ref))
        itens.append(
            c.ItemCorpo(
                (item or {}).get("titulo") or p.get("titulo") or "Item sem título",
                url_painel(f"/itens/{p['item_id']}"),
                f"vigência {tempo.formatar_data(ref)}" if ref else "vigência não identificada",
            )
        )
    n = len(ids)
    if modo == "reavaliacao":
        titulo = f"{n} {'item elevado' if n == 1 else 'itens elevados'} para relevância alta na reavaliação diária"
        intro = (
            f"Itens que passaram a ter vigência próxima (data de referência {', '.join(sorted(datas))})."
            if datas
            else "Itens elevados na reavaliação diária."
        )
        marcas: tuple[str, ...] = ("reavaliacao_diaria", "agrupado")
    else:
        titulo = f"{n} itens de relevância alta agrupados (mais de {rajada.LIMITE_INDIVIDUAIS} em 15 minutos)"
        intro = "Muitos itens de relevância alta chegaram juntos; os demais estão neste aviso agrupado."
        marcas = ("agrupado",)
    corpo = c.renderizar(
        c.Dados(
            titulo=titulo,
            introducao=intro,
            secoes=(c.Secao("Itens", itens=tuple(itens)),),
            link=url_painel("/feed"),
            link_rotulo="Abrir o feed",
        )
    )
    primeiro = evs[0]["ocorrido_em"]
    inicio = rajada.inicio_janela(primeiro) if modo == "rajada" else None
    return NovoAlerta(
        tipo_alerta="relevancia_alta",
        categoria="conteudo",
        lista="fiscal",
        chave_dedup=f"{chave}:fiscal",
        titulo=titulo,
        corpo=corpo,
        link="/feed",
        resumo=intro,
        prioridade="alta",
        chave_agrupamento=chave,
        marcas=marcas,
        conteudo={"itens": ids},
        janela_inicio=inicio,
        janela_fim=inicio + rajada.JANELA if inicio else None,
    )


# ---- demais tipos --------------------------------------------------------------------------------------------


def _continuacao(con: psycopg.Connection, ev: Mapping[str, Any], agora: datetime) -> str:
    p = ev["payload"]
    if (
        p.get("substitui_diagnostico_id")
        and con.execute(
            """SELECT 1 FROM revisao.decisao WHERE diagnostico_id=%s AND item_id=%s
            AND decisao IN ('aprovado','ajustado')""",
            (p["substitui_diagnostico_id"], p["item_id"]),
        ).fetchone()
    ):
        return "substituicao_diario"
    pai = alerta_alta_do_item(con, p["item_id"])
    if pai is None:
        return "resumo_diario"  # sem alerta `alta` do item: o diagnóstico entra no resumo diário
    diag = con.execute(
        "SELECT conteudo FROM diagnostico.vigente WHERE diagnostico_id=%s AND item_id=%s",
        (p["diagnostico_id"], p["item_id"]),
    ).fetchone()
    if not diag:
        return "diagnostico_nao_vigente"
    link = f"/revisao/{p['diagnostico_id']}"
    titulo = c.CABECALHO
    corpo = c.complemento(p["titulo"], diag["conteudo"], url_painel(link))
    _, criado = gravar(
        con,
        NovoAlerta(
            tipo_alerta="continuacao_diagnostico",
            categoria="conteudo",
            lista="fiscal",
            chave_dedup=f"complemento:{p['diagnostico_id']}",
            titulo=titulo,
            corpo=corpo,
            link=link,
            alerta_pai_id=pai,
            item_id=p["item_id"],
            prioridade="alta",
            conteudo={"diagnostico_id": p["diagnostico_id"]},
        ),
        agora,
        evento_ids=[ev["id"]],
    )
    return "alerta" if criado else "deduplicado"


def _falha_processamento(con: psycopg.Connection, ev: Mapping[str, Any], agora: datetime) -> str:
    p, tipo = ev["payload"], ev["tipo"]
    rotulo = ROTULO_FALHA.get(tipo, "Falha de processamento")
    item = _item(con, p["item_id"]) if p.get("item_id") else None
    titulo_item = (item or {}).get("titulo") or p.get("titulo") or "Item sem título"
    link = f"/itens/{p['item_id']}" if p.get("item_id") else None
    campos = [("Item", titulo_item), ("Situação", rotulo)]
    motivo = p.get("motivo") or p.get("tipo_falha")
    if motivo:
        campos.append(("Motivo", str(motivo)))
    if p.get("tentativas"):
        campos.append(("Tentativas", str(p["tentativas"])))
    corpo = c.renderizar(
        c.Dados(
            titulo=f"{rotulo}: {titulo_item}",
            introducao="O item continua no painel e precisa de atenção.",
            campos=tuple(campos),
            link=url_painel(link),
        )
    )
    sufixo = p.get("pedido_id") or p.get("documento_versao_id") or ""
    _, criado = gravar(
        con,
        NovoAlerta(
            tipo_alerta="falha_processamento",
            categoria="conteudo",
            lista="fiscal",
            chave_dedup=f"{tipo}:{p.get('item_id')}:{sufixo}".rstrip(":"),
            titulo=f"{rotulo}: {titulo_item}",
            corpo=corpo,
            link=link,
            resumo=str(motivo) if motivo else None,
            prioridade="media",
            item_id=p.get("item_id"),
            conteudo={"tipo_evento": tipo},
        ),
        agora,
        evento_ids=[ev["id"]],
    )
    return "alerta" if criado else "deduplicado"


TITULO_SEGURANCA = {
    "seguranca.acesso_bloqueado": "Segurança: acesso bloqueado pela fonte {fonte}",
    "seguranca.credencial_ausente": "Segurança: credencial ausente para a fonte {fonte}",
    "seguranca.credencial_recusada": "Segurança: credencial recusada pela fonte {fonte}",
}


def _hora(valor: Any) -> str:
    return tempo.formatar(datetime.fromisoformat(valor)) if valor else "—"


def _imediato_agrupado(
    con: psycopg.Connection,
    ev: Mapping[str, Any],
    destino: regras.Destino,
    agora: datetime,
    *,
    chave: str,
    titulo: str,
    campos: list[tuple[str, str]],
    conteudo: dict[str, Any],
) -> str:
    """Um alerta por chave a cada 24 h; repetições dentro da janela só se ligam ao alerta aberto (plano §6.1)."""
    aberto = con.execute(
        """SELECT id FROM alertas.alerta WHERE chave_agrupamento = %s AND lista = %s AND criado_em > %s
            ORDER BY criado_em DESC LIMIT 1""",
        (chave, destino.lista, agora - JANELA_SEGURANCA),
    ).fetchone()
    if aberto:
        ligar_eventos(con, str(aberto["id"]), [ev["id"]])
        return "agrupado"
    corpo = c.renderizar(c.Dados(titulo=titulo, campos=tuple(campos)))
    _, criado = gravar(
        con,
        NovoAlerta(
            tipo_alerta=destino.tipo_alerta or "infraestrutura",
            categoria=destino.categoria,
            lista=destino.lista,
            chave_dedup=f"{chave}:{ev['id']}",
            chave_agrupamento=chave,
            titulo=titulo,
            corpo=corpo,
            prioridade="imediato",
            conteudo=conteudo,
        ),
        agora,
        evento_ids=[ev["id"]],
    )
    return "alerta" if criado else "deduplicado"


def _seguranca(con: psycopg.Connection, ev: Mapping[str, Any], destino: regras.Destino, agora: datetime) -> str:
    p, tipo = ev["payload"], ev["tipo"]
    # Equipe ClearAI: tudo o que é preciso para agir, sem link para o painel e sem texto de norma (spec 009 §5.2).
    campos = [
        ("Tipo", tipo),
        ("Data e hora", _hora(p.get("ocorrido_em"))),
        ("Fonte", str(p.get("fonte_codigo"))),
        ("Domínio", str(p.get("dominio"))),
        ("Motivo", str(p.get("motivo"))),
    ]
    if p.get("status"):
        campos.append(("Status HTTP", str(p["status"])))
    if p.get("tipo_falha"):
        campos.append(("Tipo de falha", str(p["tipo_falha"])))
    if tipo == "seguranca.acesso_bloqueado":
        campos.append(("Fonte suspensa", "sim" if p.get("fonte_suspensa") else "não"))
    return _imediato_agrupado(
        con,
        ev,
        destino,
        agora,
        chave=f"{tipo}:{p.get('fonte_codigo')}",
        titulo=TITULO_SEGURANCA.get(tipo, "Segurança: {fonte}").format(fonte=p.get("fonte_codigo")),
        campos=campos,
        conteudo={"tipo_evento": tipo, "fonte_codigo": p.get("fonte_codigo")},
    )


def _falha_do_alerta(con: psycopg.Connection, ev: Mapping[str, Any], destino: regras.Destino, agora: datetime) -> str:
    """`alertas.bloqueado_privacidade` e `alertas.sem_rota`: só o tipo de origem, nunca o texto barrado."""
    p, tipo = ev["payload"], ev["tipo"]
    origem = str(p.get("tipo_origem"))
    if tipo == "alertas.sem_rota":
        titulo = f"Evento sem regra de alerta: {origem}"
        campos = [("Tipo do evento", origem), ("Evento", str(p.get("evento_id"))), ("Em", _hora(p.get("ocorrido_em")))]
    else:
        titulo = f"Alerta barrado pela guarda de privacidade: {origem}"
        campos = [
            ("Evento de origem", origem),
            ("Tipo de alerta", str(p.get("tipo_alerta"))),
            ("Em", _hora(p.get("bloqueado_em"))),
        ]
    return _imediato_agrupado(
        con,
        ev,
        destino,
        agora,
        chave=f"{tipo}:{origem}",
        titulo=titulo,
        campos=campos,
        conteudo={"tipo_evento": tipo, "tipo_origem": origem},
    )


def _campos_coleta(p: Mapping[str, Any]) -> list[tuple[str, str]]:
    ultimo = p.get("ultimo_sucesso_em")
    return [
        ("Fonte", f"{p.get('fonte_nome')} ({p.get('fonte_codigo')})"),
        ("Último sucesso", tempo.formatar(datetime.fromisoformat(ultimo)) if ultimo else "nunca"),
        ("Limite", f"{p.get('limiar_horas', 24):g} horas sem coleta bem-sucedida"),
    ]


def _campos_falha_equipe(con: psycopg.Connection, fonte: str) -> list[tuple[str, str]]:
    """CA009-10: para a equipe ClearAI agir, a URL, o tipo de falha, as tentativas e a hora da última falha."""
    u = con.execute(
        """SELECT url, tipo_falha, capturada_em FROM coleta.captura
            WHERE fonte_codigo = %s AND resultado = 'falha' ORDER BY id DESC LIMIT 1""",
        (fonte,),
    ).fetchone()
    s = con.execute("SELECT falhas_consecutivas FROM coleta.fonte_saude WHERE codigo = %s", (fonte,)).fetchone()
    if not u:
        return [("Tentativas", str(s["falhas_consecutivas"] if s else 0))]
    return [
        ("URL", u["url"]),
        ("Tipo de falha", ROTULO_FALHA.get(u["tipo_falha"], u["tipo_falha"])),
        ("Tentativas", str(s["falhas_consecutivas"] if s else 0)),
        ("Última falha", tempo.formatar(u["capturada_em"])),
    ]


@dataclass(frozen=True)
class _Episodio:
    chave: str
    titulo: str
    titulo_normalizacao: str
    campos: tuple[tuple[str, str], ...]
    campos_equipe: tuple[tuple[str, str], ...] = ()
    intro_fiscal: str | None = None


_PROCESSO = {
    "coletor": "coletor",
    "vigia": "vigia",
    "trabalhador:consumidor": "trabalhador (consumidor de eventos)",
    "trabalhador:geral": "trabalhador (fila geral)",
    "trabalhador:ia": "trabalhador (fila de IA)",
    "despachante": "despachante de alertas",
}


def _episodio(con: psycopg.Connection, ev: Mapping[str, Any]) -> _Episodio:
    p, tipo = ev["payload"], ev["tipo"]
    if tipo in ("coleta.sem_sucesso_24h", "coleta.fonte_normalizada"):
        fonte = p["fonte_codigo"]
        return _Episodio(
            chave=f"falha:{fonte}",
            titulo=f"Falha de coleta: {p.get('fonte_nome')} sem coleta bem-sucedida há mais de 24 horas",
            titulo_normalizacao=f"Fonte normalizada: {p.get('fonte_nome')}",
            campos=tuple(_campos_coleta(p)),
            campos_equipe=tuple(_campos_falha_equipe(con, fonte)) if tipo == "coleta.sem_sucesso_24h" else (),
            intro_fiscal="A fonte aparece com falha no painel até voltar a funcionar; você recebe um aviso quando "
            "normalizar.",
        )
    if tipo == "coleta.fonte_em_silencio":
        return _Episodio(
            chave=f"silencio:{p['fonte_codigo']}",
            titulo=f"Fonte em silêncio: {p.get('fonte_nome')} sem item novo além do esperado",
            titulo_normalizacao=f"Fonte voltou a publicar: {p.get('fonte_nome')}",
            campos=(
                ("Fonte", f"{p.get('fonte_nome')} ({p.get('fonte_codigo')})"),
                ("Último item novo", _hora(p.get("ultimo_item_novo_em")) if p.get("ultimo_item_novo_em") else "nunca"),
                ("Publicação esperada", str(p.get("publicacao_esperada"))),
                ("Limite", f"{p.get('limite_horas', 0):g} horas ({p.get('decorrido_horas', 0):g} decorridas)"),
            ),
        )
    if tipo in ("coleta.processo_parado", "coleta.processo_retomado"):
        nome = _PROCESSO.get(p["processo"], p["processo"])
        campos = [("Processo", nome)]
        if tipo == "coleta.processo_parado":
            campos.append(("Último batimento", _hora(p.get("ultimo_batimento_em"))))
        else:
            campos += [("Parado desde", _hora(p.get("parado_desde"))), ("Voltou em", _hora(p.get("voltou_em")))]
        return _Episodio(
            chave=f"processo:{p['processo']}",
            titulo=f"Processo parado: {nome}",
            titulo_normalizacao=f"Processo retomado: {nome}",
            campos=tuple(campos),
            intro_fiscal="Enquanto o processo estiver parado, o painel pode ficar desatualizado.",
        )
    if tipo in ("ia.indisponivel", "ia.normalizada"):
        campos = [("Serviço de IA", p["adaptador"])]
        if tipo == "ia.indisponivel":
            campos += [("Desde", _hora(p.get("desde"))), ("Tentativas", str(p.get("tentativas")))]
        else:
            campos.append(("Indisponível desde", _hora(p.get("indisponivel_desde"))))
            campos.append(("Voltou em", _hora(p.get("voltou_em"))))
        return _Episodio(
            chave=f"ia:{p['adaptador']}",
            titulo="Serviço de IA indisponível: classificação e pré-diagnósticos atrasam",
            titulo_normalizacao="Serviço de IA normalizado",
            campos=tuple(campos),
        )
    if tipo in ("fila.atrasada", "fila.normalizada"):
        campos = [("Fila", p["fila"]), ("Pendentes", str(p.get("pendentes")))]
        if tipo == "fila.atrasada":
            campos += [
                ("Mais antigo", f"{p.get('idade_mais_antigo_min', 0):.0f} min"),
                ("Limite", f"{p.get('limiar_min', 0):.0f} min"),
            ]
        else:
            campos += [("Atrasada desde", _hora(p.get("atrasada_desde"))), ("Voltou em", _hora(p.get("voltou_em")))]
        return _Episodio(
            chave=f"fila:{p['fila']}",
            titulo=f"Fila {p['fila']} atrasada: o processamento está demorando",
            titulo_normalizacao=f"Fila {p['fila']} normalizada",
            campos=tuple(campos),
        )
    if tipo in ("alertas.canal_falhou", "alertas.canal_normalizado"):
        campos = [("Canal", p["canal"]), ("Lista", p["lista"])]
        if tipo == "alertas.canal_falhou":
            campos += [("Código", str(p.get("codigo") or "—")), ("Tentativas", str(p.get("tentativas")))]
            campos.append(("Falhou em", _hora(p.get("falhou_em"))))
        else:
            campos += [("Falhou desde", _hora(p.get("falhou_desde"))), ("Voltou em", _hora(p.get("voltou_em")))]
        return _Episodio(
            chave=f"canal:{p['canal']}:{p['lista']}",
            titulo=f"Falha no envio pelo canal {p['canal']} (lista {p['lista']})",
            titulo_normalizacao=f"Canal {p['canal']} normalizado (lista {p['lista']})",
            campos=tuple(campos),
        )
    raise regras.SemRegra(f"episódio sem chave: {tipo}")


_RECUPERACAO = {
    "coleta.sem_sucesso_24h": ("coleta.fonte_normalizada", ("fonte_codigo",)),
    "coleta.fonte_em_silencio": ("coleta.item_criado", ("fonte_codigo",)),
    "coleta.processo_parado": ("coleta.processo_retomado", ("processo",)),
    "ia.indisponivel": ("ia.normalizada", ("adaptador",)),
    "fila.atrasada": ("fila.normalizada", ("fila",)),
    "alertas.canal_falhou": ("alertas.canal_normalizado", ("canal", "lista")),
}


def _ja_normalizado(con: psycopg.Connection, ev: Mapping[str, Any]) -> bool:
    # Transações podem confirmar fora de ordem, inclusive quando a recuperação não encontrou episódio.
    tipo, campos = _RECUPERACAO[ev["tipo"]]
    chave = {campo: ev["payload"][campo] for campo in campos}
    return (
        con.execute(
            """SELECT 1 FROM nucleo.evento e JOIN nucleo.evento_consumo c ON c.evento_id=e.id
           WHERE c.consumidor=%s AND e.tipo=%s AND (e.ocorrido_em,e.id)>(%s,%s)
             AND e.payload @> %s LIMIT 1""",
            (CONSUMIDOR, tipo, ev["ocorrido_em"], ev["id"], Jsonb(chave)),
        ).fetchone()
        is not None
    )


def _canais_episodio(ev):
    if ev["tipo"].startswith("alertas.canal_"):
        return ("email_graph",) if ev["payload"]["canal"] == "teams_workflows" else ("arquivo",)
    return None


def _episodio_abertura(
    con: psycopg.Connection, ev: Mapping[str, Any], destinos: list[regras.Destino], agora: datetime
) -> str:
    info = _episodio(con, ev)
    chave = info.chave
    con.execute("SELECT pg_advisory_xact_lock(727009, hashtext(%s))", (chave,))
    if _ja_normalizado(con, ev):
        return "suprimido_normalizado"
    aberto = con.execute(
        "SELECT id FROM alertas.episodio_aberto WHERE chave = %s ORDER BY id DESC LIMIT 1", (chave,)
    ).fetchone()
    if aberto:
        for a in con.execute(
            "SELECT id FROM alertas.alerta WHERE chave_dedup LIKE %s", (f"ep:{aberto['id']}:abertura:%",)
        ).fetchall():
            ligar_eventos(con, str(a["id"]), [ev["id"]])
        return "suprimido_episodio"
    ep = con.execute(
        "INSERT INTO alertas.episodio (chave, tipo_abertura, evento_abertura_id, aberto_em) VALUES (%s, %s, %s, %s) "
        "RETURNING id",
        (chave, ev["tipo"], ev["id"], agora),
    ).fetchone()["id"]
    for d in destinos:
        fiscal = d.lista == "fiscal"
        intro = (
            info.intro_fiscal
            if fiscal
            else "Um único alerta por episódio, até normalizar (você recebe o aviso de normalização)."
        )
        corpo = c.renderizar(
            c.Dados(
                titulo=info.titulo,
                introducao=intro,
                campos=info.campos + (() if fiscal else info.campos_equipe),
                link=url_painel("/") if fiscal else None,  # equipe ClearAI: sem link (spec 009 §5.2)
            )
        )
        gravar(
            con,
            NovoAlerta(
                tipo_alerta=d.tipo_alerta or "infraestrutura",
                categoria="operacional",
                lista=d.lista,
                chave_dedup=f"ep:{ep}:abertura:{d.lista}",
                chave_agrupamento=chave,
                titulo=info.titulo,
                corpo=corpo,
                link="/" if fiscal else None,
                prioridade="urgente",
                conteudo={"episodio_id": ep, "chave": chave, "fonte_codigo": ev["payload"].get("fonte_codigo")},
            ),
            agora,
            evento_ids=[ev["id"]],
            canais=_canais_episodio(ev),
        )
    return "alerta"


def _encerrar(con: psycopg.Connection, chave: str, evento_id: int, agora: datetime) -> int | None:
    con.execute("SELECT pg_advisory_xact_lock(727009, hashtext(%s))", (chave,))
    aberto = con.execute(
        "SELECT id, aberto_em FROM alertas.episodio_aberto WHERE chave = %s ORDER BY id DESC LIMIT 1", (chave,)
    ).fetchone()
    if not aberto:
        return None
    con.execute(
        "INSERT INTO alertas.episodio_encerramento (episodio_id, motivo, evento_id, encerrado_em) "
        "VALUES (%s, 'normalizado', %s, %s)",
        (aberto["id"], evento_id, agora),
    )
    return aberto["id"]


def _episodio_encerramento(
    con: psycopg.Connection, ev: Mapping[str, Any], destinos: list[regras.Destino], agora: datetime
) -> str:
    info = _episodio(con, ev)
    ep = _encerrar(con, info.chave, ev["id"], agora)
    if ep is None:
        return "sem_alerta"
    for d in destinos:
        pai = con.execute(
            "SELECT id FROM alertas.alerta WHERE chave_dedup = %s", (f"ep:{ep}:abertura:{d.lista}",)
        ).fetchone()
        if pai is None and d.lista == "fiscal" and not info.chave.startswith("falha:"):
            continue  # o fiscal não recebeu a abertura (ex.: episódio aberto antes): sem normalização solta
        campos = info.campos
        if info.chave.startswith("falha:"):
            p = ev["payload"]
            campos = (
                ("Fonte", f"{p.get('fonte_nome')} ({p.get('fonte_codigo')})"),
                ("Voltou em", _hora(p.get("voltou_em"))),
            )
        corpo = c.renderizar(c.Dados(titulo=info.titulo_normalizacao, campos=campos))
        gravar(
            con,
            NovoAlerta(
                tipo_alerta="normalizacao",
                categoria="operacional",
                lista=d.lista,
                chave_dedup=f"ep:{ep}:normalizacao:{d.lista}",
                chave_agrupamento=info.chave,
                titulo=info.titulo_normalizacao,
                corpo=corpo,
                alerta_pai_id=str(pai["id"]) if pai else None,
                conteudo={"episodio_id": ep, "chave": info.chave, "fonte_codigo": ev["payload"].get("fonte_codigo")},
            ),
            agora,
            evento_ids=[ev["id"]],
            canais=_canais_episodio(ev),
        )
    return "alerta"


# ---- passada --------------------------------------------------------------------------------------------------


@dataclass
class ResultadoPassada:
    eventos: int = 0
    resultados: Counter = field(default_factory=Counter)
    retidos: int = 0
    falhas: int = 0
    falhas_ids: list[int] = field(default_factory=list)


@dataclass
class _Grupo:
    modo: str
    eventos: list[Mapping[str, Any]] = field(default_factory=list)


def _relevancia_alta(
    con: psycopg.Connection, ev: Mapping[str, Any], agora: datetime, grupos: dict[str, _Grupo], fechar_janelas: bool
) -> str | None:
    p = ev["payload"]
    if alerta_alta_do_item(con, p["item_id"]):
        return "deduplicado"  # CA009-08: o item já foi alertado (individual ou agrupado)
    if any(g for g in grupos.values() if any(e["payload"]["item_id"] == p["item_id"] for e in g.eventos)):
        return "deduplicado"
    item = _item(con, p["item_id"])
    inicio = rajada.inicio_janela(ev["ocorrido_em"])
    cl = rajada.classificar(
        linha_de_base=bool(p.get("linha_de_base")),
        trilha=(item or {}).get("trilha"),
        gatilho=p.get("gatilho"),
        data_referencia=_data(p.get("data_referencia")),
        ocorrido_em=ev["ocorrido_em"],
        individuais_na_janela=_individuais_na_janela(con, "fiscal", inicio),
    )
    if cl.modo == "sem_alerta":
        return "sem_alerta"
    if cl.modo == "individual":
        gravar(con, _alerta_alta(item, p, cl), agora, evento_ids=[ev["id"]])
        return "alerta"
    if not (fechar_janelas or rajada.janela_fechada(cl, agora)):
        return None  # janela da rajada ainda aberta: o evento fica pendente até ela fechar
    assert cl.chave_grupo is not None
    grupos.setdefault(cl.chave_grupo, _Grupo(cl.modo)).eventos.append(ev)
    return "agrupado"


def _tratar(
    con: psycopg.Connection, ev: Mapping[str, Any], agora: datetime, grupos: dict[str, _Grupo], fechar_janelas: bool
) -> str | None:
    if ev["tipo"] == "coleta.processo_parado" and ev["payload"]["processo"] == "despachante":
        if con.execute(
            """SELECT 1 FROM alertas.alerta_evento x JOIN alertas.alerta a ON a.id=x.alerta_id
                      WHERE x.evento_id=%s AND a.tipo_alerta='despachante_parado'""",
            (ev["id"],),
        ).fetchone():
            return "deduplicado"
    if ev["tipo"] == "coleta.item_criado" and ev["payload"].get("fonte_codigo"):
        # Item novo encerra o episódio de silêncio da fonte, sem aviso (plano §6.1).
        if _encerrar(con, f"silencio:{ev['payload']['fonte_codigo']}", ev["id"], agora) is not None:
            return "encerra_silencio"
    destinos = list(regras.rotear(ev["tipo"], ev["categoria"], ev["payload"]))
    if not destinos:
        return "sem_alerta"
    resultados: list[str] = []
    for modo in dict.fromkeys(d.modo for d in destinos):
        do_modo = [d for d in destinos if d.modo == modo]
        if modo in ("resumo_diario", "resumo_semanal"):
            resultados.append(modo)
        elif modo == "continuacao":
            resultados.append(_continuacao(con, ev, agora))
        elif modo == "episodio_abertura":
            resultados.append(_episodio_abertura(con, ev, do_modo, agora))
        elif modo == "episodio_encerramento":
            resultados.append(_episodio_encerramento(con, ev, do_modo, agora))
        elif modo == "imediato":
            for d in do_modo:
                if d.tipo_alerta == "relevancia_alta":
                    r = _relevancia_alta(con, ev, agora, grupos, fechar_janelas)
                    if r is None:
                        return None
                    resultados.append(r)
                elif d.tipo_alerta == "falha_processamento":
                    resultados.append(_falha_processamento(con, ev, agora))
                elif d.tipo_alerta == "seguranca":
                    resultados.append(_seguranca(con, ev, d, agora))
                elif ev["tipo"] in ("alertas.bloqueado_privacidade", "alertas.sem_rota"):
                    resultados.append(_falha_do_alerta(con, ev, d, agora))
                else:
                    raise regras.SemRegra(f"destino imediato sem tratamento: {d.tipo_alerta}")
    return "+".join(dict.fromkeys(resultados))


def processar(
    con: psycopg.Connection, agora: datetime, *, limite: int = 500, fechar_janelas: bool = False
) -> ResultadoPassada:
    """Uma passada sobre os eventos pendentes do consumidor `alertas`. `fechar_janelas=True` grava os agrupados da
    rajada sem esperar a janela de 15 min fechar (fim de lote: semente da demo, testes)."""
    r = ResultadoPassada()
    grupos: dict[str, _Grupo] = {}
    for ev in eventos.pendentes(con, CONSUMIDOR, None, limite):
        r.eventos += 1
        try:
            with con.transaction():
                resultado = _tratar(con, ev, agora, grupos, fechar_janelas)
                if resultado is None:
                    r.retidos += 1
                    continue
                if resultado == "agrupado" and ev["tipo"] == "relevancia.avaliada":
                    continue  # o consumo é registrado junto com o aviso agrupado, no fim da passada
                eventos.registrar_consumo(con, CONSUMIDOR, ev["id"], resultado)
                r.resultados[resultado] += 1
        except regras.SemRegra:
            log.error("evento sem regra de alerta", extra={"evento": ev["id"], "tipo": ev["tipo"]})
            with con.transaction():
                eventos.registrar_consumo(con, CONSUMIDOR, ev["id"], "sem_regra")
                if not ev["tipo"].startswith("alertas."):  # P5: falha alta à equipe ClearAI, sem laço
                    eventos.publicar(
                        con,
                        esquemas.SemRota(tipo_origem=ev["tipo"], evento_id=ev["id"], ocorrido_em=agora),
                        origem="alertas",
                    )
            r.resultados["sem_regra"] += 1
        except c.AlertaBloqueado as erro:
            log.error(
                "alerta bloqueado pela guarda de privacidade",
                extra={"evento": ev["id"], "tipo": ev["tipo"], "motivo": str(erro)},
            )
            with con.transaction():
                eventos.registrar_consumo(con, CONSUMIDOR, ev["id"], "bloqueado_privacidade")
                if not ev["tipo"].startswith("alertas."):
                    eventos.publicar(
                        con,
                        esquemas.BloqueadoPrivacidade(
                            tipo_origem=ev["tipo"], tipo_alerta="—", ocorrencias=1, bloqueado_em=agora
                        ),
                        origem="alertas",
                    )
            r.resultados["bloqueado_privacidade"] += 1
        except Exception:
            r.falhas += 1
            r.falhas_ids.append(ev["id"])
            log.exception("falha ao gerar alerta do evento", extra={"evento": ev["id"], "tipo": ev["tipo"]})
    for chave, g in grupos.items():
        try:
            with con.transaction():
                gravar(
                    con, _alerta_agrupado(con, chave, g.eventos, g.modo), agora, evento_ids=[e["id"] for e in g.eventos]
                )
                for ev in g.eventos:
                    eventos.registrar_consumo(con, CONSUMIDOR, ev["id"], "agrupado")
                r.resultados["agrupado"] += len(g.eventos)
        except Exception:
            r.falhas += len(g.eventos)
            r.falhas_ids.extend(e["id"] for e in g.eventos)
            log.exception("falha ao gravar o aviso agrupado", extra={"chave": chave, "eventos": len(g.eventos)})
    log.info(
        "passada do motor de alertas",
        extra={"eventos": r.eventos, "retidos": r.retidos, "falhas": r.falhas, "resultados": dict(r.resultados)},
    )
    return r
