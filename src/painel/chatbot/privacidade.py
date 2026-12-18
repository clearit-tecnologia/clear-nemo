"""Máscara da pergunta do chatbot (D007-08, D007-18, D007-26; CA007-14, CA007-15).

Ordem: 1) CPF/CNPJ pela `GuardaPrivacidade().mascarar_norma` (módulo compartilhado, sem alteração); 2) com
`mascarar_dv_invalido`, também a sequência no formato de CPF/CNPJ com dígito verificador errado; 3) nomes de clientes
públicos e fornecedores das tabelas de referência, lidos pela porta `FonteReferencia` (consulta local: a lista não
vai ao índice, à IA nem ao log), trocados pelo rótulo do setor.

Nomes: comparação sem acento e sem caixa, caractere a caractere (os índices do texto original se mantêm), com limite
de palavra; nome mais longo primeiro; também a variante sem o sufixo societário (LTDA, S/A, S.A., EIRELI, ME, EPP).
Mesmo nome nas duas listas → cliente público. Nome não reconhecido fica como está.

PRESUMIDO(fis-d007-18-nomes): só nomes com `minimo_palavras` palavras ou `minimo_caracteres` caracteres; a variante
sem sufixo societário só com 2 palavras ou mais; jurisdição ("Estado do Amazonas", "Município de Manaus", "União") e
os termos de `nunca_mascarar` (UFs, municípios da área da ZFM, "Brasil", "Zona Franca"...) nunca são trocados, para
não estragar perguntas da ZFM.
PRESUMIDO(fis-d007-18-cliente-privado): não há lista de clientes privados; o rótulo existe, mas não é produzido.
PRESUMIDO(fis-d007-26-dv): CPF/CNPJ com dígito errado mascarado só aqui (o módulo compartilhado continua igual).
"""

from __future__ import annotations

import functools
import logging
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from painel.chatbot import Privacidade
from painel.nucleo.ia.privacidade import MASCARA_CNPJ, MASCARA_CPF, GuardaPrivacidade
from painel.referencia import erp
from painel.referencia.fontes import FonteIndisponivel, FonteReferencia

log = logging.getLogger(__name__)

PRESUMIDO_NOMES = "fis-d007-18-nomes"
PRESUMIDO_CLIENTE_PRIVADO = "fis-d007-18-cliente-privado"
PRESUMIDO_DV = "fis-d007-26-dv"

CLIENTE_PUBLICO = "cliente_publico"
CLIENTE_PRIVADO = "cliente_privado"
FORNECEDOR = "fornecedor"
TIPOS_MASCARA = ("cnpj", "cpf", CLIENTE_PUBLICO, CLIENTE_PRIVADO, FORNECEDOR)

# Formato de CPF/CNPJ sem conferir o dígito verificador (D007-26). Separadores só nas posições do formato oficial.
_ANTES = r"(?<![\w./-])"
_DEPOIS = r"(?![\w]|[./-]\w)"
_CNPJ_FORMATO = re.compile(_ANTES + r"[0-9A-Z]{2}\.?[0-9A-Z]{3}\.?[0-9A-Z]{3}/?[0-9A-Z]{4}-?\d{2}" + _DEPOIS)
_CPF_FORMATO = re.compile(_ANTES + r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}" + _DEPOIS)

_SUFIXOS = re.compile(r"(?:[\s,.-]+(?:ltda|s/a|s\.a|sa|eireli|me|epp)\.?)+\s*$")
_ESPACOS = re.compile(r"\s+")
_PALAVRA = re.compile(r"\w+")
_INICIO_NAO_PALAVRA = re.compile(r"^\W+")
# Jurisdição (D007-18): nunca é nome de cliente a mascarar, mesmo sem o município do cliente.
_JURISDICAO = re.compile(
    r"^(?:(?:governo d[oa] )?estado(?: d[aeo]s?)? .+"
    r"|municipio(?: d[aeo]s?)? .+"
    r"|uniao|governo federal|distrito federal|republica federativa do brasil)$"
)


@functools.lru_cache(maxsize=8192)
def dobrar_char(c: str) -> str:
    """Um caractere sem acento e em minúscula, sempre com tamanho 1 (preserva os índices do texto)."""
    base = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)).lower()
    if len(base) == 1:
        return base
    menor = c.lower()
    return menor if len(menor) == 1 else c


def dobrar(texto: str) -> str:
    return "".join(dobrar_char(c) for c in texto)


def _forma(nome: str) -> str:
    return _INICIO_NAO_PALAVRA.sub("", _ESPACOS.sub(" ", dobrar(nome)).strip())


def so_jurisdicao(forma: str) -> bool:
    """Nome que é a jurisdição: "Estado do Amazonas", "Município de Manaus", "União" (sempre, D007-18)."""
    return _JURISDICAO.match(forma) is not None


