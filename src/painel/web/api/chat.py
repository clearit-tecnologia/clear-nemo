"""Chatbot (007) na API: perguntas (streaming e síncrona), cancelamento, estado da fila e histórico.

Interface oficial: o React em `/app/chat` (ADR-100); as telas Jinja2 saíram em 18/12/2026 e `/chat` só redireciona
(`painel.web.rotas.chat`). `criar_servico` monta, na subida, o `ServicoChat` (`app.state.chat`: fila, threads,
adaptador de IA e embeddings); configuração inválida não sobe (Princípio 5). Os presumidos da 007 são registrados aqui,
na importação (o `criar_roteador` da API importa este módulo na subida). A pergunta é mascarada (CPF/CNPJ e nomes de
clientes e fornecedores) antes de buscar, gravar e montar o prompt, e a API só devolve a versão mascarada (D007-08,
D007-18). Perguntar exige `USAR_CHATBOT` (D007-01: leitura também usa), com CSRF no cabeçalho. Histórico
(D007-03, D007-12): `USAR_CHATBOT` vê só as próprias perguntas; `escopo=global` exige `VER_AUDITORIA`, senão 403.
`GET /api/chat/perguntas/{id}` relê uma pergunta gravada (com resposta, citações e resultado), só para a dona: 404 para
as demais, inclusive administradoras (a auditoria usa o histórico global).

Fila (D007-09): uma resposta gerada por vez, até 5 aguardando, uma por usuária. Recusa → 429 (`fila_cheia` ou
`pergunta_em_andamento`), com o registro gravado (até `fila.max_recusas_gravadas_por_minuto` por usuária; acima disso,
sem registro e sem `pergunta_id`). "Pergunta em andamento" é conferida antes da máscara (sem consultar a lista de
clientes e fornecedores) e grava só um marcador no lugar do texto.

`POST /api/chat/perguntas/fluxo` responde `text/event-stream` (lido com `fetch` + `ReadableStream`; uma conexão por
pergunta). Eventos (`id:` sequencial, `event:`, `data:` JSON; ver `esquemas.EventosFluxoChat`): `recebida` (sempre o
primeiro), `fila` (a cada mudança de posição; 0 = em geração), `documentos`, `gerando`, `frase` (já validada),
`substituir` e um terminal: `fim`, `cancelada` ou `erro`. Comentário `: ping` a cada `fila.batimento_s`. Fechar a
conexão antes do terminal (inclusive antes do primeiro byte) cancela a pergunta (`por = desconexao`); o processo
encerrando com o fluxo aberto cancela com `por = encerramento`. Cancelar pela tela: `POST .../{id}/cancelar` e
abortar a leitura. A conexão com o banco da requisição é fechada antes de o fluxo começar (o fluxo pode durar
minutos; a geração usa conexão própria).
"""

from __future__ import annotations

import json
import logging
import os
import queue
import time
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

import anyio
import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from painel import chatbot
from painel.acesso.autorizacao import MENSAGEM_PERFIL, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.chatbot import atendimento, embeddings, persistencia, privacidade, resposta
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia.configuracao import carregar_tarefas
from painel.referencia.fontes import FonteIndisponivel
from painel.web import presumidos
from painel.web.api import erros as erros_api
from painel.web.api import esquemas
from painel.web.api.erros import ErroValidacao
from painel.web.banco import conexao

roteador = APIRouter(tags=["chatbot"])
log = logging.getLogger(__name__)

# Falha alta na subida se a configuração estiver inválida (Princípio 5).
_CFG = chatbot.carregar()
_TAREFAS = carregar_tarefas()
if _CFG.tabelas_svrs.presumido:
    # PRESUMIDO(fis-d001-12-svrs): link oficial da consulta de CST/cClassTrib no SVRS
    presumidos.registrar(_CFG.tabelas_svrs.presumido, "Link oficial da consulta de CST e cClassTrib no portal do SVRS")
