"""Limites de tentativas de entrada, em memória (um processo web, 1 worker).

Cada falha conta em três chaves, cada uma com o seu limiar dentro da `JANELA`; chegar a qualquer um bloqueia a
entrada por `BLOQUEIO` (a resposta é a mesma, sem dizer qual limite disparou):

- usuário + IP: `MAX_FALHAS` (a pessoa errando a própria senha);
- só o IP, com vários usuários: `MAX_FALHAS_IP` (um IP testando muitas contas);
- só o usuário, de vários IPs: `MAX_FALHAS_USUARIO` (uma conta atacada de muitos IPs).

`LimiteRecusasCsrf` conta as recusas por CSRF/origem por IP, para não gravar uma linha de auditoria por tentativa.
Reiniciar o processo zera os limites (aceito na fase A; o provedor de teste só existe em dev e demo).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from painel.nucleo.tempo import Relogio

MAX_FALHAS = 5  # usuário + IP
# Limiares por IP e por usuário maiores que o do par: um IP pode ser o NAT de um escritório inteiro (várias pessoas
# errando a senha na mesma janela), e a mesma pessoa erra de mais de um lugar (computador e celular). Ficam baixos
# o bastante para frear quem testa muitas contas de um IP ou distribui as tentativas contra uma conta. O bloqueio
# por usuário pode ser disparado por terceiros; por isso dura só `BLOQUEIO` e o limiar é o dobro do par.
MAX_FALHAS_IP = 20
MAX_FALHAS_USUARIO = 10
BLOQUEIO = timedelta(minutes=5)
JANELA = timedelta(minutes=15)  # falhas mais antigas que isso não contam
MAX_CHAVES = 10_000  # teto de memória: acima dele, descarta as vencidas e depois as mais antigas não bloqueadas

# Recusas por CSRF/origem: até este número por IP na janela, cada uma é auditada; a seguinte grava uma única linha
# agregada e as demais da janela não são gravadas (a resposta continua a mesma).
MAX_RECUSAS_CSRF = 20
JANELA_CSRF = timedelta(minutes=15)

_Chave = tuple[str, ...]


@dataclass
class _Estado:
    falhas: int
    primeira_em: datetime
    bloqueado_ate: datetime | None = None

    def bloqueado(self, agora: datetime) -> bool:
        return self.bloqueado_ate is not None and agora < self.bloqueado_ate

    def vencido(self, agora: datetime, janela: timedelta) -> bool:
        if self.bloqueado_ate is not None:
            return agora >= self.bloqueado_ate
        return agora - self.primeira_em > janela


def _aparar(estados: dict[_Chave, _Estado], agora: datetime, janela: timedelta, teto: int, manter: set[_Chave]) -> None:
    """Acima de `teto` chaves: descarta as vencidas; se ainda passar, as mais antigas não bloqueadas, até 10% abaixo
    do teto. Chave bloqueada nunca é descartada, nem as de `manter` (as da tentativa atual)."""
    if len(estados) <= teto:
        return
    for chave in [c for c, e in estados.items() if c not in manter and e.vencido(agora, janela)]:
        del estados[chave]
    if len(estados) <= teto:
        return
    excesso = len(estados) - (teto - teto // 10)
    livres = [c for c, e in estados.items() if c not in manter and not e.bloqueado(agora)]
    for chave in sorted(livres, key=lambda c: estados[c].primeira_em)[:excesso]:
        del estados[chave]


class LimiteTentativas:
    def __init__(self, relogio: Relogio, *, max_chaves: int = MAX_CHAVES) -> None:
        self._relogio = relogio
        self._max_chaves = max_chaves
        self._estados: dict[_Chave, _Estado] = {}
        self._trava = threading.Lock()

    @staticmethod
    def _chaves(usuario: str, ip: str | None) -> list[tuple[_Chave, int]]:
        """(chave, limiar) de cada limite; a primeira é a do par. Sem IP não há limite só por IP: todas as
        requisições sem IP cairiam na mesma chave, e poucas falhas bloqueariam todo mundo."""
        nome = usuario.strip().lower()[:80]
        chaves: list[tuple[_Chave, int]] = [
            (("par", nome, ip or "?"), MAX_FALHAS),
            (("usuario", nome), MAX_FALHAS_USUARIO),
        ]
        if ip:
            chaves.append((("ip", ip), MAX_FALHAS_IP))
        return chaves

    def bloqueado(self, usuario: str, ip: str | None) -> bool:
        agora = self._relogio.agora()
        with self._trava:
            for chave, _ in self._chaves(usuario, ip):
                estado = self._estados.get(chave)
                if estado is not None and estado.bloqueado(agora):
                    return True
            return False

    def registrar_falha(self, usuario: str, ip: str | None) -> bool:
        """Conta uma falha nos limites; devolve True se esta falha disparou algum bloqueio."""
        agora = self._relogio.agora()
        chaves = self._chaves(usuario, ip)
        bloqueou = False
        with self._trava:
            for chave, limiar in chaves:
                estado = self._estados.get(chave)
                if estado is None or estado.vencido(agora, JANELA):
                    estado = _Estado(falhas=0, primeira_em=agora)
                    self._estados[chave] = estado
                estado.falhas += 1
                if estado.falhas >= limiar and not estado.bloqueado(agora):
                    estado.bloqueado_ate = agora + BLOQUEIO
                    bloqueou = True
            _aparar(self._estados, agora, JANELA, self._max_chaves, {c for c, _ in chaves})
        return bloqueou

    def limpar(self, usuario: str, ip: str | None) -> None:
        """Entrada com sucesso: zera só o par usuário + IP. Os limites por IP e por usuário vencem com a janela
        (acertar a senha de uma conta não pode zerar a contagem de um IP que testa outras)."""
        with self._trava:
            self._estados.pop(self._chaves(usuario, ip)[0][0], None)


class LimiteRecusasCsrf:
    """Conta as recusas por CSRF/origem da entrada, por IP, numa janela fixa a partir da primeira recusa."""

    def __init__(self, relogio: Relogio, *, max_chaves: int = MAX_CHAVES) -> None:
        self._relogio = relogio
        self._max_chaves = max_chaves
        self._estados: dict[_Chave, _Estado] = {}
        self._trava = threading.Lock()

    def registrar(self, ip: str | None) -> int:
        """Conta uma recusa e devolve quantas este IP já teve na janela atual (incluindo esta)."""
        agora = self._relogio.agora()
        chave = (ip or "?",)
        with self._trava:
            estado = self._estados.get(chave)
            if estado is None or estado.vencido(agora, JANELA_CSRF):
                estado = _Estado(falhas=0, primeira_em=agora)
                self._estados[chave] = estado
            estado.falhas += 1
            _aparar(self._estados, agora, JANELA_CSRF, self._max_chaves, {chave})
            return estado.falhas
