"""Renderização do corpo dos alertas (texto e HTML) e a guarda de privacidade.

Os modelos ficam em `modelos/*.j2`; o HTML usa autoescape e nunca leva atributo `style` (CSP do painel, onde a
prévia é exibida). Todo corpo passa pela `GuardaPrivacidade`: CNPJ/CPF → o alerta não é gravado (Princípio 4,
CA009-06).

`blocos(html)` faz o caminho de volta do `alerta.html.j2`: o corpo gravado vira blocos de texto puro (título,
parágrafos, campos, link e seções com itens), para a API entregar ao React sem que ele precise injetar HTML.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup, Tag
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from painel.nucleo.ia.privacidade import GuardaPrivacidade

DIR_MODELOS = Path(__file__).parent / "modelos"
MODELO_VERSAO = "alerta/v1"
RODAPE = "Nemo por ClearIT · mensagem automática; responda pelo painel."
_ESTILO = re.compile(r"\sstyle\s*=", re.I)
# Ids técnicos nos links do painel (UUID canônico, minúsculo). A varredura tolerante da guarda junta letras e dígitos
# através de `/` e `-` e, por acaso (~0,8% por link), lê "itens/cee40682-8" como CNPJ alfanumérico válido. O id é
# gerado pelo sistema, não é dado de cliente: só ele sai do texto conferido; o resto do corpo é conferido igual.
_ID_EM_LINK = re.compile(
    r"/(?P<rota>itens|acoes|revisao(?:/diagnosticos)?)/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"(?![0-9A-Za-z])"
)

_ambiente = Environment(
    loader=FileSystemLoader(DIR_MODELOS),
    autoescape=select_autoescape(enabled_extensions=("html.j2",), default=False),
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
)
_guarda = GuardaPrivacidade()


class AlertaBloqueado(ValueError):
    """Corpo com dado individual (CNPJ/CPF) ou HTML fora do contrato. A mensagem nunca repete o valor."""


@dataclass(frozen=True)
class ItemCorpo:
    titulo: str
    link: str | None = None
    detalhe: str | None = None


@dataclass(frozen=True)
class Secao:
    titulo: str
    linhas: tuple[str, ...] = ()
    itens: tuple[ItemCorpo, ...] = ()


@dataclass(frozen=True)
class Dados:
    titulo: str
    introducao: str | None = None
    campos: tuple[tuple[str, str], ...] = ()
    link: str | None = None
    link_rotulo: str | None = None
    secoes: tuple[Secao, ...] = ()
    rodape: str = field(default=RODAPE)


@dataclass(frozen=True)
class Corpo:
    texto: str
    html: str


def _sem_ids_de_link(texto: str) -> str:
    return _ID_EM_LINK.sub(lambda m: f"/{m['rota']}/[id]", texto)


def conferir(texto: str, contexto: str = "alerta") -> None:
    achados = _guarda.encontrar(_sem_ids_de_link(texto))
    if achados:
        raise AlertaBloqueado(f"o {contexto} contém {' e '.join(a.upper() for a in achados)}; não foi gravado")


def renderizar(d: Dados) -> Corpo:
    texto = _ambiente.get_template("alerta.txt.j2").render(d=d).strip() + "\n"
    html = _ambiente.get_template("alerta.html.j2").render(d=d).strip() + "\n"
    if _ESTILO.search(html):
        raise AlertaBloqueado("o corpo HTML do alerta tem atributo style (proibido pela CSP)")
    conferir(texto)
    conferir(html)
    return Corpo(texto, html)


# ---- blocos estruturados (API) -----------------------------------------------------------------------------


def _texto_de(tag: Tag) -> str:
    return " ".join(tag.get_text(" ", strip=True).split())


def href_seguro(href: object) -> str | None:
    """Só caminho do próprio painel (`/x`, nunca `//host`) ou `https://`; o resto (javascript:, data:, http:) cai."""
    if not isinstance(href, str):
        return None
    valor = href.strip()
    if (valor.startswith("/") and not valor.startswith("//") and "\\" not in valor) or valor.startswith("https://"):
        return valor if not any(ord(ch) < 32 for ch in valor) else None
    return None


def _item(li: Tag) -> dict[str, str | None]:
    a = li.find("a")
    if isinstance(a, Tag):
        titulo = _texto_de(a)
        href = href_seguro(a.get("href"))
        a.extract()
    else:
        titulo, href = "", None
    resto = _texto_de(li)
    if not titulo:
        titulo, resto = resto, ""
    detalhe = resto[1:-1].strip() if resto.startswith("(") and resto.endswith(")") else (resto or None)
    return {"texto": titulo, "href": href, "detalhe": detalhe or None}


def blocos(html: str | None) -> dict[str, object] | None:
    """Corpo HTML (gerado por `alerta.html.j2`) → blocos de texto puro. HTML vazio ou fora do modelo → None."""
    if not html or not html.strip():
        return None
    raiz = BeautifulSoup(html, "lxml")
    conteiner = raiz.find("div", class_="alerta-email") or raiz.body
    if not isinstance(conteiner, Tag):
        return None
    saida: dict[str, object] = {
        "titulo": "",
        "paragrafos": [],
        "campos": [],
        "link": None,
        "secoes": [],
        "rodape": None,
    }
    paragrafos: list[str] = saida["paragrafos"]  # type: ignore[assignment]
    secao: dict[str, list] | None = None
    for el in conteiner.find_all(recursive=False):
        if el.name == "h2" and not saida["titulo"]:
            saida["titulo"] = _texto_de(el)
        elif el.name == "h3":
            secao = {"titulo": _texto_de(el), "paragrafos": [], "itens": []}
            saida["secoes"].append(secao)  # type: ignore[union-attr]
        elif el.name == "dl":
            rotulos = [_texto_de(x) for x in el.find_all("dt")]
            valores = [_texto_de(x) for x in el.find_all("dd")]
            saida["campos"] = [{"rotulo": r, "valor": v} for r, v in zip(rotulos, valores, strict=False)]
        elif el.name == "ul":
            itens = [_item(li) for li in el.find_all("li")]
            if secao is None:
                secao = {"titulo": "", "paragrafos": [], "itens": []}
                saida["secoes"].append(secao)  # type: ignore[union-attr]
            secao["itens"].extend(itens)
        elif el.name == "p":
            filhos = [f for f in el.contents if not (isinstance(f, str) and not f.strip())]
            if len(filhos) == 1 and isinstance(filhos[0], Tag) and filhos[0].name == "small":
                saida["rodape"] = _texto_de(el)
            elif len(filhos) == 1 and isinstance(filhos[0], Tag) and filhos[0].name == "a" and secao is None:
                href = href_seguro(filhos[0].get("href"))
                if href and saida["link"] is None:
                    saida["link"] = {"rotulo": _texto_de(filhos[0]), "href": href}
                else:
                    paragrafos.append(_texto_de(el))
            elif _texto_de(el):
                (secao["paragrafos"] if secao is not None else paragrafos).append(_texto_de(el))
    return saida


CABECALHO = "Pré-diagnóstico — aguardando revisão, não é conclusão"


def complemento(titulo: str, dados: dict, link: str | None) -> Corpo:
    conferir(titulo)
    campos = (
        ("Efeito", dados["efeito"]),
        ("Como afeta", dados["como_afeta"]),
        ("O que fazer", " • ".join(x["acao"] for x in dados["o_que_fazer"])),
        ("Fundamentos", " • ".join(f"{x['fonte']}: {x['trecho']}" for x in dados["fundamento"])),
    )
    return renderizar(Dados(CABECALHO, titulo, campos, link, "Abrir a revisão"))


def texto_cartao(texto: str, link: str, limite: int = 28_000) -> str:
    dados = texto.encode()
    if len(dados) <= limite:
        return texto
    fim = f"… ver o restante no painel — {link}"
    return dados[: max(0, limite - len(fim.encode()))].decode(errors="ignore") + fim
