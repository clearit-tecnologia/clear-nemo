"""Renderização do corpo dos alertas (texto e HTML) e a guarda de privacidade.

Os modelos ficam em `modelos/*.j2`; o HTML usa autoescape e nunca leva atributo `style` (CSP do painel, onde a
prévia é exibida). Todo corpo passa pela `GuardaPrivacidade`: CNPJ/CPF → o alerta não é gravado (Princípio 4,
CA009-06).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from painel.nucleo.ia.privacidade import GuardaPrivacidade

DIR_MODELOS = Path(__file__).parent / "modelos"
MODELO_VERSAO = "alerta/v1"
RODAPE = "Painel Tributário ClearIT · mensagem automática; responda pelo painel."
_ESTILO = re.compile(r"\sstyle\s*=", re.I)
# Ids técnicos nos links do painel (UUID canônico, minúsculo). A varredura tolerante da guarda junta letras e dígitos
# através de `/` e `-` e, por acaso (~0,8% por link), lê "itens/cee40682-8" como CNPJ alfanumérico válido. O id é
# gerado pelo sistema, não é dado de cliente: só ele sai do texto conferido; o resto do corpo é conferido igual.
_ID_EM_LINK = re.compile(
    r"/(?P<rota>itens|acoes|revisao/diagnosticos)/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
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