# PRESUMIDO(fis-d007-25-versao-vigente): só a última versão do documento é buscável; errata não é tratada
presumidos.registrar(
    "fis-d007-25-versao-vigente",
    "O chatbot cita só a última versão de cada documento; versão que traz só as mudanças (errata) não é tratada.",
)
# PRESUMIDO(fis-d007-07-substituicao): substituído só sai da busca quando o substituto é aprovado ou ajustado
presumidos.registrar(
    "fis-d007-07-substituicao",
    "O diagnóstico substituído só sai da base do chatbot quando o novo for aprovado ou ajustado; enquanto o novo "
    "aguarda revisão, ou se for descartado, o anterior continua.",
)
# PRESUMIDO(fis-d007-18-cliente-privado): sem lista de clientes privados, nenhum nome vira "[cliente do setor privado]"
presumidos.registrar(
    privacidade.PRESUMIDO_CLIENTE_PRIVADO,
    "Ainda não há lista de clientes do setor privado; o chatbot só reconhece clientes públicos e fornecedores.",
)
# PRESUMIDO(fis-d007-18-nomes): mínimo de palavras/caracteres e jurisdição não mascarada
presumidos.registrar(
    privacidade.PRESUMIDO_NOMES,
    "O chatbot só mascara nomes com 2 palavras ou 6 caracteres ou mais; jurisdição (ex.: Estado do Amazonas, "
    "Município de Manaus) e termos como UFs, municípios da ZFM e Brasil nunca são mascarados.",
)
if _CFG.privacidade.mascarar_dv_invalido:
    # PRESUMIDO(fis-d007-26-dv): CPF/CNPJ com dígito verificador errado também é mascarado no chatbot
    presumidos.registrar(
        privacidade.PRESUMIDO_DV,
        "O chatbot mascara qualquer número no formato de CPF ou CNPJ, mesmo com dígito verificador errado.",
    )

# PRESUMIDO(fis-d007-prompt-v3): prompt chat_resposta v3 responde se algum trecho trata do assunto, mesmo em parte
presumidos.registrar(
    "fis-d007-prompt-v3",
    "O chatbot responde sempre que algum trecho encontrado tratar do assunto, mesmo que responda só parte da "
    "pergunta, citando apenas o que o trecho diz; a mensagem de sem base fica para quando nenhum trecho trata do "
    "assunto.",
)
# PRESUMIDO(fis-d007-09-ativa): "uma pergunta por usuária" conta a que aguarda e a que está em geração
presumidos.registrar(
    "fis-d007-09-ativa",
    "Cada pessoa pode ter uma pergunta em andamento no chatbot, aguardando na fila ou em geração.",
)
# PRESUMIDO(fis-d007-09-posicao): posição 1 = a próxima; a pergunta em geração não conta
presumidos.registrar(
    "fis-d007-09-posicao",
    "A posição na fila do chatbot começa em 1 (a próxima a ser respondida); a pergunta em geração não conta.",
)
# PRESUMIDO(fis-d007-cancelada-sem-texto): o texto parcial de uma pergunta cancelada não é guardado
presumidos.registrar(
    "fis-d007-cancelada-sem-texto",
    "Pergunta cancelada fica no histórico como cancelada, sem o texto parcial que já tinha aparecido.",
)
# PRESUMIDO(fis-d007-09-em-andamento): recusa por pergunta em andamento tem resultado próprio no histórico
presumidos.registrar(
    "fis-d007-09-em-andamento",
    "Pergunta recusada porque a pessoa já tinha outra em andamento fica no histórico como recusada por pergunta em "
    "andamento (a spec só nomeia a recusa por fila cheia).",
)
if _CFG.busca.similaridade_minima is None:
    # PRESUMIDO(fis-d007-similaridade-minima): sem limiar de cosseno calibrado, o critério de "recuperado" é textual
    presumidos.registrar(
        "fis-d007-similaridade-minima",
        "O limiar de semelhança dos embeddings ainda não foi calibrado com o modelo real; o chatbot só considera "
        "encontrado o trecho que tem as palavras da pergunta.",
    )

