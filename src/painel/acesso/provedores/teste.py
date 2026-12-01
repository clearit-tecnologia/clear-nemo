"""Provedor de login de teste (só dev e demo; `ConfigWeb` recusa nos outros ambientes).

Contas em `PAINEL_LOGIN_TESTE_CONTAS`: `usuario:perfil:hash,...`, com o hash gerado por `painel web senha`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from painel.acesso import senha
from painel.acesso.contexto import Identidade
from painel.acesso.perfis import Perfil
from painel.acesso.provedores import LoginRecusado
from painel.nucleo.config import ConfiguracaoInvalida

USUARIO_VALIDO = re.compile(r"^[a-z0-9][a-z0-9._-]{1,39}$")


@dataclass(frozen=True)
class _Conta:
    perfil: Perfil
    hash_: str


class ProvedorTeste:
    nome = "teste"

    def __init__(self, contas: dict[str, _Conta]) -> None:
        if not contas:
            raise ConfiguracaoInvalida("PAINEL_LOGIN_TESTE_CONTAS não tem nenhuma conta")
        self._contas = contas

    @classmethod
    def de_texto(cls, texto: str) -> ProvedorTeste:
        """Mensagens de erro citam a posição da conta, nunca o hash."""
        contas: dict[str, _Conta] = {}
        for posicao, bruto in enumerate((x.strip() for x in texto.split(",")), start=1):
            if not bruto:
                continue
            partes = bruto.split(":")
            if len(partes) != 3:
                raise ConfiguracaoInvalida(
                    f"PAINEL_LOGIN_TESTE_CONTAS: a conta nº {posicao} não está no formato usuario:perfil:hash"
                )
            usuario, perfil, hash_ = (p.strip() for p in partes)
            if not USUARIO_VALIDO.match(usuario):
                raise ConfiguracaoInvalida(
                    f"PAINEL_LOGIN_TESTE_CONTAS: usuário da conta nº {posicao} inválido "
                    "(minúsculas, dígitos, ponto, hífen ou sublinhado; 2 a 40 caracteres)"
                )
            if usuario in contas:
                raise ConfiguracaoInvalida(f"PAINEL_LOGIN_TESTE_CONTAS: usuário repetido ({usuario})")
            try:
                perfil_ok = Perfil(perfil)
                senha.validar_formato(hash_)
            except ValueError as erro:
                raise ConfiguracaoInvalida(
                    f"PAINEL_LOGIN_TESTE_CONTAS: conta nº {posicao} ({usuario}) com perfil ou hash inválido: "
                    f"{type(erro).__name__}"
                ) from None
            contas[usuario] = _Conta(perfil_ok, hash_)
        return cls(contas)

    def conhece(self, usuario: str) -> bool:
        return usuario.strip().lower() in self._contas

    def autenticar(self, usuario: str, senha_digitada: str) -> Identidade:
        usuario = usuario.strip().lower()
        conta = self._contas.get(usuario) if USUARIO_VALIDO.match(usuario) else None
        # Roda o scrypt mesmo sem conta (hash fictício): mesmo tempo de resposta, sem enumerar usuários.
        ok = senha.conferir(senha_digitada, conta.hash_ if conta else None)
        if conta is None:
            raise LoginRecusado("conta_inexistente")
        if not ok:
            raise LoginRecusado("senha_incorreta")
        return Identidade(ator=usuario, ator_id=f"teste:{usuario}", nome=usuario, perfil=conta.perfil)
