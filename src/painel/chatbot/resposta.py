"""Resposta a uma pergunta (spec 007 §5.2 e §5.3; plano 007 §4 e §7.4).

Dois passos (lote 2):
- `preparar` (na requisição): validação do tamanho e máscara (D007-08, D007-18; `privacidade`). Lista de clientes e
  fornecedores fora (`FonteIndisponivel`) sobe daqui, antes de gravar qualquer coisa (a web responde 503).
- `processar` (na thread de geração, com conexão própria): intenções (SVRS, cálculo) → busca → evento `documentos` →
  IA em streaming → evento `frase` para cada frase já validada → validação completa → gravação. Sem trecho
  recuperado → `sem_base_limiar`, sem chamar a IA (CA007-02). Resposta substituída no fim (citação inválida, cálculo,
  sem base) depois de frases já mostradas → evento `substituir` (CA007-03).
`responder` = `preparar` + `processar`, síncrono (semente da demo, testes).

A IA: com `Dependencias.adaptador` (servidor real, criado uma vez na subida da web), a resposta vem do modelo; sem ele
(dev/demo), o **gerador extrativo** monta o JSON a partir dos trechos recuperados e o entrega por um `AdaptadorFixo`
criado para a pergunta. Nos dois casos a chamada passa pelo `ServicoIA.executar_stream("chat_resposta", ...)`, fica em
`nucleo.ia_chamada` e é validada pelo pydantic. Servidor de IA fora → resultado `erro` (nunca "não sei").

Cancelamento (CA007-09): `Controle.cancelar` de outra thread; na geração, fecha a conexão com o LLM na hora. Fica
registrado como `cancelada` com a fase (`busca` ou `geracao`) e quem cancelou.
PRESUMIDO(fis-d007-cancelada-sem-texto): o texto parcial já mostrado não é gravado no histórico.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import re
import secrets
import string
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from painel.chatbot import ConfigChatbot, embeddings, fatiador, fluxo_json, intencao, persistencia, privacidade
from painel.chatbot import busca as cbusca
from painel.chatbot.busca import TrechoRecuperado
from painel.chatbot.embeddings import Embedder
from painel.nucleo import tempo as ntempo
from painel.nucleo import texto as ntexto
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.fila import FalhaTemporaria
from painel.nucleo.ia.adaptador import AdaptadorLLM
from painel.nucleo.ia.configuracao import ConfigTarefas
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from painel.nucleo.ia.tipos import IACancelada, IAErro, IAOcupada
from painel.nucleo.tempo import Relogio
from painel.referencia.fontes import FonteReferencia, criar_fonte

log = logging.getLogger(__name__)

TAREFA = "chat_resposta"
FRASES_EXTRATIVAS = 2
INSTRUCAO_CALCULO = "A pergunta pede cálculo. Não calcule; apenas indique as regras aplicáveis presentes nos trechos."

Resultado = Literal[
    "respondida",
    "sem_base_limiar",
    "sem_base_oficial",  # só no histórico da demo de 01/12 (sinais de mercado; D007-02 tirou)
    "substituida_citacao",
    "substituida_calculo",
    "sem_base_modelo",
    "tabela_svrs",
    "erro",
    "recusada_fila_cheia",
    "recusada_em_andamento",
    "cancelada",
]


# ---- saída do modelo (schema chat_resposta v2) -----------------------------------------------------------------
# v2 (20/12/2026): `frases` antes de `tipo`. Com a gramática, o modelo segue a ordem do schema; na v1 ele decidia
# `sem_base` antes de ler os trechos e recusava demais (homologação no gateway). Agora escreve as frases e decide
# depois. Mesmos limites da v1 e mesmo significado de `tipo` (frases mostradas e depois `sem_base` → substituídas).
# A v1 continua em `recursos_ia` (registrada com o hash dela); o pydantic aceita as duas ordens.


class FraseChat(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    texto: str = Field(min_length=1, max_length=600)
    citacoes: list[int] = Field(min_length=1, max_length=4)


class SaidaChat(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    frases: list[FraseChat] = Field(max_length=12)
    tipo: Literal["resposta", "sem_base"]


def especializar(k: int) -> Callable[[dict], dict]:
    """Citações só em 1..k (CA007-03 também é conferido por código: o `fixo` não tem gramática)."""

    def aplicar(schema: dict) -> dict:
        schema["$defs"]["FraseChat"]["properties"]["citacoes"]["items"] = {
            "type": "integer",
            "enum": list(range(1, k + 1)),
        }
        return schema

    return aplicar


# ---- gerador extrativo -----------------------------------------------------------------------------------------

Gerador = Callable[[list[TrechoRecuperado], list[str]], str]


def _pontos(frase: str, lexemas: list[str]) -> int:
    """Quantos lexemas da pergunta aparecem como início de palavra da frase (sem acento e sem caixa)."""
    palavras = intencao.dobrar(frase).split()
    return sum(1 for lx in lexemas if any(p.lstrip("(\"'").startswith(lx) for p in palavras))


def melhor_frase(texto: str, lexemas: list[str]) -> str:
    """A frase do trecho com mais lexemas da pergunta; empate (ou sem lexemas) → a primeira."""
    fs = fatiador.frases(texto) or [fatiador.primeira_frase(texto)]
    return max(fs, key=lambda f: (_pontos(f, lexemas), -fs.index(f)))


def gerar_extrativo(trechos: list[TrechoRecuperado], lexemas: list[str]) -> str:
    """JSON `chat_resposta` com a frase mais aderente à pergunta de cada um dos primeiros trechos (1 ou 2 frases),
    cada uma citando o seu trecho. Não inventa texto: toda frase é cópia literal de um trecho recuperado."""
    frases: list[dict[str, Any]] = []
    vistas: set[str] = set()
    for n, t in enumerate(trechos, start=1):
        frase = melhor_frase(t.texto, lexemas)[:600]
        chave = ntexto.normalizar_para_comparacao(frase)
        if not frase or chave in vistas:
            continue
        vistas.add(chave)
        frases.append({"texto": frase, "citacoes": [n]})
        if len(frases) >= FRASES_EXTRATIVAS:
            break
    if not frases:
        return json.dumps({"frases": [], "tipo": "sem_base"}, ensure_ascii=False)
    return json.dumps({"frases": frases, "tipo": "resposta"}, ensure_ascii=False)


# ---- validação pós-resposta (plano 007 §7.4) ----------------------------------------------------------------------

_MARCADOR = re.compile(r"\s*\[\d+(?:\s*,\s*\d+)*\]")
_MONETARIO = re.compile(r"r\$|\breais\b|\d\s*(mil|milh[oõ]es|bilh[oõ]es)\b", re.IGNORECASE)
_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")


@dataclass(frozen=True)
class Validacao:
    resultado: Resultado
    frases: list[dict[str, Any]]
    motivo: str | None = None


def _base_numeros(t: TrechoRecuperado) -> str:
    """Onde um número da frase pode estar: corpo do trecho citado e a identificação do documento (título, fonte e
    rótulo de capítulo), que o modelo vê no cabeçalho — "A LC 214/2025 ..." cita o título, não o corpo. Fora:
    captura, página e versão (metadados, não conteúdo da norma) e qualquer trecho não citado."""
    partes = (t.texto, t.titulo, t.fonte_nome, t.rotulo)
    return " ".join(ntexto.normalizar_para_comparacao(p) for p in partes if p)


def validar_frase(f: FraseChat, trechos: list[TrechoRecuperado]) -> Validacao:
    """Uma frase: citação em 1..k, sem valor em R$ e números presentes nos trechos citados — corpo ou identificação
    do documento, ver `_base_numeros` (plano 007 §7.4). No streaming (`_frase_do_fluxo`), cada frase passa por aqui
    antes de ser mostrada; no fim, `validar` repete para a resposta inteira."""
    k = len(trechos)
    if not f.citacoes:
        return Validacao("substituida_citacao", [], "frase sem citação")
    fora = [n for n in f.citacoes if not 1 <= n <= k]
    if fora:
        return Validacao("substituida_citacao", [], f"citação fora de 1..{k}: {fora}")
    texto = _MARCADOR.sub("", f.texto).strip()  # as referências [n] saem de `citacoes` (contrato do template)
    if not texto:
        return Validacao("substituida_citacao", [], "frase vazia")
    if _MONETARIO.search(texto):
        return Validacao("substituida_calculo", [], "valor monetário na resposta")
    citados = " ".join(_base_numeros(trechos[n - 1]) for n in sorted(set(f.citacoes)))
    # Número inteiro, não pedaço: "5" não passa só porque "2025" está no título (20/12/2026).
    presentes = set(_NUMERO.findall(citados))
    ausentes = [x for x in _NUMERO.findall(texto) if x not in presentes]
    if ausentes:
        return Validacao("substituida_calculo", [], "número ausente dos trechos citados")
    return Validacao("respondida", [{"texto": texto, "citacoes": sorted(set(f.citacoes))}])


def validar(saida: SaidaChat, trechos: list[TrechoRecuperado]) -> Validacao:
    if saida.tipo == "sem_base":
        return Validacao("sem_base_modelo", [], "o modelo respondeu sem_base")
    if not saida.frases:
        return Validacao("substituida_citacao", [], "resposta sem frases")
    frases = []
    for f in saida.frases:
        v = validar_frase(f, trechos)
        if v.resultado != "respondida":
            return v
        frases += v.frases
    return Validacao("respondida", frases)


# ---- resposta ------------------------------------------------------------------------------------------------


class PerguntaInvalida(ValueError):
    """Pergunta vazia ou acima do limite de caracteres (mensagem pronta para a tela)."""


class _MesmaConexao:
    """`con_factory` do `ServicoIA` que devolve a conexão da requisição sem fechá-la (a `ia_chamada` entra numa
    transação ou savepoint dela)."""

    def __init__(self, con: psycopg.Connection) -> None:
        self.con = con

    def __call__(self) -> _MesmaConexao:
        return self

    def __enter__(self) -> psycopg.Connection:
        return self.con

    def __exit__(self, *exc: object) -> Literal[False]:
        return False


@dataclass
class Dependencias:
    con: psycopg.Connection
    armazenamento: Any
    relogio: Relogio
    ambiente: str
    cfg: ConfigChatbot
    tarefas: ConfigTarefas
    embedder: Embedder | None
    gerador: Gerador = gerar_extrativo
    # Porta das tabelas de referência para a máscara de nomes (D007-18); None → `criar_fonte(ambiente=...)`.
    fonte: FonteReferencia | None = None
    # Lote 2: servidor de IA real (None = gerador extrativo da demo), `priority` opcional e atraso da demo.
    adaptador: AdaptadorLLM | None = None
    prioridade: int | None = None
    fixo_atraso_ms: int = 0


@dataclass
class RespostaChat:
    pergunta_id: UUID | None
    pergunta: str
    resultado: Resultado
    pedido_calculo: bool
    mensagens_fixas: list[str]
    link_svrs: str | None
    frases: list[dict[str, Any]]
    citacoes: list[dict[str, Any]]
    total_ms: int
    chamadas_ia: int = 0
    mascaras: dict[str, int] = field(default_factory=dict)
    # lote 2: erro da IA (`ia_indisponivel` | `ia_timeout` | `interno`) e cancelamento
    erro_codigo: str | None = None
    cancelada_fase: str | None = None
    cancelada_por: str | None = None
    motivo: str | None = None  # interno (ex.: "IA: ocupada"); não vai para a API

    def para_template(self) -> dict[str, Any]:
        return {
            "resultado": self.resultado,
            "mensagens_fixas": self.mensagens_fixas,
            "link_svrs": self.link_svrs,
            "frases": self.frases,
            "citacoes": self.citacoes,
            "total_ms": self.total_ms,
        }


def _citacao(n: int, t: TrechoRecuperado) -> dict[str, Any]:
    diagnostico = t.origem == "diagnostico"
    return {
        "n": n,
        "origem": t.origem,
        "fonte_nome": t.fonte_nome or ("Diagnóstico aprovado" if diagnostico else "Fonte oficial"),
        "titulo": t.titulo,
        "item_href": t.url,
        "versao_numero": t.versao_numero,
        "versao_hash": t.versao_sha256[: persistencia.HASH_CURTO] if t.versao_sha256 else None,
        "versao_href": persistencia.href_versao(t.documento_item_id, t.documento_versao_id),
        "texto_href": None if diagnostico else persistencia.href_texto(t.item_id, t.extracao_id),
        "vigente": True,  # só a versão vigente é buscável (D007-21; visão `chatbot.trecho_buscavel`)
        "capturado_em": t.capturado_em,
        "pagina": t.pagina,
        "trecho": t.texto,
        "rotulo": persistencia.rotulo_diagnostico(t.aprovado_por, t.aprovado_em) if diagnostico else None,
    }


# Texto externo (norma, diagnóstico, título, pergunta) não pode se passar por estrutura do prompt: linha que começa
# como marcador de trecho, de seção ou de campo ganha um prefixo, e a tag de trecho perde o "<".
_LINHA_ESTRUTURA = re.compile(r"^(\s*)(?=\[\d+\]|#{2,}|pergunta\s*:|trechos\s*:)", re.IGNORECASE | re.MULTILINE)
_TAG_TRECHO = re.compile(r"<(\s*/?\s*trecho)", re.IGNORECASE)
_ESPACOS_CAB = re.compile(r"\s+")


def neutralizar(texto: str) -> str:
    """Neutraliza no texto externo o que imitaria a estrutura do prompt (prompt injection)."""
    return _LINHA_ESTRUTURA.sub(r"\1(texto) ", _TAG_TRECHO.sub(r"‹\1", texto))


def _cabecalho(texto: str) -> str:
    """Cabeçalho do trecho numa linha só, sem tags."""
    return _ESPACOS_CAB.sub(" ", texto.replace("<", "‹").replace(">", "›")).strip()


_LETRAS_NONCE = string.ascii_letters


def novo_nonce() -> str:
    """Só letras (`N` + 20): sem dígitos, nunca parece CPF/CNPJ (nem o alfanumérico) para a guarda de privacidade."""
    return "N" + "".join(secrets.choice(_LETRAS_NONCE) for _ in range(20))


def rotulo_prompt_diagnostico(aprovado_em: Any) -> str:
    """Cabeçalho do diagnóstico no prompt: sem o nome de quem aprovou (a tela mostra o nome; o LLM não precisa)."""
    quando = f" em {ntempo.para_local(aprovado_em):%d/%m/%Y}" if aprovado_em else ""
    return f"Diagnóstico aprovado{quando}"


def _trechos_prompt(trechos: list[TrechoRecuperado], nonce: str) -> str:
    """Cada trecho entre `<trecho n=".." nonce="..">` e `</trecho nonce="..">`, com o nonce desta chamada; o
    cabeçalho (fonte, versão, rótulo do diagnóstico) fica fora do corpo."""
    blocos = []
    for n, t in enumerate(trechos, start=1):
        if t.origem == "diagnostico":
            cab = [rotulo_prompt_diagnostico(t.aprovado_em), t.titulo]
        else:
            cab = [t.fonte_nome or "Fonte oficial", t.titulo]
            if t.versao_numero:
                cab.append(f"versão {t.versao_numero} (vigente)")
            if t.capturado_em:
                cab.append(f"capturado em {t.capturado_em:%d/%m/%Y}")
            if t.pagina:
                cab.append(f"p. {t.pagina}")
        blocos.append(
            f"[{n}] {_cabecalho(' · '.join(cab))}\n"
            f'<trecho n="{n}" nonce="{nonce}">\n{neutralizar(t.texto)}\n</trecho nonce="{nonce}">'
        )
    return "\n\n".join(blocos)


# ---- preparar (requisição) e processar (thread de geração) ----------------------------------------------------


@dataclass(frozen=True)
class Preparada:
    """Pergunta já validada e mascarada: só a versão mascarada segue (busca, prompt, gravação, tela)."""

    texto: str
    mascaras: dict[str, int]
    mascarada: bool
    chegada: float  # time.monotonic() da chegada (base das métricas)
    # nomes de clientes e fornecedores (D007-18), para mascarar também os trechos de norma antes do prompt
    catalogo: privacidade.Catalogo | None = field(default=None, compare=False, repr=False)


def preparar(dep: Dependencias, pergunta: str, *, chegada: float | None = None) -> Preparada:
    t0 = time.monotonic() if chegada is None else chegada
    cfg = dep.cfg
    bruta = (pergunta or "").strip()
    if not bruta:
        raise PerguntaInvalida("Escreva a pergunta.")
    if len(bruta) > cfg.pergunta.max_caracteres:
        raise PerguntaInvalida(f"A pergunta tem {len(bruta)} caracteres; o limite é {cfg.pergunta.max_caracteres}.")
    # D007-08/D007-18: máscara antes de qualquer uso. FonteIndisponivel sobe daqui, antes de gravar qualquer coisa.
    fonte = dep.fonte if dep.fonte is not None else criar_fonte(ambiente=dep.ambiente)
    catalogo = privacidade.catalogo(dep.con, fonte, cfg.privacidade, ambiente=dep.ambiente)
    m = privacidade.mascarar_pergunta(bruta, catalogo, cfg.privacidade)
    return Preparada(m.texto, m.mascaras, m.mascarada, t0, catalogo)


class Controle:
    """Cancelamento de uma pergunta em processamento, de outra thread (CA007-09).

    `cancelar` vale até a resposta ser dada por pronta (`finalizar`); na geração, fecha a conexão com o LLM. A fase
    (`busca` ou `geracao`) vai para o registro."""

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._fluxo: Any = None
        self.fase: Literal["busca", "geracao"] = "busca"
        self.cancelada_por: str | None = None
        self.resultado: str | None = None

    @property
    def cancelado(self) -> bool:
        return self.cancelada_por is not None

    def cancelar(self, por: str) -> bool:
        """False se a resposta já estava pronta (não dá mais para cancelar)."""
        with self._trava:
            if self.resultado is not None:
                return False
            if self.cancelada_por is None:
                self.cancelada_por = por
            fluxo = self._fluxo
        if fluxo is not None:
            fluxo.cancelar()
        return True

    def vincular(self, fluxo: Any) -> None:
        with self._trava:
            self._fluxo = fluxo
            self.fase = "geracao"
            cancelado = self.cancelado
        if cancelado:
            fluxo.cancelar()

    def travar(self) -> bool:
        """Geração terminou: a partir daqui não cancela mais (o que validar vale). False se já foi cancelada."""
        with self._trava:
            if self.cancelado:
                return False
            if self.resultado is None:
                self.resultado = "gerada"
            return True

    def finalizar(self, resultado: str) -> bool:
        """Dá a resposta por pronta; False se já foi cancelada (então o registro é de cancelamento)."""
        with self._trava:
            if self.cancelado:
                return False
            self.resultado = resultado
            return True


@dataclass
class Tempos:
    """Métricas de referência (D007-10; nenhuma bloqueia). Medidas desde `Preparada.chegada`."""

    recebida_ms: int | None = None
    espera_fila_ms: int | None = None
    fila_posicao_inicial: int | None = None
    documentos_ms: int | None = None
    primeira_frase_ms: int | None = None
    geracao_ms: int | None = None


Emitir = Callable[[str, dict[str, Any]], None]


def _sem_evento(_nome: str, _dados: dict[str, Any]) -> None:
    return None


def _ms(desde: float) -> int:
    return max(0, int((time.monotonic() - desde) * 1000))


def responder(dep: Dependencias, pergunta: str, autor: persistencia.Autor) -> RespostaChat:
    """Síncrono, sem fila (semente da demo e testes)."""
    return processar(dep, preparar(dep, pergunta), autor)


def processar(
    dep: Dependencias,
    prep: Preparada,
    autor: persistencia.Autor,
    *,
    emitir: Emitir = _sem_evento,
    controle: Controle | None = None,
    pergunta_id: UUID | None = None,
    tempos: Tempos | None = None,
) -> RespostaChat:
    cfg = dep.cfg
    m = cfg.mensagens
    controle = controle or Controle()
    tempos = tempos or Tempos()
    texto = prep.texto
    aviso_privacidade = [m.privacidade] if prep.mascarada else []
    intento = intencao.reconhecer(texto, cfg)

    fixas: list[str] = []
    frases: list[dict[str, Any]] = []
    trechos: list[TrechoRecuperado] = []
    link_svrs = None
    motivo = None
    saida_ia: dict[str, Any] = {}
    chamadas = 0
    citados: set[int] = set()
    erro_codigo = None
    geracao_id = embeddings.geracao(dep.con, dep.embedder, cfg.fatiador.versao) if dep.embedder else None

    if intento.tabelas_svrs:
        resultado: Resultado = "tabela_svrs"
        fixas = [m.tabelas_svrs]
        link_svrs = cfg.tabelas_svrs.link
    else:
        lex, trechos = cbusca.buscar(dep.con, intento.texto_busca, cfg, dep.embedder)
        tempos.documentos_ms = _ms(prep.chegada)
        emitir("documentos", {"citacoes": [_citacao(n, t) for n, t in enumerate(trechos, start=1)]})
        if controle.cancelado:
            resultado = "cancelada"
        elif not trechos:
            resultado = "sem_base_limiar"
            fixas = [m.sem_base]
            if intento.pedido_calculo:
                fixas.insert(0, m.calculo_sem_regras)
        else:
            resultado, frases, motivo, saida_ia, erro_codigo = _gerar(
                dep, texto, intento, trechos, lex, emitir=emitir, controle=controle, tempos=tempos, prep=prep
            )
            chamadas = 1
            if resultado == "respondida":
                citados = {n for f in frases for n in f["citacoes"]}
                if intento.pedido_calculo:
                    fixas = [m.calculo]
            elif resultado == "substituida_calculo":
                fixas = [m.calculo_sem_regras, m.sem_base]
            elif resultado == "erro":
                fixas = [_mensagem_erro(m, erro_codigo, motivo)]
            elif resultado != "cancelada":
                fixas = [m.sem_base]
                if intento.pedido_calculo:
                    fixas.insert(0, m.calculo_sem_regras)
    if resultado != "cancelada" and not controle.finalizar(resultado):
        resultado = "cancelada"  # cancelada depois da geração, antes de gravar
    if resultado == "cancelada":
        fixas, frases, link_svrs, citados = [m.cancelada], [], None, set()
    else:
        fixas += aviso_privacidade

    total_ms = _ms(prep.chegada)
    registro = persistencia.Registro(
        autor=autor,
        texto=texto,
        mascaras=prep.mascaras,
        resultado=resultado,
        pedido_calculo=intento.pedido_calculo,
        mensagens_fixas=fixas,
        frases=frases,
        link_svrs=link_svrs,
        motivo_substituicao=motivo,
        ia_chamada_id=saida_ia.get("ia_chamada_id"),
        geracao_id=geracao_id,
        adaptador=saida_ia.get("adaptador"),
        modelo=saida_ia.get("modelo"),
        prompt_versao=saida_ia.get("prompt_versao"),
        schema_versao=saida_ia.get("schema_versao"),
        config_sha256=cfg.sha256,
        total_ms=total_ms,
        criado_em=dep.relogio.agora(),
        recuperados=[
            persistencia.Recuperado(n, t.trecho_id, t.cobertura, t.similaridade, t.rank_texto, t.rank_vetor, t.rrf,
                                    n in citados)
            for n, t in enumerate(trechos, start=1)
        ],
        pergunta_id=pergunta_id,
        cancelada_fase=controle.fase if resultado == "cancelada" else None,
        cancelada_por=controle.cancelada_por if resultado == "cancelada" else None,
        modelo_revisao=saida_ia.get("modelo_revisao"),
        **vars(tempos),
    )  # fmt: skip
    pergunta_id = persistencia.gravar(dep.con, registro)
    log.info(
        "pergunta ao chatbot respondida",
        extra={"resultado": resultado, "recuperados": len(trechos), "chamadas_ia": chamadas, "total_ms": total_ms,
               "documentos_ms": tempos.documentos_ms, "primeira_frase_ms": tempos.primeira_frase_ms,
               "geracao_ms": tempos.geracao_ms, "espera_fila_ms": tempos.espera_fila_ms},
    )  # fmt: skip
    return RespostaChat(
        pergunta_id=pergunta_id,
        pergunta=texto,
        resultado=resultado,
        pedido_calculo=intento.pedido_calculo,
        mensagens_fixas=fixas,
        link_svrs=link_svrs,
        frases=frases,
        citacoes=[_citacao(n, t) for n, t in enumerate(trechos, start=1)],
        total_ms=total_ms,
        chamadas_ia=chamadas,
        mascaras=prep.mascaras,
        erro_codigo=erro_codigo,
        cancelada_fase=registro.cancelada_fase,
        cancelada_por=registro.cancelada_por,
        motivo=motivo,
    )


MOTIVO_OCUPADA = "IA: ocupada"
MOTIVO_CREDENCIAL = "IA: credencial recusada"


def _mensagem_erro(m: Any, codigo: str | None, motivo: str | None) -> str:
    if codigo == "ia_timeout":
        return m.ia_timeout
    if motivo == MOTIVO_OCUPADA:
        return m.ia_ocupada
    if motivo == MOTIVO_CREDENCIAL:
        return m.ia_recusada
    if codigo == "ia_indisponivel":
        return m.ia_indisponivel
    return m.erro


def registrar_sem_processar(
    con: psycopg.Connection,
    cfg: ConfigChatbot,
    relogio: Relogio,
    prep: Preparada,
    autor: persistencia.Autor,
    resultado: Literal["recusada_fila_cheia", "recusada_em_andamento", "cancelada", "erro"],
    *,
    pergunta_id: UUID | None = None,
    cancelada_por: str | None = None,
    tempos: Tempos | None = None,
    motivo: str | None = None,
) -> UUID:
    """Registro de pergunta que não chegou a ser processada: recusada na admissão (CA007-11/12), cancelada enquanto
    aguardava na fila (CA007-13, fase `fila`) ou que falhou por erro interno (`erro`: a pergunta nunca some da
    auditoria)."""
    m = cfg.mensagens
    fixa = {"recusada_fila_cheia": cfg.mensagem_fila_cheia, "recusada_em_andamento": m.em_andamento,
            "cancelada": m.cancelada, "erro": m.erro}  # fmt: skip
    tempos = tempos or Tempos()
    total_ms = _ms(prep.chegada)
    registro = persistencia.Registro(
        autor=autor,
        texto=prep.texto,
        mascaras=prep.mascaras,
        resultado=resultado,
        pedido_calculo=intencao.reconhecer(prep.texto, cfg).pedido_calculo,
        mensagens_fixas=[fixa[resultado]],
        frases=[],
        link_svrs=None,
        motivo_substituicao=motivo,
        ia_chamada_id=None,
        geracao_id=None,
        adaptador=None,
        modelo=None,
        prompt_versao=None,
        schema_versao=None,
        config_sha256=cfg.sha256,
        total_ms=total_ms,
        criado_em=relogio.agora(),
        pergunta_id=pergunta_id,
        cancelada_fase="fila" if resultado == "cancelada" else None,
        cancelada_por=cancelada_por if resultado == "cancelada" else None,
        **vars(tempos),
    )
    novo_id = persistencia.gravar(con, registro)
    log.info("pergunta ao chatbot não processada", extra={"resultado": resultado, "total_ms": total_ms})
    return novo_id


def _gerar(
    dep: Dependencias,
    texto: str,
    intento: intencao.Intencao,
    trechos: list[TrechoRecuperado],
    lex: list[str],
    *,
    emitir: Emitir,
    controle: Controle,
    tempos: Tempos,
    prep: Preparada,
) -> tuple[Resultado, list[dict[str, Any]], str | None, dict[str, Any], str | None]:
    """Uma chamada em streaming ao `ServicoIA` (um serviço por pergunta) + validação por frase e completa.
    Devolve (resultado, frases, motivo, info da chamada, código de erro da IA)."""
    from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
    from painel.nucleo.ia.servico import ServicoIA

    m = dep.cfg.mensagens
    adaptador = dep.adaptador
    if adaptador is None:
        try:
            adaptador = AdaptadorFixo(ambiente=dep.ambiente, respostas=[dep.gerador(trechos, lex)],
                                      atraso_ms=dep.fixo_atraso_ms)  # fmt: skip
        except ConfiguracaoInvalida as erro:
            log.error("chatbot sem gerador de resposta", extra={"erro": str(erro)})
            return "erro", [], "gerador indisponível neste ambiente", {}, "interno"
    servico = ServicoIA(adaptador, _MesmaConexao(dep.con), dep.armazenamento, dep.relogio, dep.tarefas,
                        GuardaPrivacidade())  # fmt: skip
    # D007-18: nomes de clientes e fornecedores também saem dos trechos de norma antes do prompt (os de diagnóstico
    # já são indexados mascarados). A validação usa os mesmos textos que o LLM viu; a tela cita o original.
    trechos = _mascarar_normas(dep, prep, trechos)
    fluxo = servico.executar_stream(
        TAREFA,
        texto_norma={"trechos": _trechos_prompt(trechos, novo_nonce()), "pergunta": neutralizar(texto)},
        contexto={"instrucao_calculo": INSTRUCAO_CALCULO if intento.pedido_calculo else ""},
        Modelo=SaidaChat,
        especializar=especializar(len(trechos)),
        prioridade=dep.prioridade,
    )
    controle.vincular(fluxo)
    info: dict[str, Any] = {"adaptador": adaptador.nome, "modelo_revisao": getattr(adaptador, "revisao", None)}
    emitir("gerando", {})
    leitor = fluxo_json.LeitorFrases()
    mostradas = 0
    invalida = False
    t_ger = time.monotonic()
    try:
        for pedaco in fluxo.pedacos():
            for obj in leitor.alimentar(pedaco):
                # schema v2: `tipo` vem depois das frases, então quase sempre chega aqui como None; um `sem_base`
                # dado depois de frases já mostradas é tratado no fim (`validar` → evento `substituir`)
                if invalida or leitor.tipo == "sem_base":
                    continue
                v = _frase_do_fluxo(obj, trechos)
                if v is None:
                    invalida = True  # no fim, a validação completa decide; nenhuma frase a mais é mostrada
                    continue
                if tempos.primeira_frase_ms is None:
                    tempos.primeira_frase_ms = _ms(prep.chegada)
                emitir("frase", {"i": mostradas, "texto": v["texto"], "citacoes": v["citacoes"]})
                mostradas += 1
        tempos.geracao_ms = _ms(t_ger)
        if not controle.travar():
            # cancelada entre o fim dos pedaços e a validação: cancelada no registro e na chamada de IA
            fluxo.descartar()
            info["ia_chamada_id"] = fluxo.ia_chamada_id
            return "cancelada", [], "cancelada", info, None
        s = fluxo.concluir()
    except IACancelada:
        tempos.geracao_ms = _ms(t_ger)
        info["ia_chamada_id"] = fluxo.ia_chamada_id
        return "cancelada", [], "cancelada", info, None
    except FalhaTemporaria as erro:
        tempos.geracao_ms = _ms(t_ger)
        info["ia_chamada_id"] = getattr(erro, "ia_chamada_id", None)
        if erro.causa == "saida_invalida":
            if mostradas:
                emitir("substituir", {"resultado": "sem_base_modelo", "mensagens_fixas": [m.sem_base]})
            return "sem_base_modelo", [], "saída fora do schema", info, None
        ocupada = isinstance(erro.__cause__, IAOcupada)
        codigo = "ia_timeout" if erro.causa == "timeout" else "ia_indisponivel"
        log.warning("IA do chatbot falhou", extra={"causa": erro.causa, "ocupada": ocupada})
        return "erro", [], MOTIVO_OCUPADA if ocupada else f"IA: {erro.causa}", info, codigo
    except IAErro as erro:
        # HTTP de erro do servidor (400/401/404/500/502) ou `error` no streaming: só status e tipo, nunca o corpo
        tempos.geracao_ms = _ms(t_ger)
        info["ia_chamada_id"] = fluxo.ia_chamada_id
        credencial = erro.status in (401, 403)
        log.error(
            "servidor de IA do chatbot respondeu erro", extra={"status": erro.status, "tipo": type(erro).__name__}
        )
        return "erro", [], MOTIVO_CREDENCIAL if credencial else "IA: erro", info, "ia_indisponivel"
    info |= {
        "ia_chamada_id": s.ia_chamada_id,
        "adaptador": s.adaptador,
        "modelo": s.modelo,
        "prompt_versao": s.prompt_versao,
        "schema_versao": s.schema_versao,
    }
    v = validar(s.dados, trechos)
    if v.resultado != "respondida" and mostradas:
        fixas = [m.calculo_sem_regras, m.sem_base] if v.resultado == "substituida_calculo" else [m.sem_base]
        emitir("substituir", {"resultado": v.resultado, "mensagens_fixas": fixas})
    return v.resultado, v.frases, v.motivo, info, None


def _mascarar_normas(dep: Dependencias, prep: Preparada, trechos: list[TrechoRecuperado]) -> list[TrechoRecuperado]:
    if not any(t.origem != "diagnostico" for t in trechos):
        return trechos
    catalogo = prep.catalogo
    if catalogo is None:
        fonte = dep.fonte if dep.fonte is not None else criar_fonte(ambiente=dep.ambiente)
        catalogo = privacidade.catalogo(dep.con, fonte, dep.cfg.privacidade, ambiente=dep.ambiente)
    saida = []
    for t in trechos:
        if t.origem != "diagnostico":
            texto = privacidade.mascarar_pergunta(t.texto, catalogo, dep.cfg.privacidade).texto
            if texto != t.texto:
                t = dataclasses.replace(t, texto=texto)
        saida.append(t)
    return saida


def _frase_do_fluxo(obj: dict[str, Any] | None, trechos: list[TrechoRecuperado]) -> dict[str, Any] | None:
    """Frase lida no meio do streaming, já validada (forma pelo pydantic + `validar_frase`); None = inválida."""
    if obj is None:
        return None
    try:
        f = FraseChat.model_validate(obj)
    except ValidationError:
        return None
    v = validar_frase(f, trechos)
    return v.frases[0] if v.resultado == "respondida" else None