ERRO_ARMAZENAMENTO = (
    "O chatbot está indisponível: o armazenamento de arquivos não foi configurado (PAINEL_ARQUIVOS_DIR)."
)
ERRO_ENCERRANDO = "O chatbot está sendo reiniciado. Tente novamente em instantes."
ERRO_FONTE = (
    "O chatbot está indisponível: a lista de clientes e fornecedores não respondeu, e a pergunta não pode ser "
    "mascarada. Nada foi gravado; tente novamente em instantes."
)


def criar_servico(ambiente: str, url_banco: str, relogio: Any, armazenamento: Any) -> atendimento.ServicoChat:
    """`ServicoChat` do processo web (uma vez, na subida, sem contatar o servidor de IA). Falha alta:
    `ConfiguracaoInvalida` (IA, embeddings, fila)."""
    if int(os.environ.get("WEB_CONCURRENCY", "1") or "1") > 1:
        raise ConfiguracaoInvalida("o chatbot mantém a fila em memória: o processo web precisa de 1 worker")
    adaptador, cfg_llm = atendimento.criar_adaptador_chat(ambiente)
    embedder = embeddings.carregar(ambiente=ambiente)
    if adaptador is not None:
        # PRESUMIDO(dir-d007-19-dgx): servidor de IA por configuração (CPU ou GPU, sem mudar código; D007-19)
        presumidos.registrar(
            "dir-d007-19-dgx",
            "O chatbot usa o servidor de IA configurado (PAINEL_CHAT_LLM_*, separado da IA do lote, PAINEL_LLM_*); "
            "GPU ou CPU é só configuração do servidor.",
        )
        if cfg_llm.servidor == "openai":
            # PRESUMIDO(ti-d007-24-servidor): gateway compatível com OpenAI na frente do modelo
            presumidos.registrar(
                "ti-d007-24-servidor",
                "Servidor de IA: gateway compatível com a API OpenAI (LiteLLM + vLLM); 429 = ocupado.",
            )
    if embedder is None and ambiente not in atendimento.AMBIENTES_DEMO:
        # PRESUMIDO(ti-d007-embed-pendente): modelo de embeddings ainda não existe no gateway
        presumidos.registrar(
            embeddings.PRESUMIDO_EMBED_PENDENTE,
            "O modelo de embeddings ainda não existe no servidor de IA; o chatbot busca só pelo texto.",
        )
    if isinstance(embedder, embeddings.EmbedderLocal):
        # PRESUMIDO(ti-d007-embed-geracao): geração identificada por modelo + revisão + dimensão
        presumidos.registrar(
            embeddings.PRESUMIDO_EMBED_GERACAO,
            "Sem o hash dos pesos, a versão dos embeddings é identificada pelo nome do modelo, revisão e dimensão.",
        )
    return atendimento.ServicoChat(
        ambiente=ambiente,
        url_banco=url_banco,
        relogio=relogio,
        cfg=_CFG,
        tarefas=_TAREFAS,
        embedder=embedder,
        adaptador=adaptador,
        cfg_llm=cfg_llm,
        armazenamento=armazenamento,
    )


def dependencias(request: Request, con: psycopg.Connection, armazenamento: Any) -> resposta.Dependencias:
    """Dependências do `preparar`/`processar` numa requisição."""
    dep = request.app.state.chat.dependencias(con)
    dep.armazenamento = armazenamento
    return dep


def autor(ctx: ContextoAcesso) -> persistencia.Autor:
    return persistencia.Autor(
        origem="web", ator_id=ctx.ator_id, ator_nome=ctx.nome, perfil=str(ctx.perfil), sessao_id=ctx.sessao_id
    )


PAGINA_MAXIMA = 999_999
MASCARAS_ZERADAS = dict.fromkeys(esquemas.MascarasPergunta.model_fields, 0)  # histórico antigo: `{}`
POLL_S = 0.05  # leitura da fila de eventos da pergunta (sem ocupar thread do pool)
CABECALHOS_SSE = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}
ERRO_RECUSA = {"model": esquemas.ErroChat, "description": "`fila_cheia` ou `pergunta_em_andamento` (registrada)"}
ERRO_INDISPONIVEL = {
    "model": esquemas.ErroChat,
    "description": "`armazenamento` (arquivos não configurados), `fonte_referencia` (lista de clientes e fornecedores "
    "indisponível; nada é gravado) ou `encerrando`",
}


