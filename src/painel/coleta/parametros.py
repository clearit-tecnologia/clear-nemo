"""Parâmetros de cada tipo de coletor (plano 001 §7.4).

Validam `fonte_versao.parametros` na sincronização do catálogo: um erro aqui aborta a
sincronização inteira, nunca na hora da coleta.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_DURACAO = re.compile(r"^\s*(\d+)\s*(min|h|d)\s*$")


def duracao(texto: str) -> timedelta:
    m = _DURACAO.match(texto)
    if not m:
        raise ValueError(f"duração inválida {texto!r}; use por exemplo 30min, 6h ou 30d")
    unidade = {"min": "minutes", "h": "hours", "d": "days"}[m.group(2)]
    return timedelta(**{unidade: int(m.group(1))})


class ParametrosComuns(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    minimo_caracteres: int = Field(200, ge=1)
    timeout_s: float = Field(30, gt=0, le=300)
    tamanho_max_mb: float = Field(100, gt=0, le=1024)
    # Silêncio da fonte (D001-16): frequência esperada de PUBLICAÇÃO (não de coleta). None = não monitora.
    publicacao_esperada: str | None = None
    dias_uteis: bool = False  # conta só dias úteis (ex.: DOU)
    feriados: list[date] = []  # feriados extras (estaduais, municipais, pontos facultativos decretados)
    silencio_suspenso_ate: date | None = None  # suspensão manual (ex.: defeso eleitoral)
    # Quebra silenciosa (D001-16): queda da lista abaixo desta fração do menor dos 3 últimos = falha
    queda_maxima: float = Field(0.5, ge=0, le=1)
    # Formato do user-agent (painel.coleta.http.user_agent); a identificação e o contato não mudam.
    formato_ua: Literal["padrao", "navegador_compativel"] = "padrao"

    @field_validator("publicacao_esperada")
    @classmethod
    def _publicacao(cls, v: str | None) -> str | None:
        if v is not None:
            duracao(v)
        return v


def _regex_valida(valor: str | None) -> str | None:
    if valor is not None:
        try:
            re.compile(valor)
        except re.error as erro:
            raise ValueError(f"expressão regular inválida: {erro}") from None
    return valor


def _css_valido(valor: str | None) -> str | None:
    if valor is not None:
        import soupsieve

        try:
            soupsieve.compile(valor)
        except soupsieve.SelectorSyntaxError as erro:
            raise ValueError(f"seletor CSS inválido: {erro}") from None
    return valor


# Links que nunca são documentos no Plone do gov.br: barra de compartilhamento (Facebook, ..., "Copiar para área de
# transferência"), tags (#category, .subject-noticia), paginação, menu de acessibilidade, trilha e aviso do portal.
IGNORAR_LINKS_PADRAO = (
    ".social-links, #viewlet-social-like, #category, .subject-noticia, .listingBar, .paginacao, "
    ".govbr-skip-menu, #portal-breadcrumbs-wrapper, .portalMessage"
)


# Campos de `modelo_titulo` e `modelo_chave` do coletor html (ver ParametrosHtml).
CAMPOS_MODELO = frozenset({"tipo", "numero", "texto", "titulo", "ano"})


def _modelos_validos(modelos: list[str]) -> list[str]:
    import string

    for modelo in modelos:
        try:
            campos = [c for _, c, espec, conv in string.Formatter().parse(modelo) if c is not None or espec or conv]
        except ValueError as erro:
            raise ValueError(f"modelo inválido {modelo!r}: {erro}") from None
        desconhecidos = sorted({c or "<vazio>" for c in campos} - CAMPOS_MODELO)
        if desconhecidos:
            raise ValueError(
                f"modelo {modelo!r} com campo desconhecido {desconhecidos} (use {', '.join(sorted(CAMPOS_MODELO))})"
            )
    return modelos


class RegraTipoAto(BaseModel):
    """Tipo do ato de um link (ex.: "Lei Complementar") quando `url` casa com a URL do link ou `texto` com o texto
    do item (`seletor_item`; sem item, o do link). Regex, sem distinguir caixa."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tipo: str = Field(min_length=1)
    url: str | None = None
    texto: str | None = None

    _re = field_validator("url", "texto")(_regex_valida)

    @model_validator(mode="after")
    def _alguma(self) -> RegraTipoAto:
        if self.url is None and self.texto is None:
            raise ValueError("regra de tipo sem `url` nem `texto`")
        return self


