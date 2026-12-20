"""Executor de uma fonte (plano 001 §4).

Lock consultivo por fonte (impede execução dupla entre o agendador e `painel coletar`), chamada do
coletor, medição, classificação do resultado e persistência. Toda exceção inesperada vira falha
`erro_interno` (Princípio 5: nada de `except: pass`). A falha de uma fonte não afeta as outras.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from painel.coleta import persistencia
from painel.coleta.contrato import Coletor, ContextoColeta, FalhaColeta, FonteVigente
from painel.coleta.http import ClienteEducado
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.banco import conectar
from painel.nucleo.tempo import Relogio

log = logging.getLogger(__name__)
TRAVA_FONTE = 727_002


@dataclass(frozen=True)
class ResultadoExecucao:
    fonte: str
    captura_id: int
    resultado: str
    itens_novos: int
    tipo_falha: str | None = None


@dataclass
class Ambiente:
    """Dependências de uma execução (injetáveis nos testes)."""

    url_banco: str
    armazenamento: Armazenamento
    contato: str
    relogio: Relogio
    coletores: Mapping[str, Coletor] | None = None
    intervalo_dominio_s: float = 2.0
    dormir: Callable[[float], None] = time.sleep
    esperas_s: tuple[float, ...] = (2.0, 4.0, 8.0)
    transporte: httpx.BaseTransport | None = None
    segredos: Any = None
    permitir_rede_local: bool = False  # só nos testes

    def obter_coletores(self) -> Mapping[str, Coletor]:
        if self.coletores is None:
            from painel.coleta.coletores import registro

            self.coletores = registro()
        return self.coletores


class FonteDesconhecida(LookupError):
    pass


class FonteSuspensa(RuntimeError):
    """Fonte suspensa por bloqueio do site (D001-17): só volta com `painel fontes retomar`."""


def executar(amb: Ambiente, codigo: str, *, disparo: str = "agendado") -> ResultadoExecucao | None:
    """Executa uma fonte. None = a fonte já está em execução em outro processo."""
    with conectar(amb.url_banco) as con:
        obtido = con.execute("SELECT pg_try_advisory_lock(%s, hashtext(%s)) AS ok", (TRAVA_FONTE, codigo)).fetchone()
        con.commit()
        if not obtido["ok"]:
            log.warning("fonte já em execução; ignorada", extra={"fonte": codigo})
            return None
        try:
            return _executar(con, amb, codigo, disparo)
        finally:
            con.rollback()
            con.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))", (TRAVA_FONTE, codigo))
            con.commit()


def _executar(con, amb: Ambiente, codigo: str, disparo: str) -> ResultadoExecucao:
    linha = con.execute("SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = %s", (codigo,)).fetchone()
    if linha is None:
        raise FonteDesconhecida(f"Fonte desconhecida: {codigo}")
    fonte = FonteVigente.de_linha(linha)
    suspensa = persistencia.suspensao_aberta(con, fonte.codigo)
    if suspensa is not None:
        con.rollback()
        raise FonteSuspensa(
            f"A fonte {fonte.codigo} está suspensa desde {suspensa['criada_em']:%d/%m/%Y %H:%M} UTC por bloqueio "
            f"({suspensa['tipo_falha']}). Analise e use `painel fontes retomar`."
        )
    anterior = persistencia.estado_anterior(con, fonte)
    con.commit()

    iniciada = amb.relogio.agora()
    t0 = time.monotonic()
    params = fonte.parametros
    cliente = ClienteEducado(
        url_banco=amb.url_banco,
        contato=amb.contato,
        intervalo_dominio_s=amb.intervalo_dominio_s,
        dormir=amb.dormir,
        esperas_s=amb.esperas_s,
        transporte=amb.transporte,
        timeout_s=float(params.get("timeout_s", 30)),
        permitir_rede_local=amb.permitir_rede_local,
        tamanho_max_mb=float(params.get("tamanho_max_mb", 100)),
        formato_ua=str(params.get("formato_ua", "padrao")),
    )
    falha: FalhaColeta | None = None
    resultado = None
    try:
        coletor = amb.obter_coletores().get(fonte.tipo_coletor)
        if coletor is None:
            raise FalhaColeta("erro_interno", f"tipo de coletor sem implementação: {fonte.tipo_coletor}")
        ctx = ContextoColeta(
            http=cliente, relogio=amb.relogio, anterior=anterior, segredos=amb.segredos, disparo=disparo
        )  # type: ignore[arg-type]
        resultado = coletor.coletar(fonte, ctx)
        _conferir_quebra_silenciosa(coletor, fonte, resultado, anterior)
    except FalhaColeta as f:
        falha = f
    except Exception as erro:  # qualquer erro inesperado vira falha visível
        log.exception("erro interno no coletor", extra={"fonte": fonte.codigo, "url": fonte.url})
        falha = FalhaColeta("erro_interno", f"erro interno no coletor ({type(erro).__name__})")
    finally:
        cliente.fechar()

    exe = persistencia.Execucao(
        fonte=fonte,
        disparo=disparo,
        iniciada_em=iniciada,
        capturada_em=amb.relogio.agora(),
        duracao_ms=int((time.monotonic() - t0) * 1000),
        tentativas=max(1, cliente.tentativas_max_observadas),
    )
    if falha is None and resultado is not None:
        try:
            captura_id, res, itens = persistencia.gravar_sucesso(con, amb.armazenamento, exe, resultado, anterior)
        except FalhaColeta as f:
            falha = f
        except Exception as erro:
            log.exception("erro ao gravar a coleta", extra={"fonte": fonte.codigo})
            falha = FalhaColeta("erro_interno", f"erro ao gravar a coleta ({type(erro).__name__})")
        else:
            _log_execucao(fonte, resultado.url, exe.duracao_ms, res, itens, None)
            return ResultadoExecucao(fonte.codigo, captura_id, res, itens)
    assert falha is not None
    con.rollback()
    captura_id = persistencia.gravar_falha(con, exe, falha, fonte.url)
    _log_execucao(fonte, fonte.url, exe.duracao_ms, "falha", 0, falha.tipo)
    return ResultadoExecucao(fonte.codigo, captura_id, "falha", 0, falha.tipo)


def _conferir_quebra_silenciosa(coletor, fonte: FonteVigente, res, anterior) -> None:
    """D001-16: a coleta "funciona", mas a lista some ou cai muito em relação às 3 últimas capturas."""
    if not getattr(coletor, "verificar_quebra", False) or res.total_candidatos is None:
        return
    historico = anterior.itens_historico[:3]
    if len(historico) < 3 or min(historico) <= 0:
        return
    queda = float(fonte.parametros.get("queda_maxima", 0.5))
    if res.total_candidatos == 0 or res.total_candidatos < queda * min(historico):
        raise FalhaColeta(
            "lista_reduzida",
            f"a página listou {res.total_candidatos} item(ns); as 3 últimas capturas tinham {historico} "
            "(possível mudança de layout ou página que passou a depender de JavaScript)",
        )


def _log_execucao(
    fonte: FonteVigente, url: str, duracao_ms: int, resultado: str, itens: int, tipo_falha: str | None
) -> None:
    extra = {
        "fonte": fonte.codigo,
        "url": url,
        "duracao_ms": duracao_ms,
        "resultado": resultado,
        "itens_novos": itens,
        "tipo_falha": tipo_falha,
    }
    if resultado == "falha":
        log.error("coleta com falha", extra=extra)
    else:
        log.info("coleta concluída", extra=extra)


def executar_varias(amb: Ambiente, codigos: list[str], *, disparo: str = "agendado") -> list[ResultadoExecucao]:
    """Executa em sequência; a falha (ou exceção) de uma não interrompe as outras."""
    resultados = []
    for codigo in codigos:
        try:
            r = executar(amb, codigo, disparo=disparo)
        except Exception:
            log.exception("execução da fonte abortada", extra={"fonte": codigo})
            continue
        if r is not None:
            resultados.append(r)
    return resultados
