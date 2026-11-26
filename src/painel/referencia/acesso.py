"""Quem pode alterar dados da 003 antes do SSO da 010 (plano 003, adendo de 26/11/2026).

As administradoras (Bianca e Katiane) são uma lista fechada de identificadores em `PAINEL_ADMINISTRADORAS`
(separados por vírgula; nunca e-mail no repositório). Ator fora da lista é recusado e a tentativa fica na
auditoria como `acesso_negado` (CA003-02 no nível do serviço). Quando a 010 entrar, a permissão passa a vir
da sessão (`EDITAR_PERFIL`, `ALTERAR_MAPA`, `UPLOAD_REFERENCIA`) e esta lista deixa de ser usada.

`exigir_texto_livre_seguro` recusa ator ou justificativa com CNPJ ou CPF (e justificativa longa demais) antes
de qualquer gravação: esses textos vão para a auditoria, para as tabelas imutáveis e para a tela.
"""

from __future__ import annotations

import os

import psycopg

from painel.nucleo import auditoria


LIMITE_JUSTIFICATIVA = 1000


class AcessoNegado(PermissionError):
    pass


class TextoLivreRecusado(ValueError):
    """Ator ou justificativa recusados (CNPJ/CPF ou tamanho). A mensagem nunca repete o valor."""


def exigir_texto_livre_seguro(*, ator: str | None, justificativa: str | None = None) -> None:
    """Recusa ator ou justificativa em que a `GuardaPrivacidade` encontre CNPJ ou CPF, e justificativa com mais
    de `LIMITE_JUSTIFICATIVA` caracteres. Chame **antes** de `exigir_administradora` e de abrir a transação:
    ator com documento não pode chegar nem à auditoria de `acesso_negado`. Justificativa vazia continua sendo
    tratada por cada serviço (mensagens próprias)."""
    from painel.nucleo.ia.privacidade import GuardaPrivacidade  # importação tardia: o pacote de IA é pesado

    guarda = GuardaPrivacidade()
    for campo, valor in (("ator", ator), ("justificativa", justificativa)):
        if not valor:
            continue
        achados = guarda.encontrar(valor)
        if achados:
            raise TextoLivreRecusado(
                f"O campo {campo} contém {' e '.join(a.upper() for a in achados)}; dados pessoais ou de "
                "clientes não podem ir para a auditoria. Reescreva sem o documento."
            )
    if justificativa is not None and len(justificativa.strip()) > LIMITE_JUSTIFICATIVA:
        raise TextoLivreRecusado(
            f"A justificativa tem {len(justificativa.strip())} caracteres; o limite é {LIMITE_JUSTIFICATIVA}."
        )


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