class ParametrosHtml(ParametrosComuns):
    seletor_conteudo: str = Field(min_length=1)
    seletor_links: str = "a[href]"
    filtro_link: str | None = None
    # Links dentro destes elementos não viram candidatos (vazio = nenhum); padrão para o Plone do gov.br.
    ignorar_links_em: str = IGNORAR_LINKS_PADRAO
    # URLs que não viram candidatos; padrão: busca/tags do Plone (`@@search?SearchableText=...`).
    excluir_link: str | None = r"/@@search(?:[/?]|$)"
    # Lista de permissão: só URLs (absolutas) que casam viram candidatos (None = todas). Aplicada depois da contagem
    # da quebra silenciosa, como `excluir_link`; `filtro_link` é anterior à contagem e muda o histórico.
    incluir_link: str | None = None
    # Data de publicação na lista: elemento do item do link (o ancestral mais próximo do link com exatamente um
    # elemento que casa e sem link de outro documento); lê `datetime`/`content`/`title` e o texto
    # (dd/mm/aaaa [hh:mm|hhhmm] ou ISO 8601). Sem data na lista, a página HTML do ato baixada é consultada.
    seletor_data: str | None = None
    # Item da lista (ex.: ".panel" do acordeão do CGIBS): com ele, data (`seletor_data`) e título valem por item;
    # link fora de qualquer item segue as regras sem item.
    seletor_item: str | None = None
    # Título do item (dentro de `seletor_item`, ex.: ".panel-title"): vira o título e a base da `regra_chave` do 1º
    # documento do item; os demais documentos do item ficam "título — texto do link", sem chave de ato.
    seletor_titulo: str | None = None
    # Elementos cujo texto sai do rótulo do link e do título do item (ex.: "small" com "(.pdf 481,30 KBytes)").
    ignorar_no_rotulo: str | None = None
    # Título e chave montados por modelo (listas de legislação, ex.: Suframa: link "12.955" para o Planalto, data e
    # descrição em outras células da linha). Campos: {tipo} (1ª regra de `tipos_ato` que casa), {numero} (1º número
    # no texto do link, ex.: "214" de "LCP 214"), {texto} (texto do link), {titulo} (`seletor_titulo`
    # do item), {ano} (`ano_na_url`, senão o ano da data do item). Vale o 1º modelo com todos os campos preenchidos;
    # nenhum = título como sem modelo. Com `modelo_chave`, a `regra_chave` só vê o texto do modelo (nunca a descrição,
    # que cita outros atos); sem modelo preenchido, sem chave da lista.
    tipos_ato: list[RegraTipoAto] = []
    modelo_titulo: list[str] = []
    modelo_chave: list[str] = []
    # Ano do ato no endereço do link (regex; vale o 1º grupo preenchido), ex.: "/_ato2023-2026/2026/" do Planalto.
    ano_na_url: str | None = None
    # URLs que viram candidato só com o que a lista diz (título, data, chave), sem nenhuma requisição: visualizador do
    # DOU (domínio que bloqueia robôs) ou documento já monitorado por outra fonte (ex.: LC 214 no planalto-lc214).
    nao_baixar_link: str | None = None
    # Fuso das datas sem fuso (lista ou página do ato); data sem hora = meia-noite neste fuso.
    fuso_data: str = "America/Manaus"
    # Conteúdo principal da página de ATO baixada (extração para o chatbot); None = ordem padrão do extrator
    # (`classificacao.extracao.documento.SELETORES_DOCUMENTO`). Seletor ausente na página cai nessa ordem.
    seletor_documento: str | None = None
    ruidos: list[str] = []
    regra_chave: str | None = None
    baixar_anexos: bool = True
    extensoes_anexo: list[str] = [".pdf", ".xml", ".xsd", ".zip"]
    # Links só do host da fonte; anexos em outro host oficial exigem listá-lo aqui (o host ou um domínio-pai,
    # ex.: "in.gov.br" aceita "www.in.gov.br"). Links de outros domínios são ignorados sem requisição.
    dominios_permitidos: list[str] = []
    max_revalidacoes: int = Field(20, ge=0, description="anexos conhecidos reconsultados por execução")
    revalidar_apos_h: float = Field(24, gt=0)

    _filtro = field_validator("filtro_link", "excluir_link", "incluir_link", "ano_na_url", "nao_baixar_link")(
        _regex_valida
    )
    _modelos = field_validator("modelo_titulo", "modelo_chave")(_modelos_validos)
    _css = field_validator("seletor_documento", "seletor_data", "seletor_item", "seletor_titulo", "ignorar_no_rotulo")(
        _css_valido
    )

    @field_validator("fuso_data")
    @classmethod
    def _fuso(cls, v: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"fuso desconhecido: {v!r} (use um nome IANA, ex.: America/Manaus)") from None
        return v

    @field_validator("ignorar_links_em")
    @classmethod
    def _ignorar(cls, v: str) -> str:
        return _css_valido(v) if v.strip() else ""

    @field_validator("regra_chave")
    @classmethod
    def _regra(cls, v: str | None) -> str | None:
        from painel.coleta.chaves import REGRAS

        if v is not None and v not in REGRAS:
            raise ValueError(f"regra_chave desconhecida: {v} (opções: {', '.join(sorted(REGRAS))})")
        return v

    @field_validator("dominios_permitidos")
    @classmethod
    def _dominios(cls, v: list[str]) -> list[str]:
        saida = []
        for d in v:
            d = d.strip().lower().strip(".")
            if not d or "/" in d or ":" in d or "*" in d:
                raise ValueError(f"domínio permitido inválido: {d!r} (use só o host, ex.: www.in.gov.br)")
            saida.append(d)
        return saida

    @field_validator("ruidos")
    @classmethod
    def _ruidos(cls, v: list[str]) -> list[str]:
        for r in v:
            _regex_valida(r)
        return v


