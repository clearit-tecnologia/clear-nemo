"""INLABS falso: login com cookie de sessão e ZIP montado com XMLs fixture."""

from __future__ import annotations

import io
import zipfile

from pydantic import SecretStr

from painel.nucleo.config import SegredosInlabs
from tests.integracao.coleta_aux import fixture
from tests.servidor_falso import RespostaFalsa

EMAIL = "fiscal@exemplo.com.br"
SENHA = "Senha!Falsa#INLABS-2026"


def zip_de(*xmls: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for nome in xmls:
            z.writestr(nome.rsplit("/", 1)[-1], fixture(f"inlabs/{nome}"))
    return buf.getvalue()


def montar(
    servidor,
    dia: str = "2026-11-25",
    *xmls: str,
    login_ok: bool = True,
    outras: dict[str, tuple[str, ...]] | None = None,
):
    """DO1 com `xmls`; DO2 e DO3 com os XMLs de `outras` (vazias por padrão); extras inexistentes (404)."""
    s = servidor()
    s.definir("/robots.txt", "")
    cab = {"Set-Cookie": "inlabs_session_cookie=abc123; Path=/"} if login_ok else {}
    s.definir("/logar.php", RespostaFalsa(200, "<html>ok</html>", cab))
    if xmls or outras:
        secoes = {"DO1": xmls, "DO2": (), "DO3": ()} | (outras or {})
        for secao, arquivos in secoes.items():
            s.definir(
                f"/index.php?p={dia}&dl={dia}-{secao}.zip",
                RespostaFalsa(200, zip_de(*arquivos), {"Content-Type": "application/zip"}),
            )
    return s


def segredos(email: str | None = EMAIL, senha: str | None = SENHA) -> SegredosInlabs:
    from painel.nucleo import logs

    logs.registrar_segredo(senha)
    return SegredosInlabs(email=SecretStr(email) if email else None, senha=SecretStr(senha) if senha else None)