def _servico(request: Request) -> atendimento.ServicoChat:
    return request.app.state.chat


def _admitir(
    request: Request, con: psycopg.Connection, ctx: ContextoAcesso, pergunta: str
) -> atendimento.Bilhete | JSONResponse:
    """Validação → máscara → admissão na fila. Erro já vira a resposta JSON (422 levanta `ErroValidacao`)."""
    chegada = time.monotonic()
    armazenamento = request.app.state.armazenamento
    if armazenamento is None:
        return erros_api.resposta(503, "armazenamento", ERRO_ARMAZENAMENTO)
    servico = _servico(request)
    try:
        # D007-09: "pergunta em andamento" antes de preparar (sem consultar a lista de clientes e fornecedores)
        servico.recusar_se_em_andamento(con, autor(ctx), chegada)
    except atendimento.Recusada as r:
        return _recusa(r)
    try:
        prep = resposta.preparar(dependencias(request, con, armazenamento), pergunta, chegada=chegada)
    except resposta.PerguntaInvalida as erro:
        raise ErroValidacao({"pergunta": str(erro)}) from None
    except FonteIndisponivel:
        log.error("lista de clientes e fornecedores indisponível; pergunta ao chatbot recusada")
        return erros_api.resposta(503, "fonte_referencia", ERRO_FONTE)
    try:
        return servico.admitir(con, prep, autor(ctx))
    except atendimento.Recusada as r:
        return _recusa(r)
    except atendimento.Encerrando:
        return erros_api.resposta(503, "encerrando", ERRO_ENCERRANDO)


def _recusa(r: atendimento.Recusada) -> JSONResponse:
    extra: dict[str, Any] = {}
    if r.pergunta_id is not None:  # None: acima do limite de recusas gravadas por minuto (nada gravado)
        extra["pergunta_id"] = str(r.pergunta_id)
    if r.em_andamento_id is not None:
        extra["em_andamento_id"] = str(r.em_andamento_id)
    return erros_api.resposta(429, r.codigo, r.mensagem, **extra)


def _resultado(servico: atendimento.ServicoChat, r: resposta.RespostaChat) -> esquemas.ResultadoPergunta:
    return esquemas.ResultadoPergunta(
        pergunta=r.pergunta,
        resposta=esquemas.RespostaChat.model_validate(r.para_template()),
        mascaras=esquemas.MascarasPergunta.model_validate(r.mascaras),
        modo_demo=servico.modo_demo,
        aviso_independente=_CFG.mensagens.independente,
    )


def aguardar(servico: atendimento.ServicoChat, b: atendimento.Bilhete) -> None:
    """Espera síncrona (API síncrona): sem cancelamento pela tela; só um limite largo."""
    t = servico.tarefas.tarefa(resposta.TAREFA)
    limite = t.timeout_s * (servico.cfg.fila.max_aguardando + servico.cfg.fila.simultaneas) + 60
    if not b.concluido.wait(limite):
        servico.cancelar(b.pergunta_id, b.ator_id, "desconexao")
        b.concluido.wait(30)