class ParametrosRss(ParametrosComuns):
    minimo_caracteres: int = Field(1, ge=1)
    minimo_itens_historico: int = Field(3, ge=1)
    regra_chave_referida: bool = True


_SECAO = Literal["DO1", "DO2", "DO3", "DO1E", "DO2E", "DO3E"]
_CITACOES_LC = [
    "LC 214/2025",
    "LC 214",
    "LCP 214",
    "Lei Complementar nº 214",
    "Lei Complementar 214/2025",
    "LC 227/2026",
    "LC 227",
    "LCP 227",
    "Lei Complementar nº 227",
    "Lei Complementar 227/2026",
]


class ParametrosInlabs(ParametrosComuns):
    """DOU via INLABS (D001-07: todas as seções; D001-15: filtro em duas etapas)."""

    minimo_caracteres: int = Field(1, ge=1)
    url_base: str = "https://inlabs.in.gov.br"
    # Seções regulares: edição ausente em dia útil depois do prazo é falha. Extras: podem não existir.
    secoes: list[_SECAO] = ["DO1", "DO2", "DO3"]
    secoes_extras: list[_SECAO] = ["DO1E", "DO2E", "DO3E"]
    # Só a ausência destas (no dia útil, depois do prazo) é falha `zip_ausente`; as demais seções regulares
    # ausentes são tentadas de novo na execução seguinte, sem descartar as já baixadas (revisão de 25/11).
    secoes_obrigatorias: list[_SECAO] = ["DO1"]
    # Etapa 1 (metadados): seções que passam direto; as demais só com termo forte.
    secoes_prioritarias: list[_SECAO] = ["DO1", "DO1E"]
    orgaos_prioritarios: list[str] = [
        "Superintendência da Zona Franca de Manaus",
        "Suframa",
        "Ministério da Fazenda",
        "Receita Federal",
        "Ministério do Desenvolvimento, Indústria, Comércio e Serviços",
        "Comitê Gestor do Imposto sobre Bens e Serviços",
        "Comitê Gestor do IBS",
        "Conselho Nacional de Política Fazendária",
        "Confaz",
    ]
    # Suposição (plano §15): termos fortes = citações das LCs + cClassTrib + Comitê Gestor do IBS.
    termos_fortes: list[str] = [*_CITACOES_LC, "cClassTrib", "Comitê Gestor do IBS"]
    # Etapa 2 (termos), versão inicial editável da D001-15, com as sugestões de inclusão.
    termos: list[str] = Field(
        default=[
            *_CITACOES_LC,
            "IBS",
            "CBS",
            "reforma tributária",
            "cClassTrib",
            "Comitê Gestor",
            "Imposto Seletivo",
            "Zona Franca de Manaus",
            "Áreas de Livre Comércio",
            "Amazônia Ocidental",
            "Suframa",
            "crédito presumido",
        ],
        min_length=1,
    )
    prazo_publicacao: str = "10:00"
    cookie_sessao: str = "inlabs_session_cookie"
    max_arquivos_zip: int = Field(5000, ge=1)
    max_zip_mb: float = Field(100, gt=0)  # download do ZIP (memória)
    max_descompactado_mb: float = Field(500, gt=0)

    @field_validator("prazo_publicacao")
    @classmethod
    def _hora(cls, v: str) -> str:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise ValueError("use hh:mm")
        return v


