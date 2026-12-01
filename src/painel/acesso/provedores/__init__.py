"""Provedores de login. Na fase A só existe o de teste (dev e demo); o OIDC do Entra ID entra na fase B."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from painel.acesso.contexto import Identidade
from painel.nucleo.config import ConfiguracaoInvalida

if TYPE_CHECKING:
    from painel.web.config import ConfigWeb


class LoginRecusado(Exception):
    """Credencial recusada. `motivo` é um código fechado, gravado na auditoria (nunca a senha)."""

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


class ProvedorLogin(Protocol):
    nome: str

    def autenticar(self, usuario: str, senha: str) -> Identidade:
        """Devolve a identidade ou levanta `LoginRecusado`."""
        ...

    def conhece(self, usuario: str) -> bool:
        """Se o usuário é uma conta existente (decide se o nome digitado pode ir para a auditoria)."""
        ...


def criar_provedor(cfg: ConfigWeb) -> ProvedorLogin:
    if cfg.auth_provedor == "teste":
        from painel.acesso.provedores.teste import ProvedorTeste

        if cfg.login_teste_contas is None:
            raise ConfiguracaoInvalida("PAINEL_AUTH_PROVEDOR=teste exige PAINEL_LOGIN_TESTE_CONTAS")
        return ProvedorTeste.de_texto(cfg.login_teste_contas.get_secret_value())
    raise ConfiguracaoInvalida(
        "PAINEL_AUTH_PROVEDOR=oidc ainda não está disponível (spec 010, fase B); use `teste` em dev ou demo"
    )
