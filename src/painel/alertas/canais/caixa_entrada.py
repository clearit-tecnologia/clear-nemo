"""Canal interno `caixa_entrada` (plano 009 §7.1, T17): o aviso fica na caixa de entrada do painel.

O alerta já está gravado (`alertas.alerta`, com `para_ator`) antes de qualquer entrega: "entregar" aqui é confirmar
que a destinatária está ativa na lista (o entregador confere isso antes de chamar o canal) e registrar o sucesso em
`alertas.entrega`. A destinatária é o `para_ator` do próprio alerta; a leitura usa `alertas.leitura`. Não usa
e-mail, Graph nem Teams.
"""

from __future__ import annotations

from painel.alertas.canais.base import Envio, Mensagem

NOME = "caixa_entrada"


class CanalCaixaEntrada:
    nome = NOME

    def enviar(self, mensagem: Mensagem, responder_a: str | None = None) -> Envio:
        return Envio("sucesso", destino=f"{NOME}:{mensagem.lista}")