class ParametrosPlanalto(ParametrosComuns):
    padrao_capitulo: str = r"^\s*CAP[ÍI]TULO\s+[IVXLCDM]+(?:-[A-Z])?\b"
    padroes_hierarquia: list[str] = [r"^\s*LIVRO\s+[IVXLCDM]+(?:-[A-Z])?\b", r"^\s*T[ÍI]TULO\s+[IVXLCDM]+(?:-[A-Z])?\b"]
    minimo_capitulos: int = Field(3, ge=1)
    capitulo_trilha_zfm: str = r"zona\s+franca\s+de\s+manaus|[áa]reas?\s+de\s+livre\s+com[ée]rcio"
    seletor_conteudo: str = "body"
    chave_documento: str = "lei-complementar:214/2025"

    _p = field_validator("padrao_capitulo", "capitulo_trilha_zfm")(_regex_valida)


class ParametrosCalculadora(ParametrosComuns):
    """D001-04: versão da base = tags das releases do repositório oficial no GitHub (feed Atom)."""

    minimo_caracteres: int = Field(1, ge=1)
    extrator: Literal["atom_releases", "json", "regex"] = "atom_releases"
    caminho: str | None = Field(None, description="json: caminho a.b.c; regex: expressão com 1 grupo")
    minimo_versoes: int = Field(1, ge=1)  # feed sem nenhuma tag = falha (quebra silenciosa)

    @field_validator("caminho")
    @classmethod
    def _caminho(cls, v: str | None) -> str | None:
        return v.strip() if v else v


class ParametrosTabela(ParametrosComuns):
    minimo_caracteres: int = Field(1, ge=1)
    seletor_link_arquivo: str | None = None
    formato: Literal["csv", "xlsx", "pdf", "desconhecido"] = "desconhecido"
    separador_csv: str = ";"
    codificacao_csv: str = "utf-8-sig"
    colunas_obrigatorias: list[str] = []
    minimo_linhas: int = Field(1, ge=0)
    coluna_chave: str | None = None  # diff da tabela (spec 002 §5.5); padrão: cClassTrib, senão a 1ª coluna


class ParametrosLegislativo(ParametrosComuns):
    minimo_caracteres: int = Field(1, ge=1)
    casa: Literal["camara", "senado"]
    termos: list[str] = Field(default=["LC 214/2025", "LC 227/2026", "IBS", "CBS", "reforma tributária"], min_length=1)
    andamentos_relevantes: list[str] = Field(
        default=[
            "aprovação em plenário",
            "aprovado em plenário",
            "remessa à sanção",
            "enviado à sanção",
            "sanção",
            "sancionada",
            "transformado em norma jurídica",
            "veto",
            "vetado",
            "arquivada",
            "arquivamento",
        ],
        min_length=1,
    )
    campos_obrigatorios: list[str] = []
    dias_busca: int = Field(30, ge=1, le=3650)
    max_paginas: int = Field(5, ge=1, le=50)
    itens_por_pagina: int = Field(100, ge=1, le=100)


PARAMETROS_POR_TIPO: dict[str, type[ParametrosComuns]] = {
    "html": ParametrosHtml,
    "rss": ParametrosRss,
    "inlabs": ParametrosInlabs,
    "planalto_capitulos": ParametrosPlanalto,
    "calculadora_versao": ParametrosCalculadora,
    "tabela": ParametrosTabela,
    "api_legislativo": ParametrosLegislativo,
}
