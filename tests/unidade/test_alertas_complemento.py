from datetime import UTC, datetime

import pytest

from painel.alertas import corpo, entrega
from painel.alertas.canais.arquivo import CanalArquivo
from painel.alertas.canais.base import Mensagem


def test_resposta_e_continuacao(tmp_path):
    m = Mensagem(
        "abc",
        "fiscal",
        "Aviso",
        "texto",
        "<p>texto</p>",
        ("x@demo.invalid",),
        datetime(2026, 12, 1, tzinfo=UTC),
        "<a@demo.invalid>",
    )
    envio = CanalArquivo(tmp_path).enviar(m, responder_a="<pai@demo.invalid>")
    assert envio.id_mensagem == m.id_mensagem
    assert "In-Reply-To: <pai@demo.invalid>" in (tmp_path / envio.destino).read_text()
    assert entrega._assunto_resposta({"titulo_pai": "Aviso"}, None) == "Continuação de Aviso"


def test_privacidade_e_truncamento():
    with pytest.raises(corpo.AlertaBloqueado):
        corpo.complemento("12.345.678/0001-90", {}, "/revisao/1")
    texto = corpo.texto_cartao("á" * 30000, "/revisao/1")
    assert len(texto.encode()) <= 28000 and "ver o restante no painel" in texto
