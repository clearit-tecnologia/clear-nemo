"""Mapa de Benefícios da Zona Franca (spec 003 §5.2, plano 003 §5.2, ADR-30; MAP-01).

- Cada benefício tem código estável (`referencia.beneficio`) e versões imutáveis (`beneficio_versao`).
- Mudança de status só por administradora, com justificativa e evidência de item **oficial** (Princípio 1),
  exceto voltar para `em_duvida`. O trecho da evidência é conferido no texto extraído do item; item sem
  extração bem-sucedida é aceito com a marca `sem_extracao` (D003-11).
- `substituido` exige o substituto: existente ou cadastrado na mesma transação (nasce `em_duvida`). Não pode
  haver autossubstituição nem ciclo.
- A IA (005) só **sugere** (`registrar_sugestao`); a sugestão fica pendente até uma administradora decidir
  (Princípio 3). Aceitar passa pelas mesmas regras da mudança de status.
- Cadastro de benefício avulso por administradora (D003-06): `origem = cadastro`, `em_duvida`.
- A revisão do Mapa (`referencia.mapa_revisao`) é o número de versões gravadas: cresce a cada mudança.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Annotated, Any, Literal, get_args
from uuid import UUID

import psycopg
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from painel.nucleo import auditoria, eventos
from painel.nucleo import texto as ntexto
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.eventos.esquemas import MapaStatusAlterado, MapaSugestaoDecidida, MapaSugestaoRegistrada
from painel.referencia.acesso import exigir_administradora, exigir_texto_livre_seguro
from painel.referencia.perfil import UF, traduzir_erro

Status = Literal["mantido", "alterado", "extinto", "substituido", "em_duvida"]
STATUS: tuple[str, ...] = get_args(Status)
BASE_LEGAL_A_PREENCHER = "a preencher pelo fiscal"
TRAVA_MAPA = 727_032  # pg_advisory_xact_lock: uma mudança do Mapa por vez (revisão monotônica sem buracos)
ENTIDADE = "referencia.beneficio"
_DECISOES = {"aceitar": "aceita", "aceita": "aceita", "recusar": "recusada", "recusada": "recusada"}


class MapaInvalido(ValueError):
    pass


class EvidenciaInvalida(MapaInvalido):
    pass


class BeneficioInexistente(LookupError):
    pass


class SugestaoInexistente(LookupError):
    pass


class SugestaoJaDecidida(MapaInvalido):
    pass


# ---- dados de entrada (substituto novo, cadastro, semente) --------------------------------------

Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Codigo = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z][a-z0-9_]*$")]


class DadosBeneficio(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    codigo: Codigo
    nome: Texto
    tributo: Texto
    operacao: Texto
    regiao: Annotated[list[UF], Field(min_length=1)]
    base_legal: Texto = BASE_LEGAL_A_PREENCHER


def validar_dados(dados: dict[str, Any], *, prefixo: str = "") -> DadosBeneficio:
    try:
        return DadosBeneficio.model_validate(dados)
    except ValidationError as erro:
        raise MapaInvalido(
            "Dados do benefício inválidos: " + "; ".join(prefixo + m for e in erro.errors() for m in traduzir_erro(e))
        ) from None


# ---- leitura ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class BeneficioVigente:
    codigo: str
    nome: str
    tributo: str
    operacao: str
    regiao: tuple[str, ...]
    status: str
    base_legal: str
    substituido_por: str | None
    evidencia_verificada: str | None


@dataclass(frozen=True)
class MapaVigente:
    revisao: int
    sha256: str
    beneficios: tuple[BeneficioVigente, ...]

    @property
    def codigos(self) -> frozenset[str]:
        return frozenset(b.codigo for b in self.beneficios)


def mapa_vigente(con: psycopg.Connection) -> MapaVigente:
    """Mapa vigente para a 005 (códigos como enum de `beneficios_afetados`) e para as telas."""
    linhas = con.execute("SELECT * FROM referencia.beneficio_vigente ORDER BY codigo").fetchall()
    beneficios = tuple(
        BeneficioVigente(
            codigo=r["codigo"],
            nome=r["nome"],
            tributo=r["tributo"],
            operacao=r["operacao"],
            regiao=tuple(r["regiao"]),
            status=r["status"],
            base_legal=r["base_legal"],
            substituido_por=r["substituido_por_codigo"],
            evidencia_verificada=r["evidencia_verificada"],
        )
        for r in linhas
    )
    revisao = con.execute("SELECT revisao FROM referencia.mapa_revisao").fetchone()["revisao"]
    canonico = json.dumps(
        [asdict(b) for b in beneficios],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return MapaVigente(revisao=revisao, sha256=hashlib.sha256(canonico).hexdigest(), beneficios=beneficios)


def _vigente(con: psycopg.Connection, codigo: str) -> dict[str, Any]:
    linha = con.execute("SELECT * FROM referencia.beneficio_vigente WHERE codigo = %s", (codigo,)).fetchone()
    if linha is None:
        raise BeneficioInexistente(f"Benefício desconhecido no Mapa: '{codigo}'")
    return linha


def _revisao(con: psycopg.Connection) -> int:
    return con.execute("SELECT revisao FROM referencia.mapa_revisao").fetchone()["revisao"]


def _estado(linha: dict[str, Any]) -> dict[str, Any]:
    """Estado auditado de uma versão (sem dado de terceiros)."""
    return {
        "numero": linha["numero"],
        "nome": linha["nome"],
        "tributo": linha["tributo"],
        "operacao": linha["operacao"],
        "regiao": list(linha["regiao"]),
        "base_legal": linha["base_legal"],
        "status": linha["status"],
        "substituido_por": linha.get("substituido_por_codigo"),
        "evidencia_item_id": str(linha["evidencia_item_id"]) if linha["evidencia_item_id"] else None,
        "evidencia_trecho": linha["evidencia_trecho"],
        "evidencia_verificada": linha["evidencia_verificada"],
        "sugestao_id": str(linha["sugestao_id"]) if linha["sugestao_id"] else None,
    }


# ---- gravação comum ---------------------------------------------------------------------------


def _inserir_versao(con: psycopg.Connection, **campos: Any) -> dict[str, Any]:
    linha = con.execute(
        """INSERT INTO referencia.beneficio_versao (beneficio_id, numero, versao_anterior_id, nome, tributo, operacao,
             regiao, base_legal, status, substituido_por_id, evidencia_item_id, evidencia_trecho,
             evidencia_verificada, sugestao_id, origem, autor, justificativa)
           VALUES (%(beneficio_id)s, %(numero)s, %(versao_anterior_id)s, %(nome)s, %(tributo)s, %(operacao)s,
             %(regiao)s, %(base_legal)s, %(status)s, %(substituido_por_id)s, %(evidencia_item_id)s,
             %(evidencia_trecho)s, %(evidencia_verificada)s, %(sugestao_id)s, %(origem)s, %(autor)s,
             %(justificativa)s)
           RETURNING id""",
        campos,
    ).fetchone()
    return con.execute(
        "SELECT * FROM referencia.beneficio_vigente WHERE id = %s", (linha["id"],)
    ).fetchone()


def criar_beneficio(
    con: psycopg.Connection,
    dados: DadosBeneficio,
    *,
    origem_beneficio: Literal["semente", "substituto", "cadastro"],
    ator: str,
    tipo_ator: Literal["pessoa", "sistema"],
    justificativa: str,
    origem: str,
) -> dict[str, Any]:
    """Benefício novo, versão 1 `em_duvida`, com auditoria e evento. Exige transação aberta pelo chamador."""
    if con.execute("SELECT 1 FROM referencia.beneficio WHERE codigo = %s", (dados.codigo,)).fetchone():
        raise MapaInvalido(f"Já existe benefício com o código '{dados.codigo}'")
    beneficio_id = con.execute(
        "INSERT INTO referencia.beneficio (codigo, origem) VALUES (%s, %s) RETURNING id",
        (dados.codigo, origem_beneficio),
    ).fetchone()["id"]
    nova = _inserir_versao(
        con,
        beneficio_id=beneficio_id,
        numero=1,
        versao_anterior_id=None,
        nome=dados.nome,
        tributo=dados.tributo,
        operacao=dados.operacao,
        regiao=list(dados.regiao),
        base_legal=dados.base_legal,
        status="em_duvida",
        substituido_por_id=None,
        evidencia_item_id=None,
        evidencia_trecho=None,
        evidencia_verificada=None,
        sugestao_id=None,
        origem="semente" if origem_beneficio == "semente" else "humano",
        autor=ator.strip(),
        justificativa=justificativa.strip(),
    )
    auditoria.registrar(
        con,
        ator=ator,
        tipo_ator=tipo_ator,
        entidade=ENTIDADE,
        entidade_id=dados.codigo,
        operacao=f"criar_{origem_beneficio}",
        antes=None,
        depois=_estado(nova),
        justificativa=justificativa.strip(),
        origem=origem,
    )
    eventos.publicar(
        con,
        MapaStatusAlterado(
            beneficio_codigo=dados.codigo,
            status_anterior=None,
            status_novo="em_duvida",
            substituido_por_codigo=None,
            revisao=_revisao(con),
            sugestao_id=None,
        ),
        origem="referencia",
    )
    return nova


def _conferir_evidencia(
    con: psycopg.Connection, armazenamento: Armazenamento, item_id: UUID, trecho: str
) -> Literal["sim", "sem_extracao"]:
    item = con.execute("SELECT papel FROM coleta.item WHERE id = %s", (str(item_id),)).fetchone()
    if item is None:
        raise EvidenciaInvalida(f"O item da evidência não existe: {item_id}")
    if item["papel"] != "oficial":
        raise EvidenciaInvalida(
            "O item da evidência é de fonte complementar (notícia ou proposição). Só fonte oficial fundamenta "
            "mudança no Mapa de Benefícios (Princípio 1)."
        )
    if len(ntexto.normalizar_para_comparacao(trecho)) < 8:
        raise EvidenciaInvalida("O trecho da evidência é curto demais para provar algo (mínimo de 8 caracteres).")
    ext = con.execute(
        """SELECT texto_sha256 FROM classificacao.extracao WHERE item_id = %s AND resultado = 'sucesso'
           ORDER BY id DESC LIMIT 1""",
        (str(item_id),),
    ).fetchone()
    if ext is None:
        return "sem_extracao"  # D003-11: aceito com marca e destaque na tela
    dados = json.loads(armazenamento.abrir(ext["texto_sha256"]))
    texto = "\n".join(p["texto"] for p in dados["paginas"])
    if not ntexto.contem_trecho(texto, trecho):
        raise EvidenciaInvalida(
            "O trecho informado não foi encontrado no texto extraído do item. Copie o trecho literal da norma "
            "(D003-11)."
        )
    return "sim"


def _tem_ciclo(con: psycopg.Connection, beneficio_id: UUID, substituto_id: UUID) -> bool:
    """Segue a cadeia `substituido_por` a partir do substituto; voltar ao benefício = ciclo."""
    atual: UUID | None = substituto_id
    vistos: set[UUID] = set()
    while atual is not None and atual not in vistos:
        if atual == beneficio_id:
            return True
        vistos.add(atual)
        linha = con.execute(
            "SELECT substituido_por_id FROM referencia.beneficio_vigente WHERE beneficio_id = %s", (atual,)
        ).fetchone()
        atual = linha["substituido_por_id"] if linha else None
    return atual is not None


def _aplicar_status(
    con: psycopg.Connection,
    armazenamento: Armazenamento,
    *,
    codigo: str,
    status: str,
    ator: str,
    justificativa: str,
    evidencia_item_id: UUID | None,
    evidencia_trecho: str | None,
    substituido_por: str | None,
    substituto_novo: dict[str, Any] | None,
    base_legal: str | None,
    sugestao_id: UUID | None,
    origem: str,
) -> dict[str, Any]:
    """Grava a nova versão do benefício. Exige transação aberta e a trava do Mapa."""
    atual = _vigente(con, codigo)
    tem_evidencia = evidencia_item_id is not None or bool(evidencia_trecho and evidencia_trecho.strip())
    if tem_evidencia and (evidencia_item_id is None or not (evidencia_trecho and evidencia_trecho.strip())):
        raise EvidenciaInvalida("A evidência precisa do item oficial e do trecho da norma, os dois.")

    # substituto
    substituto_id: UUID | None = None
    substituto_codigo: str | None = None
    if status == "substituido":
        if (substituido_por is None) == (substituto_novo is None):
            raise MapaInvalido(
                "Para marcar como 'substituido', indique o benefício substituto: um existente ou um novo "
                "(não os dois)."
            )
    elif substituido_por is not None or substituto_novo is not None:
        raise MapaInvalido("Substituto só se indica quando o status é 'substituido'.")
    if substituido_por is not None:
        substituto_codigo = substituido_por.strip()
        if substituto_codigo == codigo:
            raise MapaInvalido("Um benefício não pode substituir a si mesmo.")
        substituto_id = _vigente(con, substituto_codigo)["beneficio_id"]
        if _tem_ciclo(con, atual["beneficio_id"], substituto_id):
            raise MapaInvalido(
                f"'{substituto_codigo}' já é (direta ou indiretamente) substituído por '{codigo}'; "
                "a substituição formaria um ciclo."
            )

    nova_base_legal = base_legal.strip() if base_legal and base_legal.strip() else atual["base_legal"]
    mudou_status = status != atual["status"] or (
        status == "substituido" and (substituto_novo is not None or substituto_id != atual["substituido_por_id"])
    )
    if mudou_status and status != "em_duvida" and not tem_evidencia:
        raise EvidenciaInvalida(
            f"Mudar o status para '{status}' exige evidência de fonte oficial: o item e o trecho da norma "
            "(Princípio 1)."
        )
    if tem_evidencia:
        verificada = _conferir_evidencia(con, armazenamento, evidencia_item_id, evidencia_trecho)
        ev_item, ev_trecho = evidencia_item_id, evidencia_trecho.strip()
    elif not mudou_status and status != "em_duvida":
        # só a base legal mudou: a evidência anterior continua valendo (plano 003 §5.2)
        ev_item, ev_trecho, verificada = (
            atual["evidencia_item_id"],
            atual["evidencia_trecho"],
            atual["evidencia_verificada"],
        )
    else:
        ev_item, ev_trecho, verificada = None, None, None
    if not mudou_status and not tem_evidencia and nova_base_legal == atual["base_legal"]:
        raise MapaInvalido(f"Nada a alterar: '{codigo}' já está como '{status}' com a mesma base legal.")

    if substituto_novo is not None:
        dados = validar_dados(substituto_novo, prefixo="substituto_novo.")
        if dados.codigo == codigo:
            raise MapaInvalido("Um benefício não pode substituir a si mesmo.")
        novo = criar_beneficio(
            con,
            dados,
            origem_beneficio="substituto",
            ator=ator,
            tipo_ator="pessoa",
            justificativa=justificativa,
            origem=origem,
        )
        substituto_id, substituto_codigo = novo["beneficio_id"], dados.codigo

    nova = _inserir_versao(
        con,
        beneficio_id=atual["beneficio_id"],
        numero=atual["numero"] + 1,
        versao_anterior_id=atual["id"],
        nome=atual["nome"],
        tributo=atual["tributo"],
        operacao=atual["operacao"],
        regiao=list(atual["regiao"]),
        base_legal=nova_base_legal,
        status=status,
        substituido_por_id=substituto_id,
        evidencia_item_id=str(ev_item) if ev_item else None,
        evidencia_trecho=ev_trecho,
        evidencia_verificada=verificada,
        sugestao_id=str(sugestao_id) if sugestao_id else None,
        origem="humano",
        autor=ator.strip(),
        justificativa=justificativa.strip(),
    )
    auditoria.registrar(
        con,
        ator=ator,
        tipo_ator="pessoa",
        entidade=ENTIDADE,
        entidade_id=codigo,
        operacao="mudar_status",
        antes=_estado(atual),
        depois=_estado(nova),
        justificativa=justificativa.strip(),
        origem=origem,
    )
    eventos.publicar(
        con,
        MapaStatusAlterado(
            beneficio_codigo=codigo,
            status_anterior=atual["status"],
            status_novo=status,
            substituido_por_codigo=nova["substituido_por_codigo"],
            revisao=_revisao(con),
            sugestao_id=str(sugestao_id) if sugestao_id else None,
        ),
        origem="referencia",
    )
    return nova


def _exigir_justificativa(justificativa: str | None, acao: str) -> None:
    if not justificativa or not justificativa.strip():
        raise MapaInvalido(f"Informe a justificativa para {acao} (obrigatória).")


# ---- serviços públicos ------------------------------------------------------------------------


def mudar_status(
    con: psycopg.Connection,
    armazenamento: Armazenamento,
    *,
    codigo: str,
    status: Status,
    ator: str,
    justificativa: str,
    evidencia_item_id: UUID | None = None,
    evidencia_trecho: str | None = None,
    substituido_por: str | None = None,
    substituto_novo: dict[str, Any] | None = None,
    base_legal: str | None = None,
    sugestao_id: UUID | None = None,
    administradoras: frozenset[str] | None = None,
    origem: str = "cli",
) -> int:
    """Muda o status (ou a base legal) de um benefício e devolve a **revisão do Mapa** depois da mudança.

    Com `sugestao_id`, a mudança é a aceitação dessa sugestão pendente (a decisão `aceita` é gravada junto); o
    `status` precisa ser o sugerido (para outro status, recuse a sugestão e mude o status sem ela).
    Chame fora de transação (a recusa de acesso é auditada na hora).
    """
    exigir_texto_livre_seguro(ator=ator, justificativa=justificativa)
    exigir_administradora(con, ator, "alterar o Mapa de Benefícios", lista=administradoras)
    _exigir_justificativa(justificativa, "mudar o status do benefício")
    if status not in STATUS:
        raise MapaInvalido(f"Status desconhecido: '{status}'. Use um destes: {', '.join(STATUS)}")
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(%s)", (TRAVA_MAPA,))
        sugestao = _sugestao_pendente(con, sugestao_id) if sugestao_id is not None else None
        if sugestao is not None and sugestao["beneficio_codigo"] != codigo:
            raise MapaInvalido(
                f"A sugestão {sugestao_id} é sobre '{sugestao['beneficio_codigo']}', não sobre '{codigo}'."
            )
        if sugestao is not None and sugestao["status_sugerido"] != status:
            raise MapaInvalido(
                f"A sugestão {sugestao_id} propõe '{sugestao['status_sugerido']}', não '{status}'. Para aplicar outro "
                "status, recuse a sugestão e mude o status sem ela."
            )
        nova = _aplicar_status(
            con,
            armazenamento,
            codigo=codigo,
            status=status,
            ator=ator,
            justificativa=justificativa,
            evidencia_item_id=evidencia_item_id,
            evidencia_trecho=evidencia_trecho,
            substituido_por=substituido_por,
            substituto_novo=substituto_novo,
            base_legal=base_legal,
            sugestao_id=sugestao_id,
            origem=origem,
        )
        if sugestao is not None:
            _gravar_decisao(con, sugestao, "aceita", nova["id"], ator=ator, justificativa=justificativa, origem=origem)
        return _revisao(con)


def cadastrar_beneficio(
    con: psycopg.Connection,
    *,
    codigo: str,
    nome: str,
    tributo: str,
    operacao: str,
    regiao: list[str],
    ator: str,
    justificativa: str,
    base_legal: str | None = None,
    administradoras: frozenset[str] | None = None,
    origem: str = "cli",
) -> UUID:
    """Cadastro avulso por administradora (D003-06): `origem = cadastro`, `em_duvida`."""
    exigir_texto_livre_seguro(ator=ator, justificativa=justificativa)
    exigir_administradora(con, ator, "cadastrar benefício no Mapa", lista=administradoras)
    _exigir_justificativa(justificativa, "cadastrar o benefício")
    dados = validar_dados(
        {
            "codigo": codigo,
            "nome": nome,
            "tributo": tributo,
            "operacao": operacao,
            "regiao": list(regiao),
            "base_legal": base_legal or BASE_LEGAL_A_PREENCHER,
        }
    )
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(%s)", (TRAVA_MAPA,))
        nova = criar_beneficio(
            con,
            dados,
            origem_beneficio="cadastro",
            ator=ator,
            tipo_ator="pessoa",
            justificativa=justificativa,
            origem=origem,
        )
    return nova["beneficio_id"]


def registrar_sugestao(
    con: psycopg.Connection,
    *,
    beneficio_codigo: str,
    status_sugerido: Status,
    trecho: str,
    diagnostico_id: UUID | None,
    item_id: UUID,
) -> UUID:
    """Interface da 005: registra a sugestão da IA, **sem** mudar o status (Princípio 3).

    `item_id` (o item da norma que a IA leu) é obrigatório: sem ele a sugestão não teria evidência para ser
    aceita. Roda na transação de quem chamou (o diagnóstico); se não houver, abre uma.
    """
    if status_sugerido not in STATUS:
        raise MapaInvalido(f"Status sugerido desconhecido: '{status_sugerido}'")
    if item_id is None:
        raise MapaInvalido("A sugestão precisa do item da norma (item_id) que a fundamenta")
    if not trecho or not trecho.strip():
        raise MapaInvalido("A sugestão precisa do trecho da norma que a fundamenta")
    with con.transaction():
        beneficio = con.execute(
            "SELECT id FROM referencia.beneficio WHERE codigo = %s", (beneficio_codigo,)
        ).fetchone()
        if beneficio is None:
            raise BeneficioInexistente(f"Benefício desconhecido no Mapa: '{beneficio_codigo}'")
        sugestao_id = con.execute(
            """INSERT INTO referencia.sugestao_beneficio (beneficio_id, status_sugerido, trecho, diagnostico_id,
                 item_id) VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (
                beneficio["id"],
                status_sugerido,
                trecho.strip(),
                str(diagnostico_id) if diagnostico_id else None,
                str(item_id),
            ),
        ).fetchone()["id"]
        eventos.publicar(
            con,
            MapaSugestaoRegistrada(
                sugestao_id=str(sugestao_id), beneficio_codigo=beneficio_codigo, status_sugerido=status_sugerido
            ),
            origem="referencia",
        )
    return sugestao_id


