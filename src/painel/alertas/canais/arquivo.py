"""Canal `arquivo`: grava o alerta como e-mail (.eml, `email.message.EmailMessage`) numa pasta.

Destino: `$PAINEL_ALERTAS_SAIDA_DIR/<lista>/<aaaa-mm-dd>/<alerta>-<hash>.eml`; sem a variável,
`$PAINEL_ARQUIVOS_DIR/alertas`. A continuação leva `In-Reply-To` e `References` com o Message-ID do alerta pai,
então o cliente de e-mail mostra a mesma conversa. Gravação atômica (arquivo temporário + rename).
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import replace
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import format_datetime
from pathlib import Path

from painel.alertas.canais.base import Envio, Mensagem
from painel.nucleo import tempo
from painel.nucleo.config import ConfiguracaoInvalida

REMETENTE_PADRAO = "Nemo por ClearIT <alertas@painel-tributario.invalid>"


def diretorio_saida() -> Path:
    saida = os.environ.get("PAINEL_ALERTAS_SAIDA_DIR", "").strip()
    if saida:
        return Path(saida)
    raiz = os.environ.get("PAINEL_ARQUIVOS_DIR", "").strip()
    if not raiz:
        raise ConfiguracaoInvalida("Defina PAINEL_ALERTAS_SAIDA_DIR ou PAINEL_ARQUIVOS_DIR para o canal arquivo")
    return Path(raiz) / "alertas"


def montar(m: Mensagem, remetente: str = REMETENTE_PADRAO) -> EmailMessage:
    msg = EmailMessage(policy=SMTP)
    msg["From"] = remetente
    msg["To"] = ", ".join(m.destinatarios)
    msg["Subject"] = m.assunto
    msg["Date"] = format_datetime(tempo.para_local(m.criado_em))
    msg["Message-ID"] = m.id_mensagem
    if m.em_resposta_a:
        msg["In-Reply-To"] = m.em_resposta_a
        msg["References"] = m.em_resposta_a
    msg["X-Painel-Alerta"] = m.alerta_id
    msg["X-Painel-Lista"] = m.lista
    msg.set_content(m.texto)
    msg.add_alternative(m.html, subtype="html")
    return msg


class CanalArquivo:
    nome = "arquivo"
    aceita_resposta = True

    def __init__(self, raiz: Path | None = None, remetente: str | None = None) -> None:
        self.raiz = raiz or diretorio_saida()
        self.remetente = remetente or os.environ.get("PAINEL_ALERTAS_REMETENTE", "").strip() or REMETENTE_PADRAO

    def enviar(self, mensagem: Mensagem, responder_a: str | None = None) -> Envio:
        if responder_a:
            mensagem = replace(mensagem, em_resposta_a=responder_a)
        dados = montar(mensagem, self.remetente).as_bytes()
        resumo = hashlib.sha256(dados).hexdigest()[:12]
        relativo = (
            Path(mensagem.lista)
            / tempo.hoje_local_de(mensagem.criado_em).isoformat()
            / (f"{mensagem.alerta_id}-{resumo}.eml")
        )
        alvo = self.raiz / relativo
        try:
            alvo.parent.mkdir(parents=True, exist_ok=True)
            temporario = alvo.with_suffix(".tmp")
            temporario.write_bytes(dados)
            os.replace(temporario, alvo)
        except OSError as erro:
            return Envio("falha_temporaria", str(relativo), codigo=type(erro).__name__, detalhe=erro.strerror)
        return Envio("sucesso", str(relativo), id_mensagem=mensagem.id_mensagem)