@dataclass(frozen=True)
class Catalogo:
    """Formas dobradas dos nomes → tipo de máscara, indexadas pela primeira palavra (mais longas primeiro).
    A regex de cada nome é compilada só quando a primeira palavra aparece numa pergunta."""

    nomes: dict[str, str]
    indice: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _padroes: dict[str, re.Pattern[str]] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def montar(cls, entradas: list[tuple[str, str]], cfg: Privacidade) -> Catalogo:
        """`entradas`: (razão social, tipo)."""
        nunca = {_forma(x) for x in cfg.nunca_mascarar}
        nomes: dict[str, str] = {}
        for razao, tipo in entradas:
            limpa = _forma(erp.sem_documento_pessoal(razao or ""))
            sem_sufixo = _INICIO_NAO_PALAVRA.sub("", _SUFIXOS.sub("", limpa).strip())
            formas = [limpa]
            if sem_sufixo != limpa and len(sem_sufixo.split()) >= 2:  # "Manaus S.A." não vira "manaus"
                formas.append(sem_sufixo)
            for forma in formas:
                if not forma or forma in nunca or so_jurisdicao(forma):
                    continue
                if len(forma.split()) < cfg.minimo_palavras and len(forma) < cfg.minimo_caracteres:
                    continue
                if nomes.get(forma) != CLIENTE_PUBLICO:  # empate: cliente público prevalece
                    nomes[forma] = tipo
        indice: dict[str, list[str]] = {}
        for forma in nomes:
            primeira = _PALAVRA.match(forma)
            if primeira is not None:
                indice.setdefault(primeira.group(0), []).append(forma)
        return cls(nomes, {k: tuple(sorted(v, key=lambda n: (-len(n), n))) for k, v in indice.items()})

    def _padrao(self, forma: str) -> re.Pattern[str]:
        p = self._padroes.get(forma)
        if p is None:
            p = re.compile(r"\s+".join(re.escape(x) for x in forma.split(" ")) + r"(?!\w)")
            self._padroes[forma] = p
        return p

    def achar(self, dobrado: str) -> list[tuple[int, int, str]]:
        """(início, fim, tipo) dos nomes no texto já dobrado, sem sobreposição, o mais longo primeiro."""
        achados: list[tuple[int, int, str]] = []
        fim_ultimo = 0
        for palavra in _PALAVRA.finditer(dobrado):
            if palavra.start() < fim_ultimo:
                continue
            for forma in self.indice.get(palavra.group(0), ()):
                m = self._padrao(forma).match(dobrado, palavra.start())
                if m is not None:
                    achados.append((m.start(), m.end(), self.nomes[forma]))
                    fim_ultimo = m.end()
                    break
        return achados


VAZIO = Catalogo({})
AMBIENTES_ESTRITOS = ("producao",)  # sem carga aprovada: indisponível (Princípio 5); nos demais, só aviso


@dataclass
class _Cache:
    chave: Any = None
    catalogo: Catalogo = VAZIO
    trava: threading.Lock = field(default_factory=threading.Lock)


_CACHE = _Cache()


def catalogo(con: Any, fonte: FonteReferencia, cfg: Privacidade, *, ambiente: str) -> Catalogo:
    """Catálogo da fonte, em cache enquanto a `situacao()` (versão das cargas aprovadas) não mudar; montado por uma
    requisição de cada vez. `FonteIndisponivel` sobe: sem a lista, a pergunta não é processada (Princípio 5). Em
    produção, tabelas sem carga aprovada (lista vazia) também são indisponibilidade; nos demais ambientes, aviso."""
    s = fonte.situacao(con)
    chave = (fonte.nome, s.origem, s.atualizado_em, s.versao, cfg)
    with _CACHE.trava:
        if _CACHE.chave == chave:
            return _CACHE.catalogo
        entradas = [(c.razao_social, CLIENTE_PUBLICO) for c in fonte.clientes_publicos(con)]
        entradas += [(f.razao_social, FORNECEDOR) for f in fonte.fornecedores(con)]
        if s.versao is None or not entradas:
            if ambiente in AMBIENTES_ESTRITOS:
                raise FonteIndisponivel("tabelas de referência sem carga aprovada; a máscara de nomes não é possível")
            log.warning("tabelas de referência sem carga aprovada: o chatbot não mascara nomes de clientes")
        novo = Catalogo.montar(entradas, cfg)
        _CACHE.chave, _CACHE.catalogo = chave, novo
        return novo


@dataclass(frozen=True)
class PerguntaMascarada:
    texto: str
    mascaras: dict[str, int]

    @property
    def mascarada(self) -> bool:
        return any(self.mascaras.values())


def _documentos_dv_invalido(texto: str) -> tuple[str, int, int]:
    contagem = {"cnpj": 0}

    def trocar_cnpj(m: re.Match[str]) -> str:
        if not any(c.isdigit() for c in re.sub(r"[./-]", "", m.group(0))[:12]):
            return m.group(0)  # palavra em maiúsculas terminada em dois dígitos não é CNPJ
        contagem["cnpj"] += 1
        return MASCARA_CNPJ

    texto = _CNPJ_FORMATO.sub(trocar_cnpj, texto)
    texto, cpf = _CPF_FORMATO.subn(MASCARA_CPF, texto)
    return texto, contagem["cnpj"], cpf


def mascarar_pergunta(texto: str, cat: Catalogo, cfg: Privacidade) -> PerguntaMascarada:
    """Texto com CPF, CNPJ e nomes reconhecidos trocados; contagem por tipo (nunca o valor)."""
    m = GuardaPrivacidade().mascarar_norma(texto)
    texto = m.texto
    contagem = dict.fromkeys(TIPOS_MASCARA, 0) | {"cnpj": m.cnpj, "cpf": m.cpf}
    if cfg.mascarar_dv_invalido:
        texto, cnpj, cpf = _documentos_dv_invalido(texto)
        contagem["cnpj"] += cnpj
        contagem["cpf"] += cpf
    if cat.nomes:
        for inicio, fim, tipo in reversed(cat.achar(dobrar(texto))):
            texto = texto[:inicio] + getattr(cfg.rotulos, tipo) + texto[fim:]
            contagem[tipo] += 1
    return PerguntaMascarada(texto, contagem)