def _sugestao_pendente(con: psycopg.Connection, sugestao_id: UUID) -> dict[str, Any]:
    linha = con.execute(
        """SELECT s.*, b.codigo AS beneficio_codigo, d.decisao
           FROM referencia.sugestao_beneficio s JOIN referencia.beneficio b ON b.id = s.beneficio_id
           LEFT JOIN referencia.decisao_sugestao d ON d.sugestao_id = s.id
           WHERE s.id = %s""",
        (str(sugestao_id),),
    ).fetchone()
    if linha is None:
        raise SugestaoInexistente(f"Sugestão desconhecida: {sugestao_id}")
    if linha["decisao"] is not None:
        raise SugestaoJaDecidida(f"A sugestão {sugestao_id} já foi decidida ({linha['decisao']}).")
    return linha


def _gravar_decisao(
    con: psycopg.Connection,
    sugestao: dict[str, Any],
    decisao: Literal["aceita", "recusada"],
    beneficio_versao_id: int | None,
    *,
    ator: str,
    justificativa: str,
    origem: str,
) -> None:
    con.execute(
        """INSERT INTO referencia.decisao_sugestao (sugestao_id, decisao, beneficio_versao_id, autor, justificativa)
           VALUES (%s, %s, %s, %s, %s)""",
        (sugestao["id"], decisao, beneficio_versao_id, ator.strip(), justificativa.strip()),
    )
    auditoria.registrar(
        con,
        ator=ator,
        tipo_ator="pessoa",
        entidade="referencia.sugestao_beneficio",
        entidade_id=str(sugestao["id"]),
        operacao=f"sugestao_{decisao}",
        antes={"beneficio_codigo": sugestao["beneficio_codigo"], "status_sugerido": sugestao["status_sugerido"]},
        depois={"decisao": decisao, "beneficio_versao_id": beneficio_versao_id},
        justificativa=justificativa.strip(),
        origem=origem,
    )
    eventos.publicar(
        con,
        MapaSugestaoDecidida(
            sugestao_id=str(sugestao["id"]),
            beneficio_codigo=sugestao["beneficio_codigo"],
            status_sugerido=sugestao["status_sugerido"],
            decisao=decisao,
        ),
        origem="referencia",
    )