@roteador.post(
    "/chat/perguntas",
    response_model=esquemas.ResultadoPergunta,
    responses={429: ERRO_RECUSA, 503: ERRO_INDISPONIVEL},
)
def perguntar(
    request: Request,
    corpo: Annotated[esquemas.Pergunta, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Any:
    """Síncrona (compatível): passa pela mesma fila e espera a resposta, sem streaming nem cancelamento."""
    b = _admitir(request, con, ctx, corpo.pergunta)
    if isinstance(b, JSONResponse):
        return b
    servico = _servico(request)
    aguardar(servico, b)
    if b.resposta is None:
        raise HTTPException(500)
    return _resultado(servico, b.resposta)


def _sse(nome: str, dados: Any, seq: int) -> str:
    return f"id: {seq}\nevent: {nome}\ndata: {json.dumps(dados, ensure_ascii=False, separators=(',', ':'))}\n\n"


def _dados(servico: atendimento.ServicoChat, nome: str, dados: dict[str, Any]) -> dict[str, Any]:
    """Payload de evento → JSON do contrato (`esquemas.Evento*`)."""
    if nome == "documentos":
        return esquemas.EventoDocumentos(citacoes=dados["citacoes"]).model_dump(mode="json")
    if nome == "fim":
        return esquemas.EventoFim(
            resultado=dados["resultado"],
            resposta=esquemas.RespostaChat.model_validate(dados["resposta"].para_template()),
            pergunta_id=dados["pergunta_id"],
        ).model_dump(mode="json")
    return dados


async def _fluxo(request: Request, servico: atendimento.ServicoChat, b: atendimento.Bilhete) -> AsyncIterator[str]:
    seq = 1
    recebida = esquemas.EventoRecebida(
        pergunta_id=b.pergunta_id,
        pergunta=b.prep.texto,
        mascaras=esquemas.MascarasPergunta.model_validate(b.prep.mascaras),
        aviso_independente=servico.cfg.mensagens.independente,
        aviso_apos_s=servico.cfg.fila.aviso_apos_s,
        modo_demo=servico.modo_demo,
    )
    if await request.is_disconnected():
        return  # fechou antes do primeiro byte: `RespostaFluxo` cancela
    yield _sse("recebida", recebida.model_dump(mode="json"), seq)
    ultimo = time.monotonic()
    while True:
        try:
            nome, dados = b.eventos.get_nowait()
        except queue.Empty:
            if await request.is_disconnected():
                return
            if time.monotonic() - ultimo >= servico.cfg.fila.batimento_s:
                ultimo = time.monotonic()
                yield ": ping\n\n"
            await anyio.sleep(POLL_S)
            continue
        seq += 1
        yield _sse(nome, _dados(servico, nome, dados), seq)
        ultimo = time.monotonic()
        if nome in atendimento.TERMINAIS:
            return


class RespostaFluxo(StreamingResponse):
    """`StreamingResponse` que garante o cancelamento da pergunta quando o fluxo acaba sem o evento terminal: conexão
    fechada (antes ou depois do primeiro byte, inclusive falha ao enviar) → `desconexao`; tarefa cancelada pelo
    servidor (encerramento do uvicorn com o fluxo aberto) → `encerramento`."""

    def __init__(self, servico: atendimento.ServicoChat, b: atendimento.Bilhete, conteudo: Any, **kw: Any) -> None:
        super().__init__(conteudo, **kw)
        self._servico = servico
        self._bilhete = b

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        por: atendimento.CanceladaPor = "desconexao"
        try:
            await super().__call__(scope, receive, send)
        except anyio.get_cancelled_exc_class():
            por = "encerramento"
            raise
        finally:
            b = self._bilhete
            if not b.concluido.is_set():
                with anyio.CancelScope(shield=True):
                    await anyio.to_thread.run_sync(self._servico.cancelar, b.pergunta_id, b.ator_id, por)


@roteador.post(
    "/chat/perguntas/fluxo",
    response_class=StreamingResponse,
    responses={
        200: {
            "model": esquemas.EventosFluxoChat,
            "description": "`text/event-stream`: eventos `recebida`, `fila`, `documentos`, `gerando`, `frase`, "
            "`substituir` e um terminal (`fim`, `cancelada`, `erro`). O JSON de cada evento é o campo de mesmo nome "
            "de `EventosFluxoChat`.",
            # o esquema do `model` vai para cá na exportação do contrato (`contrato.gerar`)
            "content": {"text/event-stream": {}},
        },
        429: ERRO_RECUSA,
        503: ERRO_INDISPONIVEL,
    },
)
def perguntar_fluxo(
    request: Request,
    corpo: Annotated[esquemas.Pergunta, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    b = _admitir(request, con, ctx, corpo.pergunta)
    if isinstance(b, JSONResponse):
        return b
    # O fluxo pode durar minutos: a conexão da requisição (a mesma do `exige`, em cache) é fechada já. Não basta
    # `Depends(conexao, scope="function")`: o escopo não chega às dependências do `exige` (verificado no FastAPI
    # 0.165), que seguraria outra conexão até o fim do fluxo. O `finally` do `conexao` fecha de novo (sem efeito).
    con.close()
    servico = _servico(request)
    return RespostaFluxo(servico, b, _fluxo(request, servico, b), media_type="text/event-stream",
                         headers=CABECALHOS_SSE)  # fmt: skip


@roteador.post(
    "/chat/perguntas/{pergunta_id}/cancelar",
    response_model=esquemas.PerguntaCancelada,
    responses={
        404: {"model": esquemas.Erro, "description": "Pergunta inexistente ou de outra pessoa"},
        409: {"model": esquemas.ErroCancelamento, "description": "`ja_terminou`: a resposta já estava pronta"},
    },
)
def cancelar(
    request: Request,
    pergunta_id: Annotated[uuid.UUID, Path()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Any:
    c = _servico(request).cancelar(pergunta_id, ctx.ator_id, "usuaria")
    if c.situacao == "cancelada":
        return esquemas.PerguntaCancelada(estado="cancelada")
    resultado = c.resultado if c.resultado != "gerada" else None  # "gerada": validando, sem resultado ainda
    if c.situacao == "desconhecida":
        linha = con.execute(
            """SELECT r.resultado FROM chatbot.pergunta p LEFT JOIN chatbot.resposta r ON r.pergunta_id = p.id
                WHERE p.id = %s AND p.ator_id = %s""",
            (pergunta_id, ctx.ator_id),
        ).fetchone()
        if linha is None:
            raise HTTPException(404)
        resultado = linha["resultado"]
    return erros_api.resposta(409, "ja_terminou", "A pergunta já tinha terminado; nada foi cancelado.",
                              estado=resultado)  # fmt: skip


@roteador.get(
    "/chat/perguntas/{pergunta_id}",
    response_model=esquemas.PerguntaGravada,
    responses={404: {"model": esquemas.Erro, "description": "Pergunta inexistente, sem resposta ou de outra pessoa"}},
)
def pergunta_gravada(
    request: Request,
    pergunta_id: Annotated[str, Path(description="UUID da pergunta; o que não é UUID é 404")],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.PerguntaGravada:
    """Só a dona: de outra pessoa (inclusive para administradoras) é 404, sem revelar que existe."""
    try:
        pid = uuid.UUID(pergunta_id)
    except ValueError:
        raise HTTPException(404) from None
    r = persistencia.carregar_resposta(con, pid, ctx.ator_id)
    if r is None:
        raise HTTPException(404)
    return esquemas.PerguntaGravada(
        pergunta_id=r["pergunta_id"],
        pergunta=r["pergunta"],
        resposta=esquemas.RespostaChat.model_validate(r),
        mascaras=esquemas.MascarasPergunta.model_validate(MASCARAS_ZERADAS | r["mascaras"]),
        modo_demo=_servico(request).modo_demo,
        aviso_independente=_CFG.mensagens.independente,
    )


@roteador.get("/chat/estado", response_model=esquemas.EstadoChat)
def estado(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))],
) -> esquemas.EstadoChat:
    e = _servico(request).estado(ctx.ator_id)
    fila = e["fila"]
    return esquemas.EstadoChat(
        ia=e["ia"],
        fila=esquemas.FilaChatEstado(gerando=fila["gerando"], aguardando=fila["aguardando"], limite=fila["limite"]),
        minha=fila["minha"],
    )


@roteador.get(
    "/chat/historico",
    response_model=esquemas.HistoricoChat,
    responses={403: {"model": esquemas.Erro, "description": "`escopo=global` sem perfil de administradora"}},
)
def historico(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    pagina: Annotated[int, Query(ge=1, le=PAGINA_MAXIMA)] = 1,
    escopo: Annotated[Literal["proprio", "global"], Query()] = "proprio",
) -> esquemas.HistoricoChat:
    if escopo == "global" and not ctx.pode(Permissao.VER_AUDITORIA):
        raise HTTPException(403, MENSAGEM_PERFIL)
    h = persistencia.historico(con, pagina, escopo=escopo, ator_id=ctx.ator_id)
    return esquemas.HistoricoChat.model_validate(h)
