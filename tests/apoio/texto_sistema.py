"""Texto escrito pelo sistema, sem o texto literal da fonte (CA008-11, D008-06, ADR-95 do plano 008).

- HTML: remove **todo** elemento com a classe `trecho-fonte` (`span`, `q`, `blockquote`, `figure`...), com o
  conteúdo; fora deles, entra o texto e os atributos lidos por leitor de tela (`aria-label`, `title`, `alt`,
  `placeholder`). `script`, `style` e `template` ficam de fora. Só biblioteca padrão (`html.parser`).
- JSON da API: entram os textos de todos os campos, menos os que trazem texto literal da fonte ou endereços.
"""

from __future__ import annotations

from html.parser import HTMLParser
from typing import Any

CLASSE_LITERAL = "trecho-fonte"
ATRIBUTOS_DE_TEXTO = ("aria-label", "title", "alt", "placeholder")
VAZIOS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
)
SEM_TEXTO = frozenset({"script", "style", "template"})

# Campos da API com texto literal da fonte (exibidos como `.trecho-fonte` no React) ou com endereços.
CAMPOS_LITERAIS_API = frozenset(
    {
        "titulo",
        "trecho",
        "trechos",
        "trecho_data",
        "trechos_ia",
        "url_fonte",
        "url",
        "link",
        "href",
        "item_href",
        "href_lista",
        "fonte_nome",
        "fonte_orgao",
    }
)


class _Coletor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.partes: list[str] = []
        self._pilha: list[tuple[str, bool]] = []  # (tag, conteúdo fora do texto do sistema?)

    def _fora(self) -> bool:
        return any(marcado for _, marcado in self._pilha)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = (dict(attrs).get("class") or "").split()
        literal = CLASSE_LITERAL in classes
        if not (self._fora() or literal):
            self.partes.extend(v for nome, v in attrs if nome in ATRIBUTOS_DE_TEXTO and v)
        if tag not in VAZIOS:
            self._pilha.append((tag, literal or tag in SEM_TEXTO))

    def handle_endtag(self, tag: str) -> None:
        # fecha até a abertura correspondente (tolera `<p>` e `<li>` sem fechamento)
        for i in range(len(self._pilha) - 1, -1, -1):
            if self._pilha[i][0] == tag:
                del self._pilha[i:]
                return

    def handle_data(self, data: str) -> None:
        if not self._fora():
            self.partes.append(data)


def texto_do_sistema(html: str) -> str:
    coletor = _Coletor()
    coletor.feed(html)
    coletor.close()
    return " ".join(coletor.partes)


def texto_do_sistema_json(dados: Any) -> str:
    partes: list[str] = []

    def visitar(valor: Any) -> None:
        if isinstance(valor, str):
            partes.append(valor)
        elif isinstance(valor, dict):
            for chave, v in valor.items():
                if chave not in CAMPOS_LITERAIS_API:
                    visitar(v)
        elif isinstance(valor, list):
            for v in valor:
                visitar(v)

    visitar(dados)
    return " ".join(partes)