def decidir_sugestao(
    con: psycopg.Connection,
    armazenamento: Armazenamento,
    *,
    sugestao_id: UUID,
    decisao: Literal["aceitar", "recusar"],
    ator: str,
    justificativa: str,
    evidencia_item_id: UUID | None = None,
    evidencia_trecho: str | None = None,
    substituido_por: str | None = None,
    base_legal: str | None = None,
    administradoras: frozenset[str] | None = None,
    origem: str = "cli",
) -> None:
    """Aceitar = mudar para o status sugerido pelas mesmas regras de `mudar_status`. Recusar só registra a decisão.

    A evidência é a da sugestão (item + trecho); `evidencia_item_id` e `evidencia_trecho`, quando informados,
    substituem os da sugestão. Sugestão de `em_duvida` não exige evidência: só entra a que a administradora
    informar. Sugestão de `substituido` exige `substituido_por` (para criar um substituto novo, use
    `mudar_status(..., sugestao_id=...)` com `substituto_novo`). `base_legal` informada atualiza a do benefício.
    """
    exigir_texto_livre_seguro(ator=ator, justificativa=justificativa)
    exigir_administradora(con, ator, "decidir sugestão do Mapa de Benefícios", lista=administradoras)
    _exigir_justificativa(justificativa, "decidir a sugestão")
    if decisao not in _DECISOES:
        raise MapaInvalido(f"Decisão desconhecida: '{decisao}'. Use 'aceitar' ou 'recusar'.")
    final = _DECISOES[decisao]
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(%s)", (TRAVA_MAPA,))
        sugestao = _sugestao_pendente(con, sugestao_id)
        if final == "recusada":
            _gravar_decisao(con, sugestao, "recusada", None, ator=ator, justificativa=justificativa, origem=origem)
            return
        status = sugestao["status_sugerido"]
        if status == "substituido" and not (substituido_por and substituido_por.strip()):
            raise MapaInvalido(
                "A sugestão é de 'substituido': aceite indicando o substituto (substituido_por), ou pela mudança "
                "de status com sugestao_id para cadastrar um substituto novo."
            )
        informou_trecho = bool(evidencia_trecho and evidencia_trecho.strip())
        if status == "em_duvida":
            # voltar a em_duvida não exige evidência (Princípio 1): só entra a que a administradora informar
            ev_item, ev_trecho = evidencia_item_id, evidencia_trecho if informou_trecho else None
        else:
            ev_item = evidencia_item_id if evidencia_item_id is not None else sugestao["item_id"]
            ev_trecho = evidencia_trecho if informou_trecho else sugestao["trecho"]
        nova = _aplicar_status(
            con,
            armazenamento,
            codigo=sugestao["beneficio_codigo"],
            status=status,
            ator=ator,
            justificativa=justificativa,
            evidencia_item_id=ev_item,
            evidencia_trecho=ev_trecho,
            substituido_por=substituido_por,  # fora de `substituido`, _aplicar_status recusa
            substituto_novo=None,
            base_legal=base_legal,
            sugestao_id=sugestao_id,
            origem=origem,
        )
        _gravar_decisao(con, sugestao, "aceita", nova["id"], ator=ator, justificativa=justificativa, origem=origem)
