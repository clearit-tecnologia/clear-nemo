"""Atendimento interativo do chatbot: fila em memória, geração em thread própria, streaming e cancelamento
(spec 007 §5.3; D007-09; CA007-07, 09, 11, 12, 13).

- Uma resposta gerada por vez (`fila.simultaneas`, padrão 1, D007-09), até `fila.max_aguardando` (5) perguntas
  aguardando e no máximo uma por usuária, aguardando ou em geração. Mesmos limites para os dois perfis (D007-01).
  PRESUMIDO(fis-d007-09-ativa): "uma por usuária" conta a pergunta aguardando e a em geração.
  PRESUMIDO(fis-d007-09-posicao): posição 1 = a próxima a ser gerada; a em geração não conta (posição 0).
- Recusa (fila cheia, pergunta em andamento) é gravada na hora (`recusada_fila_cheia`, `recusada_em_andamento`), até
  `fila.max_recusas_gravadas_por_minuto` por usuária; acima disso, recusa sem gravar (só log com a contagem). "Pergunta
  em andamento" é conferida antes de preparar (sem consultar a lista de clientes e fornecedores); nesse caso o texto
  da pergunta não é gravado (sem a máscara de nomes, não pode ser), só um marcador.
- Cada pergunta admitida vira um `Bilhete` com a sua fila de eventos (thread-safe); a web lê e transforma em SSE.
  Eventos: `fila`, `documentos`, `gerando`, `frase`, `substituir` e um terminal (`fim`, `cancelada` ou `erro`).
- Cancelar na fila: sai na hora, grava `cancelada` (fase `fila`) e as demais recebem a nova posição (CA007-13).
  Cancelar na geração: `Controle.cancelar` fecha a conexão com o LLM; a thread grava `cancelada` (fase `busca` ou
  `geracao`). Depois que a resposta está pronta para gravar, não cancela mais (409 na web).
- A fila vive no processo web (1 worker uvicorn; `painel web executar` sobe só 1). Reiniciar perde a fila: o
  encerramento (`encerrar`, no `lifespan`) cancela as perguntas pendentes, com registro (`por = encerramento`).
- Monitor de saúde da IA a cada `PAINEL_CHAT_LLM_SAUDE_INTERVALO_S` (só com servidor real), sem contatar o servidor
  na subida do processo; o resultado aparece em `GET /api/chat/estado` (429 do gateway = ocupado, não indisponível).
- Rede de segurança: se o processamento falhar por erro interno, a pergunta é gravada como `erro` (nunca some da
  auditoria).
- Threads: `simultaneas` geradoras + 1 monitor, iniciadas sob demanda (ou no `lifespan`), encerradas e aguardadas
  em `encerrar` (daemon como última garantia). Cada pergunta usa uma conexão própria com o banco.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
import weakref
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from painel.chatbot import ConfigChatbot, Fila, persistencia, resposta, servidor_ia
from painel.chatbot.servidor_ia import ConfigChatLLM
from painel.nucleo import banco
from painel.nucleo.ia.adaptador import AdaptadorLLM
from painel.nucleo.ia.configuracao import ConfigTarefas
from painel.nucleo.tempo import Relogio

log = logging.getLogger(__name__)

TERMINAIS = frozenset({"fim", "cancelada", "erro"})
# Recusa conferida antes de preparar: sem a máscara de nomes, o texto da pergunta não pode ser gravado.
TEXTO_NAO_REGISTRADO = "[texto não registrado: havia outra pergunta em andamento]"
# Serviços vivos no processo (para encerrar todos, ex.: entre testes; em produção há um só).
SERVICOS: weakref.WeakSet[ServicoChat] = weakref.WeakSet()
AMBIENTES_DEMO = servidor_ia.AMBIENTES_DEMO
CanceladaPor = Literal["usuaria", "desconexao", "encerramento"]


class Recusada(Exception):
    """Pergunta recusada na admissão. `codigo`: `fila_cheia` | `pergunta_em_andamento`. `pergunta_id`: o registro
    gravado (None = acima do limite de recusas gravadas por minuto)."""

    def __init__(
        self, codigo: str, mensagem: str, pergunta_id: uuid.UUID | None, em_andamento_id: uuid.UUID | None = None
    ):
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem
        self.pergunta_id = pergunta_id
        self.em_andamento_id = em_andamento_id


class Encerrando(Exception):
    """O processo está encerrando: nenhuma pergunta nova é aceita (a web responde 503)."""


@dataclass(eq=False)
class Bilhete:
    """Pergunta admitida na fila."""

    pergunta_id: uuid.UUID
    ator_id: str
    prep: resposta.Preparada
    autor: persistencia.Autor
    controle: resposta.Controle = field(default_factory=resposta.Controle)
    eventos: queue.Queue = field(default_factory=queue.Queue)
    concluido: threading.Event = field(default_factory=threading.Event)
    estado: Literal["aguardando", "gerando", "terminado"] = "aguardando"
    posicao: int = 0
    posicao_inicial: int = 0
    admitida: float = field(default_factory=time.monotonic)
    final: tuple[str, dict[str, Any]] | None = None
    resposta: resposta.RespostaChat | None = None

    def emitir(self, nome: str, dados: dict[str, Any]) -> None:
        self.eventos.put((nome, dados))

    def terminar(self, nome: str, dados: dict[str, Any]) -> None:
        assert nome in TERMINAIS
        if self.concluido.is_set():
            return
        self.final = (nome, dados)
        self.eventos.put((nome, dados))
        self.concluido.set()


@dataclass(frozen=True)
class Cancelamento:
    situacao: Literal["cancelada", "terminada", "desconhecida"]
    resultado: str | None = None  # `terminada`: o resultado já decidido


class Atendimento:
    """Fila e threads geradoras. `executar(bilhete)` processa e emite o evento terminal; `cancelada_na_fila`
    grava o registro de quem saiu da fila sem ser processada."""

    def __init__(
        self,
        cfg: Fila,
        executar: Callable[[Bilhete], None],
        cancelada_na_fila: Callable[[Bilhete, CanceladaPor], None],
    ) -> None:
        self.cfg = cfg
        self._executar = executar
        self._cancelada_na_fila = cancelada_na_fila
        self._cond = threading.Condition()
        self._espera: deque[Bilhete] = deque()
        self._prontos: deque[Bilhete] = deque()  # despachados para geração, ainda não pegos por uma thread
        self._gerando: dict[uuid.UUID, Bilhete] = {}
        self._ativos: dict[str, Bilhete] = {}  # ator_id → pergunta aguardando ou em geração
        self._threads: list[threading.Thread] = []
        self._encerrando = False

    # ---- admissão ----------------------------------------------------------------------------------------

    def admitir(self, b: Bilhete) -> int:
        """Põe na fila e devolve a posição (0 = já em geração). Recusa: `_Recusa` (`codigo`, pergunta ativa)."""
        with self._cond:
            if self._encerrando:
                raise Encerrando("o chatbot está encerrando")
            ativo = self._ativos.get(b.ator_id)
            if ativo is not None:
                raise _Recusa("pergunta_em_andamento", ativo.pergunta_id)
            if len(self._gerando) < self.cfg.simultaneas:
                self._despachar(b)
            elif len(self._espera) >= self.cfg.max_aguardando:
                raise _Recusa("fila_cheia", None)
            else:
                self._espera.append(b)
                b.posicao = len(self._espera)
                b.emitir("fila", {"posicao": b.posicao})
            b.posicao_inicial = b.posicao
            self._ativos[b.ator_id] = b
            self._iniciar()
            return b.posicao

    def em_andamento(self, ator_id: str) -> uuid.UUID | None:
        """Pergunta da usuária aguardando ou em geração (conferência barata, antes de preparar)."""
        with self._cond:
            ativo = self._ativos.get(ator_id)
            return ativo.pergunta_id if ativo is not None else None

    def _despachar(self, b: Bilhete) -> None:
        b.estado = "gerando"
        b.posicao = 0
        self._gerando[b.pergunta_id] = b
        self._prontos.append(b)
        b.emitir("fila", {"posicao": 0})
        self._cond.notify()

    def _renumerar(self) -> None:
        for i, x in enumerate(self._espera, start=1):
            if x.posicao != i:
                x.posicao = i
                x.emitir("fila", {"posicao": i})

    # ---- threads -----------------------------------------------------------------------------------------

    def iniciar(self) -> None:
        with self._cond:
            self._iniciar()

    def _iniciar(self) -> None:
        if self._threads or self._encerrando:
            return
        for i in range(self.cfg.simultaneas):
            t = threading.Thread(target=self._trabalhar, name=f"chatbot-gerador-{i + 1}", daemon=True)
            t.start()
            self._threads.append(t)

    def _trabalhar(self) -> None:
        while True:
            with self._cond:
                while not self._prontos and not self._encerrando:
                    self._cond.wait()
                if not self._prontos:
                    return
                b = self._prontos.popleft()
            try:
                self._executar(b)
            except Exception:
                log.exception("falha interna ao processar pergunta do chatbot")
            finally:
                if not b.concluido.is_set():
                    b.terminar("erro", {"codigo": "interno", "mensagem": "Erro interno ao processar a pergunta."})
                with self._cond:
                    self._gerando.pop(b.pergunta_id, None)
                    if self._ativos.get(b.ator_id) is b:
                        del self._ativos[b.ator_id]
                    b.estado = "terminado"
                    while self._espera and len(self._gerando) < self.cfg.simultaneas and not self._encerrando:
                        self._despachar(self._espera.popleft())
                    self._renumerar()

    # ---- cancelamento ------------------------------------------------------------------------------------

    def cancelar(self, pergunta_id: uuid.UUID, ator_id: str, por: CanceladaPor) -> Cancelamento:
        with self._cond:
            b = next((x for x in self._espera if x.pergunta_id == pergunta_id and x.ator_id == ator_id), None)
            if b is not None:
                self._espera.remove(b)
                if self._ativos.get(ator_id) is b:
                    del self._ativos[ator_id]
                b.estado = "terminado"
                self._renumerar()
            else:
                g = self._gerando.get(pergunta_id)
                if g is None or g.ator_id != ator_id:
                    return Cancelamento("desconhecida")
        if b is not None:
            self._sair_da_fila(b, por)
            return Cancelamento("cancelada")
        if not g.controle.cancelar(por):
            return Cancelamento("terminada", g.controle.resultado)
        log.info("geração do chatbot cancelada", extra={"por": por, "fase": g.controle.fase})
        return Cancelamento("cancelada")

    def _sair_da_fila(self, b: Bilhete, por: CanceladaPor) -> None:
        try:
            self._cancelada_na_fila(b, por)
        except Exception:
            log.exception("falha ao registrar pergunta cancelada na fila do chatbot")
        b.terminar("cancelada", {"por": por, "fase": "fila"})
        log.info("pergunta do chatbot cancelada na fila", extra={"por": por})

    # ---- estado ------------------------------------------------------------------------------------------

    def estado(self, ator_id: str | None) -> dict[str, Any]:
        with self._cond:
            minha = self._ativos.get(ator_id) if ator_id else None
            return {
                "gerando": bool(self._gerando),
                "aguardando": len(self._espera),
                "limite": self.cfg.max_aguardando,
                "minha": {"pergunta_id": minha.pergunta_id, "posicao": minha.posicao} if minha else None,
            }

    def encerrar(self, espera_s: float = 10.0) -> None:
        """Cancela o que está na fila e em geração (com registro) e espera as threads terminarem."""
        with self._cond:
            self._encerrando = True
            aguardando = list(self._espera)
            self._espera.clear()
            for b in aguardando:
                if self._ativos.get(b.ator_id) is b:
                    del self._ativos[b.ator_id]
                b.estado = "terminado"
            em_geracao = list(self._gerando.values())
            threads = list(self._threads)
            self._cond.notify_all()
        for b in aguardando:
            self._sair_da_fila(b, "encerramento")
        for b in em_geracao:
            b.controle.cancelar("encerramento")
        prazo = time.monotonic() + espera_s
        for t in threads:
            t.join(max(0.0, prazo - time.monotonic()))
            if t.is_alive():
                log.error("thread do chatbot não terminou no encerramento", extra={"thread": t.name})


class _Recusa(Exception):
    def __init__(self, codigo: str, ativo: uuid.UUID | None) -> None:
        super().__init__(codigo)
        self.codigo = codigo
        self.ativo = ativo


# ---- serviço do processo web ------------------------------------------------------------------------------


def criar_adaptador_chat(ambiente: str, cfg: ConfigChatLLM | None = None) -> tuple[AdaptadorLLM | None, ConfigChatLLM]:
    """Adaptador do chatbot (`PAINEL_CHAT_LLM_*`; ver `painel.chatbot.servidor_ia`). None = gerador extrativo."""
    return servidor_ia.criar_adaptador(ambiente, cfg)


@dataclass(eq=False)  # identidade: entra no WeakSet de serviços vivos
class ServicoChat:
    """Tudo o que o chatbot precisa no processo web (um por app, em `app.state.chat`)."""

    ambiente: str
    url_banco: str = field(repr=False)  # pode levar credencial
    relogio: Relogio
    cfg: ConfigChatbot
    tarefas: ConfigTarefas
    embedder: Any
    adaptador: AdaptadorLLM | None
    cfg_llm: ConfigChatLLM
    armazenamento: Any = None
    fonte: Any = None  # porta das tabelas de referência (None = `criar_fonte` do ambiente, no `preparar`)

    def __post_init__(self) -> None:
        self.atendimento = Atendimento(self.cfg.fila, self._executar, self._cancelada_na_fila)
        self._saude: bool | None = None
        self._recusas: dict[str, deque[float]] = {}  # ator_id → instantes das recusas gravadas no último minuto
        self._parar_monitor = threading.Event()
        self._monitor: threading.Thread | None = None
        self._trava = threading.Lock()
        SERVICOS.add(self)

    @property
    def modo_demo(self) -> bool:
        return self.adaptador is None

    def dependencias(self, con: Any) -> resposta.Dependencias:
        return resposta.Dependencias(
            con=con,
            armazenamento=self.armazenamento,
            relogio=self.relogio,
            ambiente=self.ambiente,
            cfg=self.cfg,
            tarefas=self.tarefas,
            embedder=self.embedder,
            fonte=self.fonte,
            adaptador=self.adaptador,
            prioridade=self.cfg_llm.prioridade,
            fixo_atraso_ms=self.cfg_llm.fixo_atraso_ms if self.adaptador is None else 0,
        )

    # ---- ciclo de vida -------------------------------------------------------------------------------------

    def iniciar(self) -> None:
        self.atendimento.iniciar()
        with self._trava:
            if self.adaptador is not None and self._monitor is None and not self._parar_monitor.is_set():
                self._monitor = threading.Thread(target=self._monitorar, name="chatbot-saude-ia", daemon=True)
                self._monitor.start()

    def encerrar(self, espera_s: float = 10.0) -> None:
        self._parar_monitor.set()
        self.atendimento.encerrar(espera_s)
        with self._trava:
            monitor = self._monitor
        if monitor is not None:
            monitor.join(espera_s)
        for recurso in (self.adaptador, self.embedder):
            fechar = getattr(recurso, "fechar", None)
            if callable(fechar):
                fechar()

    def _monitorar(self) -> None:
        intervalo = self.cfg_llm.saude_intervalo_s
        while not self._parar_monitor.is_set():
            assert self.adaptador is not None
            try:
                s = self.adaptador.saude()
            except Exception:
                log.exception("verificação de saúde da IA do chatbot falhou")
                s = None
            ok = bool(s and s.ok)
            if ok != self._saude:
                nivel = logging.INFO if ok else logging.WARNING
                log.log(nivel, "saúde da IA do chatbot", extra={"ok": ok, "motivo": s.motivo if s else "exceção"})
            self._saude = ok
            self._parar_monitor.wait(intervalo)

    def situacao_ia(self) -> Literal["ok", "indisponivel", "demo"]:
        if self.modo_demo:
            return "demo"
        return "indisponivel" if self._saude is False else "ok"

    # ---- perguntas -----------------------------------------------------------------------------------------

    def recusar_se_em_andamento(self, con: Any, autor: persistencia.Autor, chegada: float) -> None:
        """Antes de preparar (sem consultar a lista de clientes e fornecedores): a usuária já tem pergunta em
        andamento → grava a recusa só com um marcador no lugar do texto e levanta `Recusada`."""
        ativo = self.atendimento.em_andamento(autor.ator_id)
        if ativo is None:
            return
        prep = resposta.Preparada(TEXTO_NAO_REGISTRADO, {}, False, chegada)
        self._recusar(con, prep, autor, _Recusa("pergunta_em_andamento", ativo), uuid.uuid4())

    def admitir(self, con: Any, prep: resposta.Preparada, autor: persistencia.Autor) -> Bilhete:
        """Admite na fila; recusa → grava o registro (até o limite por minuto) e levanta `Recusada`."""
        b = Bilhete(pergunta_id=uuid.uuid4(), ator_id=autor.ator_id, prep=prep, autor=autor)
        try:
            self.atendimento.admitir(b)
        except _Recusa as r:
            self._recusar(con, prep, autor, r, b.pergunta_id)
        self.iniciar()
        return b

    def _recusar(
        self, con: Any, prep: resposta.Preparada, autor: persistencia.Autor, r: _Recusa, pergunta_id: uuid.UUID
    ) -> None:
        m = self.cfg.mensagens
        mensagem = self.cfg.mensagem_fila_cheia if r.codigo == "fila_cheia" else m.em_andamento
        gravar, recentes = self._contar_recusa(autor.ator_id)
        if not gravar:
            extra = {"codigo": r.codigo, "recusas_no_minuto": recentes}
            log.warning("recusas do chatbot acima do limite; não gravadas", extra=extra)
            raise Recusada(r.codigo, mensagem, None, r.ativo)
        resultado: Literal["recusada_fila_cheia", "recusada_em_andamento"] = (
            "recusada_fila_cheia" if r.codigo == "fila_cheia" else "recusada_em_andamento"
        )
        tempos = resposta.Tempos(recebida_ms=resposta._ms(prep.chegada))
        pid = resposta.registrar_sem_processar(con, self.cfg, self.relogio, prep, autor, resultado,
                                               pergunta_id=pergunta_id, tempos=tempos)  # fmt: skip
        log.info("pergunta ao chatbot recusada", extra={"codigo": r.codigo})
        raise Recusada(r.codigo, mensagem, pid, r.ativo)

    def _contar_recusa(self, ator_id: str) -> tuple[bool, int]:
        """(grava?, recusas da usuária no último minuto, contando esta)."""
        agora = time.monotonic()
        limite = self.cfg.fila.max_recusas_gravadas_por_minuto
        with self._trava:
            fila = self._recusas.setdefault(ator_id, deque())
            while fila and agora - fila[0] > 60:
                fila.popleft()
            if len(fila) >= limite:
                return False, len(fila) + 1
            fila.append(agora)
            if len(self._recusas) > 10_000:  # não cresce sem limite
                for chave in [k for k, v in self._recusas.items() if not v or agora - v[-1] > 60]:
                    del self._recusas[chave]
            return True, len(fila)

    def cancelar(self, pergunta_id: uuid.UUID, ator_id: str, por: CanceladaPor) -> Cancelamento:
        return self.atendimento.cancelar(pergunta_id, ator_id, por)

    def estado(self, ator_id: str | None) -> dict[str, Any]:
        return {"ia": self.situacao_ia(), "fila": self.atendimento.estado(ator_id)}

    def _tempos(self, b: Bilhete) -> resposta.Tempos:
        agora = time.monotonic()
        return resposta.Tempos(
            recebida_ms=max(0, int((b.admitida - b.prep.chegada) * 1000)),
            espera_fila_ms=max(0, int((agora - b.admitida) * 1000)),
            fila_posicao_inicial=b.posicao_inicial,
        )

    def _executar(self, b: Bilhete) -> None:
        tempos = self._tempos(b)
        try:
            with banco.conectar(self.url_banco, autocommit=True) as con:
                r = resposta.processar(self.dependencias(con), b.prep, b.autor, emitir=b.emitir, controle=b.controle,
                                       pergunta_id=b.pergunta_id, tempos=tempos)  # fmt: skip
        except Exception:
            log.exception("falha interna ao processar pergunta do chatbot")
            self._registrar_erro(b, tempos)
            b.terminar("erro", {"codigo": "interno", "mensagem": self.cfg.mensagens.erro})
            return
        b.resposta = r
        if self.adaptador is not None and r.chamadas_ia and r.motivo != resposta.MOTIVO_OCUPADA:
            # 429 (ocupado) não muda a saúde: o servidor está no ar
            self._saude = r.erro_codigo != "ia_indisponivel"
        if r.resultado == "cancelada":
            b.terminar("cancelada", {"por": r.cancelada_por, "fase": r.cancelada_fase})
        elif r.resultado == "erro":
            mensagem = r.mensagens_fixas[0] if r.mensagens_fixas else self.cfg.mensagens.erro
            b.terminar("erro", {"codigo": r.erro_codigo or "interno", "mensagem": mensagem})
        else:
            b.terminar("fim", {"resultado": r.resultado, "resposta": r, "pergunta_id": r.pergunta_id})

    def _registrar_erro(self, b: Bilhete, tempos: resposta.Tempos) -> None:
        """Rede de segurança: grava a pergunta como `erro` (se o processamento não chegou a gravar)."""
        try:
            with banco.conectar(self.url_banco, autocommit=True) as con:
                ja = con.execute("SELECT 1 FROM chatbot.pergunta WHERE id = %s", (b.pergunta_id,)).fetchone()
                if ja is None:
                    resposta.registrar_sem_processar(con, self.cfg, self.relogio, b.prep, b.autor, "erro",
                                                     pergunta_id=b.pergunta_id, tempos=tempos,
                                                     motivo="erro interno")  # fmt: skip
        except Exception:
            log.exception("falha ao registrar pergunta do chatbot com erro interno")

    def _cancelada_na_fila(self, b: Bilhete, por: CanceladaPor) -> None:
        with banco.conectar(self.url_banco, autocommit=True) as con:
            resposta.registrar_sem_processar(con, self.cfg, self.relogio, b.prep, b.autor, "cancelada",
                                             pergunta_id=b.pergunta_id, cancelada_por=por,
                                             tempos=self._tempos(b))  # fmt: skip
