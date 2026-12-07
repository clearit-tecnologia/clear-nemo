"""Frases do "Resumo do dia": montadas por código, nunca pela IA. Módulo puro (sem banco nem relógio).

Cada função recebe os dados já lidos pelo `servico` e devolve uma `Frase` (ou None, quando não há o que dizer).
Regras fixas:
- nenhuma frase traz valor em dinheiro; os `trechos` são citação literal da fonte;
- tramitação cita o andamento **literal**, entre aspas, e acrescenta sempre `AVISO_PROPOSICAO`; o código nunca
  afirma por conta própria que uma proposição foi aprovada;
- ordem: urgência (alta → baixa), depois o tipo (`ORDEM_TIPO`) e o peso (dias até o prazo); frases do mesmo item
  são juntadas numa só; no máximo `MAX_FRASES`, com o indicador "há mais".
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Literal

from painel.relevancia import razoes as rrazoes

Urgencia = Literal["alta", "media", "baixa"]
TipoFrase = Literal["item_novo", "tramitacao", "vigencia", "revisao", "acao", "alerta", "coleta"]

MAX_FRASES = 7
MAX_TRECHOS = 2
JANELA_PRAZO_DIAS = 7
AVISO_PROPOSICAO = "Proposição ainda não é norma."
VAZIO_TEXTO = "Nada novo desde a sua última visita"
SEM_ACAO = "Sem ação cadastrada: verificar se já foi ajustado"

ORDEM_URGENCIA: dict[str, int] = {"alta": 0, "media": 1, "baixa": 2}
ORDEM_TIPO: dict[str, int] = {
    "acao": 0,
    "vigencia": 1,
    "item_novo": 2,
    "revisao": 3,
    "tramitacao": 4,
    "coleta": 5,
    "alerta": 6,
}
_ESTADO_ACAO = {"a_fazer": "a fazer", "em_andamento": "em andamento"}


# ---- estruturas ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Acao:
    rotulo: str
    href: str


@dataclass(frozen=True)
class Fonte:
    nome: str | None
    papel: str | None
    url: str | None
    capturado_em: datetime | None


@dataclass(frozen=True)
class Frase:
    tipo: TipoFrase
    texto: str
    por_que: str | None
    acao: Acao
    link: str | None
    fonte: Fonte | None
    trechos: list[str]
    urgencia: Urgencia
    item_id: str | None = None
    tipos: list[str] = field(default_factory=list)
    peso: int = 0  # desempate dentro do mesmo tipo (dias até o prazo); não vai para a resposta
    complemento: str | None = None  # texto curto quando entra junto da frase principal do mesmo item (sem o título)

    def __post_init__(self) -> None:
        if not self.tipos:
            object.__setattr__(self, "tipos", [self.tipo])


@dataclass(frozen=True)
class ItemNovo:
    """Item de relevância alta avaliado na janela (dados do `ItemFeed` da 004)."""

    item_id: str
    titulo: str
    razoes: Sequence[str]
    trechos: Sequence[str]
    fonte: Fonte | None
    avaliado_em_hoje: bool
    sinal_buscar_ato: bool = False
    diagnostico_id: str | None = None
    diagnostico_estado: str | None = None


@dataclass(frozen=True)
class Tramitacao:
    item_id: str
    titulo: str
    descricao: str  # andamento literal da fonte
    situacao: str | None
    ocorrido_em: datetime | None
    fonte: Fonte | None


@dataclass(frozen=True)
class AcaoAberta:
    acao_id: str
    descricao: str
    status: str  # a_fazer | em_andamento
    prazo: date


@dataclass(frozen=True)
class Vigencia:
    item_id: str
    titulo: str
    data: date
    tipo_data: str | None  # vigencia | producao
    relevancia: str
    fonte: Fonte | None
    trechos: Sequence[str] = ()
    acoes: Sequence[AcaoAberta] = ()


@dataclass(frozen=True)
class DiagnosticoPendente:
    diagnostico_id: str
    item_id: str
    titulo: str
    data_referencia: date | None
    criado_em_dia: date | None  # dia (São Paulo) da geração


@dataclass(frozen=True)
class AcaoPendente:
    acao_id: str
    descricao: str
    status: str
    prazo: date
    item_id: str | None
    item_titulo: str | None


# ---- saudação -----------------------------------------------------------------------------------------------


def saudacao(agora_local: datetime) -> str:
    """'Bom dia' das 5h às 12h, 'Boa tarde' das 12h às 18h e 'Boa noite' no resto (horário já em São Paulo)."""
    h = agora_local.hour
    if 5 <= h < 12:
        return "Bom dia"
    if 12 <= h < 18:
        return "Boa tarde"
    return "Boa noite"


def primeiro_nome(nome: str | None, ator: str | None = None) -> str:
    for valor in (nome, ator):
        partes = (valor or "").split()
        if partes:
            return partes[0]
    return ""


# ---- apoio --------------------------------------------------------------------------------------------------


def _data(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def _ponto(texto: str) -> str:
    texto = texto.strip()
    return texto if texto.endswith((".", "!", "?")) else texto + "."


def _trechos(trechos: Iterable[str]) -> list[str]:
    saida: list[str] = []
    for t in trechos:
        t = " ".join(str(t).split()) if t else ""
        if t and t not in saida:
            saida.append(t)
    return saida[:MAX_TRECHOS]


def href_item(item_id: str) -> str:
    return f"/itens/{item_id}"


# ---- frases por tipo ----------------------------------------------------------------------------------------


def frase_item_novo(item: ItemNovo) -> Frase:
    """Ação: pré-diagnóstico (se houver e não tiver sido descartado) → sinal de mercado → ler e decidir."""
    if item.diagnostico_id and item.diagnostico_estado != "descartado":
        acao = Acao("Abrir pré-diagnóstico", f"/revisao/{item.diagnostico_id}")
    elif item.sinal_buscar_ato:
        acao = Acao("Buscar o ato oficial", href_item(item.item_id))
    else:
        acao = Acao("Ler e decidir", href_item(item.item_id))
    return Frase(
        tipo="item_novo",
        texto=_ponto(f"Novo item de relevância alta: {item.titulo}"),
        por_que=item.razoes[0] if item.razoes else None,
        acao=acao,
        link=href_item(item.item_id),
        fonte=item.fonte,
        trechos=_trechos(item.trechos),
        urgencia="alta" if item.avaliado_em_hoje else "media",
        item_id=item.item_id,
        complemento="Item novo de relevância alta.",
    )


def frase_tramitacao(t: Tramitacao) -> Frase:
    """Andamento literal entre aspas + `AVISO_PROPOSICAO`; o código não interpreta o andamento."""
    andamento = " ".join(t.descricao.split())
    texto = f"Tramitação de “{t.titulo}”: “{andamento}”"
    situacao = " ".join((t.situacao or "").split())
    if situacao and situacao.casefold() not in andamento.casefold():
        texto += f" (situação na fonte: “{situacao}”)"
    return Frase(
        tipo="tramitacao",
        texto=f"{_ponto(texto)} {AVISO_PROPOSICAO}",
        por_que="Andamento relevante de proposição acompanhada pelo painel",
        acao=Acao("Acompanhar a tramitação", href_item(t.item_id)),
        link=href_item(t.item_id),
        fonte=t.fonte,
        trechos=_trechos([andamento]),
        urgencia="media",
        item_id=t.item_id,
    )


def situacao_acao(a: AcaoAberta, hoje: date) -> str:
    return "atrasada" if a.prazo < hoje else _ESTADO_ACAO.get(a.status, a.status)


def frase_vigencia(v: Vigencia, hoje: date) -> Frase | None:
    """Vigência ou produção de efeitos entre hoje e +7 dias, relevância média ou alta."""
    dias = (v.data - hoje).days
    if not 0 <= dias <= JANELA_PRAZO_DIAS or v.relevancia not in ("alta", "media"):
        return None
    if v.acoes:
        a = min(v.acoes, key=lambda x: (x.prazo, x.acao_id))  # a de prazo mais curto (atrasada primeiro)
        por_que = f"Ação “{a.descricao}” {situacao_acao(a, hoje)}"
        acao = Acao("Abrir a ação", f"/acoes/{a.acao_id}")
    else:
        por_que = SEM_ACAO
        acao = Acao("Ler e decidir", href_item(v.item_id))
    prazo = rrazoes.frase_prazo(dias, v.data, v.tipo_data)
    return Frase(
        tipo="vigencia",
        texto=_ponto(f"{prazo}: {v.titulo}"),
        por_que=por_que,
        acao=acao,
        link=href_item(v.item_id),
        fonte=v.fonte,
        trechos=_trechos(v.trechos),
        urgencia="alta",
        item_id=v.item_id,
        peso=dias,
        complemento=_ponto(prazo),
    )


def frase_revisao(diags: Sequence[DiagnosticoPendente], hoje: date, *, pode_revisar: bool) -> Frase | None:
    """Pré-diagnósticos `aguardando_revisao`, agrupados numa frase. Com um só, a frase aponta para ele."""
    if not diags:
        return None
    n = len(diags)
    espera = max(((hoje - d.criado_em_dia).days for d in diags if d.criado_em_dia), default=0)
    vencido = any(d.data_referencia is not None and d.data_referencia < hoje for d in diags)
    if n == 1:
        d = diags[0]
        texto = f"Pré-diagnóstico aguardando revisão: {d.titulo}"
        rotulo = "Revisar o pré-diagnóstico" if pode_revisar else "Ver o pré-diagnóstico"
        acao = Acao(rotulo, f"/revisao/{d.diagnostico_id}")
        item_id, link = d.item_id, href_item(d.item_id)
    else:
        texto = f"{n} pré-diagnósticos aguardando revisão"
        acao = Acao("Abrir a fila de revisão" if pode_revisar else "Ver a fila de revisão", "/revisao")
        item_id, link = None, "/revisao"
    if n == 1:
        por_que = rrazoes.razao_diagnostico(espera)
    elif espera > 0:
        por_que = f"O mais antigo aguarda há {_plural(espera, 'dia', 'dias')}"
    else:
        por_que = "Todos chegaram hoje"
    if vencido:
        por_que += "; há prazo vencido"
    return Frase(
        tipo="revisao",
        texto=_ponto(texto),
        por_que=por_que,
        acao=acao,
        link=link,
        fonte=None,
        trechos=[],
        urgencia="alta" if vencido else "media",
        item_id=item_id,
        complemento="Pré-diagnóstico aguardando revisão.",
    )


def frase_acao(a: AcaoPendente, hoje: date) -> Frase | None:
    """Ação aberta atrasada ou vencendo em até 7 dias."""
    dias = (a.prazo - hoje).days
    if dias > JANELA_PRAZO_DIAS or a.status not in _ESTADO_ACAO:
        return None
    situacao = rrazoes.razao_acao(dias)
    por_que = f"Prazo {_data(a.prazo)}" + (f" · item: {a.item_titulo}" if a.item_titulo else "")
    texto = _ponto(f"Ação “{a.descricao}”: {situacao[0].lower()}{situacao[1:]}")
    return Frase(
        tipo="acao",
        texto=texto,
        por_que=por_que,
        acao=Acao("Abrir a ação", f"/acoes/{a.acao_id}"),
        link=href_item(a.item_id) if a.item_id else f"/acoes/{a.acao_id}",
        fonte=None,
        trechos=[],
        urgencia="alta" if dias <= 0 else "media",
        item_id=a.item_id,
        peso=dias,
        complemento=texto,
    )


def frase_alertas(nao_lidos: Mapping[str, int], rotulos: Mapping[str, str]) -> Frase | None:
    """Contagem de alertas não lidos por tipo (do maior para o menor)."""
    contagens = sorted(((t, n) for t, n in nao_lidos.items() if n > 0), key=lambda x: (-x[1], x[0]))
    total = sum(n for _, n in contagens)
    if not total:
        return None
    por_tipo = ", ".join(f"{n} de {rotulos.get(t, t)}" for t, n in contagens)
    return Frase(
        tipo="alerta",
        texto=_ponto(_plural(total, "alerta não lido", "alertas não lidos")),
        por_que=por_tipo,
        acao=Acao("Abrir os alertas", "/alertas?estado=nao_lidos"),
        link="/alertas?estado=nao_lidos",
        fonte=None,
        trechos=[],
        urgencia="baixa",
    )


def frase_coleta(fontes_com_falha: Sequence[str]) -> Frase | None:
    """Só aparece com falha. `fontes_com_falha`: nomes das fontes ativas com falha ou suspensas."""
    if not fontes_com_falha:
        return None
    n = len(fontes_com_falha)
    nomes = ", ".join(fontes_com_falha[:3]) + (f" e mais {n - 3}" if n > 3 else "")
    return Frase(
        tipo="coleta",
        texto=_ponto(_plural(n, "fonte com falha na coleta", "fontes com falha na coleta")),
        por_que=f"Novidades destas fontes podem chegar atrasadas: {nomes}",
        acao=Acao("Ver a saúde da coleta", "/#bloco-saude"),
        link="/#bloco-saude",
        fonte=None,
        trechos=[],
        urgencia="media",
    )


# ---- ordem e junção -----------------------------------------------------------------------------------------


def chave(f: Frase) -> tuple[int, int, int]:
    return (ORDEM_URGENCIA[f.urgencia], ORDEM_TIPO[f.tipo], f.peso)


def juntar(frases: Sequence[Frase]) -> list[Frase]:
    """Frases do mesmo `item_id` viram uma: a principal (a mais urgente) dá tipo, texto, ação, link e fonte; das
    demais entra só o `complemento` (sem repetir o título; a tramitação entra inteira, com o aviso). Os porquês são
    juntados sem repetição e sem o que o texto já diz."""
    grupos: dict[str, list[Frase]] = {}
    saida: list[Frase | str] = []
    for f in frases:
        if f.item_id is None:
            saida.append(f)
            continue
        if f.item_id not in grupos:
            grupos[f.item_id] = []
            saida.append(f.item_id)
        grupos[f.item_id].append(f)
    resultado: list[Frase] = []
    for x in saida:
        if isinstance(x, Frase):
            resultado.append(x)
            continue
        grupo = sorted(grupos[x], key=chave)
        principal = grupo[0]
        if len(grupo) == 1:
            resultado.append(principal)
            continue
        textos = [principal.texto] + [g.complemento or g.texto for g in grupo[1:]]
        texto = " ".join(dict.fromkeys(textos))
        porques = [
            p for p in dict.fromkeys(g.por_que for g in grupo if g.por_que) if p.casefold() not in texto.casefold()
        ]
        resultado.append(
            replace(
                principal,
                texto=texto,
                por_que=" · ".join(porques) or None,
                fonte=principal.fonte or next((g.fonte for g in grupo if g.fonte), None),
                trechos=_trechos(t for g in grupo for t in g.trechos),
                tipos=list(dict.fromkeys(t for g in grupo for t in g.tipos)),
            )
        )
    return resultado


def organizar(frases: Iterable[Frase | None], limite: int | None = MAX_FRASES) -> tuple[list[Frase], bool, int]:
    """Junta por item, ordena e corta (`limite=None`: todas). Devolve (frases exibidas, há mais, total antes do
    corte)."""
    juntas = sorted(juntar([f for f in frases if f is not None]), key=chave)  # `sorted` é estável
    if limite is None:
        return juntas, False, len(juntas)
    return juntas[:limite], len(juntas) > limite, len(juntas)
