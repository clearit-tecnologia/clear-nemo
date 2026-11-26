"""Quem pode alterar dados da 003 antes do SSO da 010 (plano 003, adendo de 26/11/2026).

As administradoras (Bianca e Katiane) são uma lista fechada de identificadores em `PAINEL_ADMINISTRADORAS`
(separados por vírgula; nunca e-mail no repositório). Ator fora da lista é recusado e a tentativa fica na
auditoria como `acesso_negado` (CA003-02 no nível do serviço). Quando a 010 entrar, a permissão passa a vir
da sessão (`EDITAR_PERFIL`, `ALTERAR_MAPA`, `UPLOAD_REFERENCIA`) e esta lista deixa de ser usada.
"""

from __future__ import annotations

import os

import psycopg

from painel.nucleo import auditoria


class AcessoNegado(PermissionError):
    pass


def administradoras() -> frozenset[str]:
    bruto = os.environ.get("PAINEL_ADMINISTRADORAS", "")
    return frozenset(x.strip().casefold() for x in bruto.split(",") if x.strip())


def exigir_administradora(con: psycopg.Connection, ator: str, acao: str, *,
                          lista: frozenset[str] | None = None) -> None:
    """Recusa quem não é administradora. Chame **antes** de abrir a transação da operação: a recusa é
    auditada e confirmada na hora, e não se perde com o rollback da operação recusada.

    A verificação de transação vale para todo ator, aceito ou não: assim o erro de uso aparece no primeiro
    teste com administradora, e não só quando alguém de fora da lista tenta (e a auditoria se perderia).
    """
    if con.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        raise RuntimeError(
            "exigir_administradora deve ser chamada fora de transação (a recusa precisa ser auditada e a "
            "operação confirma a própria transação)"
        )
    permitidas = administradoras() if lista is None else frozenset(x.casefold() for x in lista)
    if ator and ator.strip().casefold() in permitidas:
        return
    with con.transaction():
        auditoria.registrar(con, ator=(ator or "").strip() or "desconhecido", tipo_ator="pessoa",
                            entidade="referencia.acesso", entidade_id=acao, operacao="acesso_negado", antes=None,
                            depois={"acao": acao}, justificativa="ator fora da lista de administradoras",
                            origem="cli")
    raise AcessoNegado(f"Somente administradoras podem {acao}. Ator '{ator}' não está autorizado.")
