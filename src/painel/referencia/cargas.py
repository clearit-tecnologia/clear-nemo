"""Carga das tabelas de referência como **proposta** com aprovação (plano 003, adendo de 26/11/2026).

`carregar` valida o CSV e grava, numa transação: o original em `nucleo.arquivo` (só se a carga não foi
rejeitada inteira; da rejeitada ficam só o SHA-256 e o tamanho, auditoria de 26/11/2026), a carga
(`aguardando_aprovacao` ou `rejeitada`), as linhas aceitas, os erros por linha, a comparação com a
vigente (só contagens e resumo agregado da diferença, nunca linhas), a auditoria `upload` e o evento
`referencia.carga_recebida`. Nada passa a valer no upload.

`decidir` aprova ou recusa a proposta (só administradora, justificativa obrigatória). A vigente é a
**mesclagem** das cargas aprovadas: cada CNPJ vale pela carga aprovada mais recente que o contém. Os
ausentes do arquivo novo continuam, a menos que a aprovação marque `remover_ausentes` (é assim que as
fixtures saem quando chega o arquivo real, CA003-15). Queda acima do limite (padrão 50%) ou
`remover_ausentes` exigem `confirmar_queda=True` (D003-15). `remover_ausentes` é recusado se a carga tem
linhas rejeitadas: os CNPJs delas sairiam da vigente sem que ninguém pedisse.

Auditoria, eventos e logs levam só tabela, números, hash e contagens: nunca CNPJ, razão social ou município.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from painel.nucleo import auditoria, eventos
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.arquivos import sha256 as calcular_sha256
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.eventos.esquemas import ReferenciaCargaDecidida, ReferenciaCargaRecebida
from painel.referencia import csv_contrato, resumo
from painel.referencia.acesso import exigir_administradora, exigir_texto_livre_seguro
from painel.referencia.fontes import ClientePublico, Fornecedor

log = logging.getLogger(__name__)

ORIGEM_EVENTO = "referencia"
_CAMPOS = {
    "clientes_publicos": ("razao_social", "esfera", "uf", "municipio"),
    "fornecedores": ("razao_social", "regime", "percentual_compras"),
}
_VISAO = {"clientes_publicos": "referencia.cliente_publico_vigente", "fornecedores": "referencia.fornecedor_vigente"}
_TABELA_LINHAS = {"clientes_publicos": "referencia.cliente_publico", "fornecedores": "referencia.fornecedor"}


class CargaInvalida(ValueError):
    """Pedido de carga ou de decisão recusado (mensagem em pt-BR, sem dado de cliente ou fornecedor)."""


class CargaInexistente(LookupError):
    pass


def limite_queda_configurado() -> float:
    """`PAINEL_REFERENCIA_AVISO_QUEDA_PCT` (padrão 50): acima disso a aprovação exige confirmação (D003-15)."""
    bruto = os.environ.get("PAINEL_REFERENCIA_AVISO_QUEDA_PCT", "50").strip()
    try:
        valor = float(bruto)
    except ValueError:
        raise ConfiguracaoInvalida("PAINEL_REFERENCIA_AVISO_QUEDA_PCT precisa ser um número entre 0 e 100") from None
    if not 0 <= valor <= 100:
        raise ConfiguracaoInvalida("PAINEL_REFERENCIA_AVISO_QUEDA_PCT precisa ser um número entre 0 e 100")
    return valor


ACAO_CARREGAR = "carregar tabelas de referência"


def autorizar_carga(con: psycopg.Connection, ator: str, *, administradoras: frozenset[str] | None = None) -> None:
    """Confere o ator de uma carga (sem CNPJ/CPF e na lista de administradoras), fora de transação.

    `carregar` chama esta função; a CLI também, antes de ler o arquivo. Para administradora a segunda chamada
    não grava nada; a recusa é auditada uma vez só (a primeira chamada levanta)."""
    exigir_texto_livre_seguro(ator=ator)
    exigir_administradora(con, ator, ACAO_CARREGAR, lista=administradoras)


def _travar(con: psycopg.Connection, tabela: str) -> None:
    """Serializa uploads e decisões da mesma tabela (número da carga e leitura da vigente consistentes)."""
    con.execute("SELECT pg_advisory_xact_lock(727030, hashtext(%s))", (tabela,))


def _normalizar(tabela: str, r: dict[str, Any]) -> tuple:
    def limpo(v: Any) -> Any:
        if isinstance(v, str):
            return v.strip()
        if isinstance(v, Decimal):
            return v.quantize(Decimal("0.01"))
        return v

    return tuple(limpo(r[c]) for c in _CAMPOS[tabela])


def _vigente(con: psycopg.Connection, tabela: str) -> dict[str, dict[str, Any]]:
    colunas = ", ".join(("cnpj", *_CAMPOS[tabela]))
    with con.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT {colunas} FROM {_VISAO[tabela]}")
        return {r["cnpj"].strip(): r for r in cur}


def _para_entidade(tabela: str, r: dict[str, Any]) -> ClientePublico | Fornecedor:
    if tabela == "clientes_publicos":
        return ClientePublico(r["cnpj"].strip(), r["razao_social"], r["esfera"], r["uf"].strip(), r["municipio"])
    return Fornecedor(r["cnpj"].strip(), r["razao_social"], r["regime"], r["percentual_compras"])


def _queda_pct(vigentes: int, proposta: int) -> float:
    if vigentes == 0 or proposta >= vigentes:
        return 0.0
    return round((vigentes - proposta) * 100 / vigentes, 1)


def _resumo_recorte(tabela: str, registros: list[dict[str, Any]], k: int) -> dict[str, Any]:
    entidades = [_para_entidade(tabela, r) for r in registros]
    if tabela == "clientes_publicos":
        r = resumo.resumo_da_diferenca(clientes=entidades, k_minimo=k)  # type: ignore[arg-type]
    else:
        r = resumo.resumo_da_diferenca(fornecedores=entidades, k_minimo=k)  # type: ignore[arg-type]
    return r.model_dump(mode="json")


def comparar(con: psycopg.Connection, tabela: str, registros: list[dict[str, Any]], *, k_minimo: int = 3) -> dict:
    """Comparação da proposta com a vigente: contagens e resumo agregado de cada recorte (nunca linhas).

    Os totais gerais (vigentes, proposta, incluídos, alterados, inalterados, ausentes, queda) são exatos: servem
    para a administradora decidir e não vão para a IA. O resumo de cada recorte segue a supressão do resumo
    agregado (`resumo._montar`): célula de 1 a k−1 vira `menos_de_<k>`, total que a contém vira faixa, presença
    por UF × esfera só com contagem ≥ k e percentual só de regime com ≥ k fornecedores."""
    vigente = _vigente(con, tabela)
    proposta = {r["cnpj"]: r for r in registros}
    incluidos = [r for c, r in proposta.items() if c not in vigente]
    alterados = [r for c, r in proposta.items() if c in vigente and _normalizar(tabela, r) != _normalizar(tabela, vigente[c])]
    ausentes = [r for c, r in vigente.items() if c not in proposta]
    return {
        "vigentes": len(vigente),
        "proposta": len(proposta),
        "incluidos": len(incluidos),
        "alterados": len(alterados),
        "inalterados": len(proposta) - len(incluidos) - len(alterados),
        "ausentes": len(ausentes),
        "queda_pct": _queda_pct(len(vigente), len(proposta)),
        "resumo": {
            "incluidos": _resumo_recorte(tabela, incluidos, k_minimo),
            "alterados": _resumo_recorte(tabela, alterados, k_minimo),
            "ausentes": _resumo_recorte(tabela, ausentes, k_minimo),
        },
    }


def _inserir_linhas(con: psycopg.Connection, tabela: str, carga_id: int, registros: list[dict[str, Any]]) -> None:
    with con.cursor() as cur:
        if tabela == "clientes_publicos":
            cur.executemany(
                "INSERT INTO referencia.cliente_publico (carga_id, linha, cnpj, razao_social, esfera, uf, municipio) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [(carga_id, r["linha"], r["cnpj"], r["razao_social"], r["esfera"], r["uf"], r["municipio"])
                 for r in registros],
            )  # fmt: skip
        else:
            cur.executemany(
                "INSERT INTO referencia.fornecedor (carga_id, linha, cnpj, razao_social, regime, percentual_compras) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                [(carga_id, r["linha"], r["cnpj"], r["razao_social"], r["regime"], r["percentual_compras"])
                 for r in registros],
            )  # fmt: skip


def carregar(
    con: psycopg.Connection,
    armazenamento: Armazenamento,
    *,
    tabela: str,
    conteudo: bytes,
    nome_arquivo: str,
    ator: str,
    agora: datetime,
    administradoras: frozenset[str] | None = None,
    k_minimo: int | None = None,
    origem: str = "cli",
) -> int:
    """Valida o CSV e grava a carga como proposta (ou rejeitada). Devolve o id da carga.

    `k_minimo` ausente = `PAINEL_REFERENCIA_RESUMO_K_MINIMO` (a mesma supressão do resumo para a IA)."""
    if tabela not in csv_contrato.TABELAS:
        raise CargaInvalida(f"Tabela desconhecida: {tabela!r}. Use uma de: {', '.join(csv_contrato.TABELAS)}")
    if agora.tzinfo is None:
        raise CargaInvalida("`agora` precisa ter fuso horário (armazenamento em UTC)")
    # também garante que a chamada está fora de transação: a carga confirma a própria (dentro de outra viraria
    # savepoint sem commit)
    autorizar_carga(con, ator, administradoras=administradoras)
    k = resumo.k_minimo_configurado() if k_minimo is None else k_minimo

    leitura = csv_contrato.ler(tabela, conteudo)
    resultado = "rejeitada" if leitura.rejeitada else "aguardando_aprovacao"
    pendencias = 0 if leitura.rejeitada else csv_contrato.pendencias_de(tabela, leitura.registros)
    hash_conteudo = calcular_sha256(conteudo)
    # carga rejeitada inteira (cabeçalho errado, arquivo sem cabeçalho, grande demais...) não guarda o original:
    # pode ser qualquer arquivo com dados pessoais enviado por engano. Ficam só o SHA-256 e o tamanho.
    guardar_original = not leitura.rejeitada

    with con.transaction():
        _travar(con, tabela)
        arquivo = (
            armazenamento.salvar(con, conteudo, tipo_mime="text/csv", nome_original=nome_arquivo)
            if guardar_original
            else None
        )
        comparacao = {} if leitura.rejeitada else comparar(con, tabela, leitura.registros, k_minimo=k)
        numero = con.execute(
            "SELECT coalesce(max(numero), 0) + 1 AS n FROM referencia.carga WHERE tabela = %s", (tabela,)
        ).fetchone()
        numero = numero["n"] if isinstance(numero, dict) else numero[0]
        linha = con.execute(
            """INSERT INTO referencia.carga (tabela, numero, origem, arquivo_sha256, conteudo_sha256,
                 conteudo_tamanho, nome_arquivo, codificacao, separador, resultado, motivo_rejeicao, linhas_lidas,
                 aceitas, rejeitadas, pendencias, avisos, comparacao, autor, criado_em)
               VALUES (%s, %s, 'csv', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                tabela, numero, arquivo, hash_conteudo, len(conteudo), nome_arquivo, leitura.codificacao,
                leitura.separador, resultado,
                leitura.motivo_rejeicao, leitura.linhas_lidas, len(leitura.registros), leitura.linhas_rejeitadas,
                pendencias, Jsonb(leitura.avisos), Jsonb(comparacao), ator.strip(), agora,
            ),
        ).fetchone()  # fmt: skip
        carga_id = linha["id"] if isinstance(linha, dict) else linha[0]
        if leitura.registros:
            _inserir_linhas(con, tabela, carga_id, leitura.registros)
        if leitura.erros:
            with con.cursor() as cur:
                cur.executemany(
                    "INSERT INTO referencia.carga_erro (carga_id, linha, coluna, codigo, mensagem) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    [(carga_id, e.linha, e.coluna, e.codigo, e.mensagem) for e in leitura.erros],
                )
        contagens = {
            "linhas_lidas": leitura.linhas_lidas,
            "aceitas": len(leitura.registros),
            "rejeitadas": leitura.linhas_rejeitadas,
            "pendencias": pendencias,
        }
        auditoria.registrar(
            con,
            ator=ator,
            tipo_ator="pessoa",
            entidade="referencia.carga",
            entidade_id=str(carga_id),
            operacao="upload",
            antes=None,
            depois={
                "tabela": tabela,
                "numero": numero,
                "sha256": hash_conteudo,
                "resultado": resultado,
                **contagens,
                **{k: comparacao[k] for k in ("incluidos", "alterados", "ausentes", "queda_pct") if k in comparacao},
            },
            justificativa="upload de tabela de referência (proposta; só vale depois de aprovada)",
            origem=origem,
        )
        eventos.publicar(
            con,
            ReferenciaCargaRecebida(
                tabela=tabela,  # type: ignore[arg-type]
                carga_id=carga_id,
                resultado=resultado,  # type: ignore[arg-type]
                aceitas=contagens["aceitas"],
                rejeitadas=contagens["rejeitadas"],
                pendencias=pendencias,
            ),
            origem=ORIGEM_EVENTO,
            chave_agrupamento=f"carga:{tabela}",
        )
    nivel = logging.WARNING if leitura.rejeitada else logging.INFO
    log.log(
        nivel,
        "carga de referência recebida",
        extra={"tabela": tabela, "carga_id": carga_id, "numero": numero, "resultado": resultado, **contagens},
    )
    return carga_id


