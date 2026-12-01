"""Limite de tentativas de entrada, em memória (um processo web, 1 worker).

5 falhas seguidas do mesmo usuário + IP bloqueiam esse par por 5 minutos. Reiniciar o processo zera o
limite (aceito na fase A; o provedor de teste só existe em dev e demo).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from painel.nucleo.tempo import Relogio

MAX_FALHAS = 5
BLOQUEIO = timedelta(minutes=5)
JANELA = timedelta(minutes=15)  # falhas mais antigas que isso não contam
MAX_CHAVES = 10_000  # teto de memória: acima dele, descarta as entradas mais antigas


@dataclass
class _Estado:
    falhas: int
    primeira_em: datetime
    bloqueado_ate: datetime | None = None


class LimiteTentativas:
    def __init__(self, relogio: Relogio) -> None:
        self._relogio = relogio
        self._estados: dict[tuple[str, str], _Estado] = {}
        self._trava = threading.Lock()

    @staticmethod
    def _chave(usuario: str, ip: str | None) -> tuple[str, str]:
        return (usuario.strip().lower()[:80], ip or "?")

    def bloqueado(self, usuario: str, ip: str | None) -> bool:
        agora = self._relogio.agora()
        with self._trava:
            estado = self._estados.get(self._chave(usuario, ip))
            return bool(estado and estado.bloqueado_ate and agora < estado.bloqueado_ate)

    def registrar_falha(self, usuario: str, ip: str | None) -> bool:
        """Conta uma falha; devolve True se esta falha disparou o bloqueio."""
        agora = self._relogio.agora()
        chave = self._chave(usuario, ip)
        with self._trava:
            estado = self._estados.get(chave)
            vencido = estado is not None and (
                (estado.bloqueado_ate is not None and agora >= estado.bloqueado_ate)
                or (estado.bloqueado_ate is None and agora - estado.primeira_em > JANELA)
            )
            if estado is None or vencido:
                estado = _Estado(falhas=0, primeira_em=agora)
                self._estados[chave] = estado
            estado.falhas += 1
            if estado.falhas >= MAX_FALHAS:
                estado.bloqueado_ate = agora + BLOQUEIO
                return True
            if len(self._estados) > MAX_CHAVES:
                for velha in sorted(self._estados, key=lambda c: self._estados[c].primeira_em)[: MAX_CHAVES // 10]:
                    self._estados.pop(velha, None)
            return False

    def limpar(self, usuario: str, ip: str | None) -> None:
        with self._trava:
            self._estados.pop(self._chave(usuario, ip), None)
