"""Três laços independentes, cada qual com sua conexão e lock de sessão."""

import logging
import threading
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import ExitStack

from painel.alertas import agenda, configuracao, entrega, motor
from painel.alertas.canais.arquivo import CanalArquivo
from painel.alertas.canais.caixa_entrada import CanalCaixaEntrada
from painel.alertas.vigia import LACOS
from painel.nucleo import banco, batimento
from painel.nucleo.config import ConfiguracaoInvalida

log = logging.getLogger(__name__)


def travar(con, laco):
    nome = f"despachante:{laco}"
    if not con.execute("SELECT pg_try_advisory_lock(727009,hashtext(%s)) AS ok", (nome,)).fetchone()["ok"]:
        raise ConfiguracaoInvalida(f"{nome} já está em execução")


def passada(con, laco, agora, cfg):
    batimento.registrar(con, f"despachante:{laco}", agora)
    if not cfg.alertas_ativo:
        return
    cfg.conferir_listas(con)
    token = motor.CANAIS.set(cfg.canais)
    try:
        if laco == "motor":
            return motor.processar(con, agora)
        if laco == "agenda":
            with con.transaction():
                agenda.executar(con, agora, cfg.alertas_janela_base_dias)
        if laco == "entregador":
            for nome in cfg.canais:
                canal = CanalArquivo() if nome == "arquivo" else CanalCaixaEntrada()
                entrega.entregar(con, agora, canal)
    finally:
        motor.CANAIS.reset(token)


def _rodar(con, laco, relogio, cfg, parar):
    while not parar.is_set():
        try:
            passada(con, laco, relogio.agora(), cfg)
        except Exception:
            if con.closed:
                raise
            log.exception("Falha no laço do despachante", extra={"laco": laco})
        parar.wait(30)


def executar(url, relogio):
    cfg = configuracao.carregar()
    parar = threading.Event()
    with ExitStack() as pilha:
        conexoes = {}
        for laco in LACOS:
            con = pilha.enter_context(banco.conectar(url, autocommit=True))
            travar(con, laco)
            cfg.conferir_listas(con)
            if cfg.alertas_ativo and not con.execute("SELECT 1 FROM alertas.ativacao").fetchone():
                raise ConfiguracaoInvalida("Execute painel alertas ativar antes de ligar o despachante.")
            conexoes[laco] = con
        with ThreadPoolExecutor(max_workers=len(LACOS)) as executor:
            try:
                tarefas = [executor.submit(_rodar, con, laco, relogio, cfg, parar) for laco, con in conexoes.items()]
                concluidas, _ = wait(tarefas, return_when=FIRST_COMPLETED)
                for tarefa in concluidas:
                    tarefa.result()
            finally:
                parar.set()