def decidir(
    con: psycopg.Connection,
    *,
    carga_id: int,
    decisao: Literal["aprovada", "recusada"],
    ator: str,
    justificativa: str,
    remover_ausentes: bool = False,
    confirmar_queda: bool = False,
    agora: datetime,
    administradoras: frozenset[str] | None = None,
    limite_queda_pct: float | None = None,
    origem: str = "cli",
) -> None:
    """Aprova ou recusa uma proposta de carga (Princípio 3: administradora + justificativa)."""
    if decisao not in ("aprovada", "recusada"):
        raise CargaInvalida("A decisão precisa ser `aprovada` ou `recusada`.")
    if agora.tzinfo is None:
        raise CargaInvalida("`agora` precisa ter fuso horário (armazenamento em UTC)")
    exigir_texto_livre_seguro(ator=ator, justificativa=justificativa)
    exigir_administradora(con, ator, "decidir cargas de referência", lista=administradoras)
    if not (justificativa and justificativa.strip()):
        raise CargaInvalida("A decisão sobre a carga exige justificativa.")
    if decisao == "recusada" and remover_ausentes:
        raise CargaInvalida("`remover os ausentes` só vale para carga aprovada.")
    limite = limite_queda_configurado() if limite_queda_pct is None else limite_queda_pct

    with con.transaction():
        with con.cursor(row_factory=dict_row) as cur:
            carga = cur.execute(
                "SELECT id, tabela, numero, resultado, aceitas, rejeitadas, pendencias FROM referencia.carga "
                "WHERE id = %s",
                (carga_id,),
            ).fetchone()
        if carga is None:
            raise CargaInexistente(f"Carga {carga_id} não existe.")
        tabela = carga["tabela"]
        _travar(con, tabela)
        if carga["resultado"] == "rejeitada":
            raise CargaInvalida(f"A carga {carga_id} foi rejeitada na validação e não pode ser decidida; envie um novo arquivo.")
        ja = con.execute("SELECT 1 FROM referencia.carga_aprovacao WHERE carga_id = %s", (carga_id,)).fetchone()
        if ja is not None:
            raise CargaInvalida(f"A carga {carga_id} já foi decidida.")
        if remover_ausentes and carga["rejeitadas"] > 0:
            # os CNPJs das linhas rejeitadas não entraram na carga e seriam apagados da vigente como "ausentes"
            raise CargaInvalida(
                f"A carga tem {carga['rejeitadas']} linha(s) rejeitada(s); corrija o arquivo e envie de novo antes "
                "de remover ausentes."
            )

        vigentes_antes = _contar_vigentes(con, tabela)
        queda = 0.0
        ausentes = 0
        if decisao == "aprovada":
            mais_nova = con.execute(
                "SELECT 1 FROM referencia.carga_aprovada WHERE tabela = %s AND numero > %s",
                (tabela, carga["numero"]),
            ).fetchone()
            if mais_nova is not None:
                raise CargaInvalida(
                    f"Já existe carga mais recente de {tabela} aprovada; a carga {carga_id} ficou desatualizada. "
                    "Recuse-a e envie o arquivo de novo, se ainda valer."
                )
            queda = _queda_pct(vigentes_antes, carga["aceitas"])
            ausentes = _contar_ausentes(con, tabela, carga_id)
            if not confirmar_queda:
                if queda > limite:
                    raise CargaInvalida(
                        f"A proposta tem {_fmt(queda)}% menos registros que a vigente ({carga['aceitas']} contra "
                        f"{vigentes_antes}), acima do limite de {_fmt(limite)}%. Para aprovar, confirme a queda "
                        "explicitamente (--confirmar-queda)."
                    )
                if remover_ausentes:
                    raise CargaInvalida(
                        f"Remover os ausentes tira {ausentes} registro(s) da vigente. Para aprovar, confirme "
                        "explicitamente (--confirmar-queda)."
                    )

        con.execute(
            """INSERT INTO referencia.carga_aprovacao (carga_id, decisao, remover_ausentes, confirmou_queda, autor,
                 justificativa, criado_em) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (carga_id, decisao, remover_ausentes, bool(confirmar_queda and decisao == "aprovada"), ator.strip(),
             justificativa.strip(), agora),
        )  # fmt: skip
        vigentes_depois = _contar_vigentes(con, tabela)
        auditoria.registrar(
            con,
            ator=ator,
            tipo_ator="pessoa",
            entidade="referencia.carga",
            entidade_id=str(carga_id),
            operacao="aprovacao" if decisao == "aprovada" else "recusa",
            antes={"tabela": tabela, "numero": carga["numero"], "situacao": "aguardando_aprovacao",
                   "vigentes": vigentes_antes},
            depois={"tabela": tabela, "numero": carga["numero"], "situacao": decisao, "vigentes": vigentes_depois,
                    "remover_ausentes": remover_ausentes, "confirmou_queda": bool(confirmar_queda),
                    "queda_pct": queda, "ausentes": ausentes},
            justificativa=justificativa.strip(),
            origem=origem,
        )  # fmt: skip
        eventos.publicar(
            con,
            ReferenciaCargaDecidida(
                tabela=tabela,
                carga_id=carga_id,
                decisao=decisao,
                remover_ausentes=remover_ausentes,
                aceitas=carga["aceitas"],
                rejeitadas=carga["rejeitadas"],
                pendencias=carga["pendencias"],
                vigentes_antes=vigentes_antes,
                vigentes_depois=vigentes_depois,
            ),
            origem=ORIGEM_EVENTO,
            chave_agrupamento=f"carga:{tabela}",
        )
    log.info(
        "carga de referência decidida",
        extra={"tabela": tabela, "carga_id": carga_id, "decisao": decisao, "remover_ausentes": remover_ausentes,
               "vigentes_antes": vigentes_antes, "vigentes_depois": vigentes_depois},
    )  # fmt: skip


def _contar_vigentes(con: psycopg.Connection, tabela: str) -> int:
    linha = con.execute(f"SELECT count(*) AS n FROM {_VISAO[tabela]}").fetchone()
    return linha["n"] if isinstance(linha, dict) else linha[0]


def _contar_ausentes(con: psycopg.Connection, tabela: str, carga_id: int) -> int:
    linha = con.execute(
        f"SELECT count(*) AS n FROM {_VISAO[tabela]} v WHERE NOT EXISTS "
        f"(SELECT 1 FROM {_TABELA_LINHAS[tabela]} x WHERE x.carga_id = %s AND x.cnpj = v.cnpj)",
        (carga_id,),
    ).fetchone()
    return linha["n"] if isinstance(linha, dict) else linha[0]


def _fmt(valor: float) -> str:
    return f"{valor:.1f}".replace(".", ",")


def listar(con: psycopg.Connection, tabela: str | None = None, limite: int = 50) -> list[dict[str, Any]]:
    """Histórico de cargas (sem linhas): autor, data, hash, contagens e decisão."""
    with con.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            """SELECT c.id, c.tabela, c.numero, c.origem, c.arquivo_sha256, c.conteudo_sha256, c.conteudo_tamanho,
                      c.nome_arquivo, c.codificacao,
                      c.separador, c.resultado, c.motivo_rejeicao, c.linhas_lidas, c.aceitas, c.rejeitadas,
                      c.pendencias, c.avisos, c.comparacao, c.autor, c.criado_em,
                      a.decisao, a.remover_ausentes, a.confirmou_queda, a.autor AS decidida_por,
                      a.justificativa AS justificativa_decisao, a.criado_em AS decidida_em
               FROM referencia.carga c LEFT JOIN referencia.carga_aprovacao a ON a.carga_id = c.id
               WHERE (%(t)s::text IS NULL OR c.tabela = %(t)s)
               ORDER BY c.id DESC LIMIT %(l)s""",
            {"t": tabela, "l": limite},
        ).fetchall()


def erros(con: psycopg.Connection, carga_id: int) -> list[dict[str, Any]]:
    """Relatório da carga: erros por linha (mensagens sem CNPJ)."""
    with con.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            "SELECT linha, coluna, codigo, mensagem FROM referencia.carga_erro WHERE carga_id = %s ORDER BY id",
            (carga_id,),
        ).fetchall()
