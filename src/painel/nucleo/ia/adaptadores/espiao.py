"""Adaptador espião: envolve outro adaptador e registra os pedidos (testes; plano 002 §10).

`ia_chamada.adaptador` recebe o nome do adaptador interno; `parametros.espiao = true` marca a
chamada observada.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator

from painel.nucleo.ia.adaptador import AdaptadorLLM
from painel.nucleo.ia.tipos import FluxoBruto, PedidoEstruturado, PedidoTexto, RespostaBruta, Saude


class AdaptadorEspiao:
    espiao = True

    def __init__(self, interno: AdaptadorLLM) -> None:
        self.interno = interno
        self.nome = interno.nome  # atributo de instância: o registro leva o nome do interno
        self.pedidos: list[PedidoEstruturado | PedidoTexto] = []
        self._trava = threading.Lock()

    @property
    def modelo(self) -> str | None:
        return getattr(self.interno, "modelo", None)

    @property
    def modelo_sha256(self) -> str | None:
        return getattr(self.interno, "modelo_sha256", None)

    @property
    def revisao(self) -> str | None:
        return getattr(self.interno, "revisao", None)

    @property
    def chamadas(self) -> int:
        with self._trava:
            return len(self.pedidos)

    def gerar_estruturado(self, p: PedidoEstruturado) -> RespostaBruta:
        with self._trava:
            self.pedidos.append(p)
        return self.interno.gerar_estruturado(p)

    def gerar_estruturado_stream(self, p: PedidoEstruturado) -> FluxoBruto:
        with self._trava:
            self.pedidos.append(p)
        return self.interno.gerar_estruturado_stream(p)

    def gerar_texto_stream(self, p: PedidoTexto) -> Iterator[str]:
        with self._trava:
            self.pedidos.append(p)
        yield from self.interno.gerar_texto_stream(p)

    def saude(self) -> Saude:
        return self.interno.saude()
