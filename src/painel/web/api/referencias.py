"""Tabelas de referência (003) na API: situação, resumo agregado para a IA, cargas de CSV (proposta, comparação e
decisão), pendências e registros vigentes.

Mesmos serviços das telas Jinja (`painel.referencia.cargas`, `consultas_web`, `resumo`); mesmas permissões: ler exige
`VER`; enviar e decidir carga, `UPLOAD_REFERENCIA` (CSRF no cabeçalho). Privacidade (Princípio 4; D003-14): `leitura`
vê só agregados; CNPJ, razão social (registros vigentes) e erros por linha só com `VER_REFERENCIA_INDIVIDUAL`.

Upload (`multipart/form-data`): a rota não declara `File`/`Form` (o FastAPI leria o corpo antes do `exige`);
`limite_corpo` roda antes de tudo (sem `Content-Length` → 411, acima de 5,5 MB → 413), depois o `exige` e só então o
formulário. O serviço de carga valida o CSV linha a linha.
"""

from __future__ import annotations

import logging
import re
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from starlette.datastructures import FormData, UploadFile

from painel.acesso.autorizacao import MENSAGEM_PERFIL, administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.referencia import cargas, consultas_web, csv_contrato, resumo
from painel.referencia.acesso import LIMITE_JUSTIFICATIVA, AcessoNegado, TextoLivreRecusado
from painel.referencia.fontes import FonteIndisponivel
from painel.web import presumidos
from painel.web.api import esquemas
from painel.web.api.erros import ErroValidacao as ErroValidacaoApi
from painel.web.banco import conexao
from painel.web.rotas import _formulario as f

log = logging.getLogger(__name__)
roteador = APIRouter(tags=["referências"])

MAX_ARQUIVO = csv_contrato.MAX_BYTES_PADRAO
# Corpo multipart = arquivo + campos + delimitadores: folga de 0,5 MiB sobre o limite do arquivo (como a tela).
MAX_CORPO_UPLOAD = MAX_ARQUIVO + 512 * 1024
LIMITE_REGISTROS = 500  # o mesmo padrão de `consultas_web.vigentes`
_NOME_ARQUIVO_PROIBIDO = re.compile(r"[\x00-\x1f\x7f/\\]")

# PRESUMIDO(003-d009-ufs): k mínimo e recortes por UF/esfera do resumo para a IA aguardam o fiscal (D003-09)
PRESUMIDO_RESUMO = "003-d009-ufs"
presumidos.registrar(
    PRESUMIDO_RESUMO,
    "Resumo para a IA por esfera, UF e regime, com contagens menores que 3 suprimidas; aguarda validação fiscal.",
)

# Rótulos das macros Jinja (`componentes/referencia.html`, `referencias/tabela.html`), agora na resposta da API.
ROTULOS_TABELA = {"clientes_publicos": "Clientes públicos", "fornecedores": "Fornecedores"}
CABECALHOS_TABELA = {
    "clientes_publicos": "cnpj,razao_social,esfera,uf,municipio",
    "fornecedores": "cnpj,razao_social,regime,percentual_compras",
}
SELOS_CARGA = {
    "aguardando_aprovacao": ("Aguardando aprovação", "aviso"),
    "rejeitada": ("Rejeitada na validação", "erro"),
    "aprovada": ("Aprovada", "ok"),
    "recusada": ("Recusada", "neutro"),
    "aceita": ("Aceita", "ok"),
}
ROTULOS_PENDENCIA = {
    "cliente_sem_esfera": "Cliente público sem esfera",
    "sem_esfera": "Cliente público sem esfera",
    "fornecedor_sem_regime": "Fornecedor sem regime",
    "sem_regime": "Fornecedor sem regime",
    "fornecedor_desconhecido": "Fornecedor com regime DESCONHECIDO",
    "regime_desconhecido": "Fornecedor com regime DESCONHECIDO",
    # tipo atual do serviço (`pendencias.TIPOS`): faltava no mapa Jinja, que mostrava o código cru
    "fornecedor_regime_desconhecido": "Fornecedor sem regime ou com regime DESCONHECIDO",
}
ROTULOS_ESFERA = {"UNIAO": "União", "ESTADO": "Estado", "DF": "Distrito Federal", "MUNICIPIO": "Município"}
ROTULOS_REGIME = {
    "SIMPLES": "Simples Nacional",
    "SIMPLES_HIBRIDO": "Simples híbrido",
    "REGULAR": "Regular",
    "MEI": "MEI",
    "DESCONHECIDO": "Desconhecido",
}

# Mensagens de sucesso (as mesmas de `render.MENSAGENS` das telas).
MSG_CARGA_RECEBIDA = "Carga recebida como proposta; ela só passa a valer depois de aprovada."
MSG_CARGA_REJEITADA = "Carga rejeitada na validação; corrija o arquivo e envie de novo."
MSG_CARGA_APROVADA = "Carga aprovada; a tabela vigente foi atualizada."
MSG_CARGA_RECUSADA = "Carga recusada; a tabela vigente não mudou."
MSG_CARGA_INEXISTENTE = "Carga inexistente."
MSG_FONTE = "Fonte das tabelas de referência indisponível."
MSG_ARMAZENAMENTO = "Armazenamento de arquivos não configurado (PAINEL_ARQUIVOS_DIR)."

_CORPO_CARGA = {
    "requestBody": {
        "required": True,
        "content": {"multipart/form-data": {"schema": esquemas.CorpoCargaReferencia.model_json_schema()}},
    }
}
_INDISPONIVEL = {503: {"model": esquemas.Erro, "description": "Fonte das tabelas de referência indisponível"}}
_INEXISTENTE = {404: {"model": esquemas.Erro, "description": "Carga inexistente"}}


def limite_corpo(request: Request) -> None:
    """Antes de qualquer leitura do corpo (e antes do `exige`)."""
    bruto = request.headers.get("content-length")
    if bruto is None:
        raise HTTPException(411, "Informe o tamanho do envio (Content-Length).")
    if not bruto.isdigit() or int(bruto) > MAX_CORPO_UPLOAD:
        raise HTTPException(413, "Arquivo grande demais.")


def _fonte(request: Request):
    return request.app.state.fonte


def _id(valor: str) -> int:
    if not valor.isdigit() or len(valor) > 18:
        raise HTTPException(404, MSG_CARGA_INEXISTENTE)
    return int(valor)


def _selo(valor: str | None) -> esquemas.SeloReferencia | None:
    if not valor:
        return None
    rotulo, tom = SELOS_CARGA.get(valor, (valor, "neutro"))
    return esquemas.SeloReferencia(rotulo=rotulo, tom=tom)  # type: ignore[arg-type]


def _carga(x: dict[str, Any]) -> esquemas.CargaReferencia:
    """Só os campos que a tela mostrava (sem nome do arquivo nem justificativa da decisão)."""
    return esquemas.CargaReferencia(
        id=x["id"],
        tabela=x["tabela"],
        tabela_rotulo=ROTULOS_TABELA.get(x["tabela"], x["tabela"]),
        numero=x["numero"],
        criado_em=x.get("criado_em"),
        resultado=x["resultado"],
        resultado_selo=_selo(x["resultado"]) or esquemas.SeloReferencia(rotulo="—", tom="neutro"),
        motivo_rejeicao=x.get("motivo_rejeicao"),
        aceitas=x.get("aceitas") or 0,
        rejeitadas=x.get("rejeitadas") or 0,
        pendencias=x.get("pendencias") or 0,
        decisao=x.get("decisao"),
        decisao_selo=_selo(x.get("decisao")),
        autor=x.get("autor"),
        href=f"/referencias/cargas/{x['id']}",
    )


def _comparacao(bruta: dict[str, Any] | None, limite: float) -> esquemas.ComparacaoCarga | None:
    """Só os totais (o resumo por recorte fica fora, como na tela)."""
    if not bruta:
        return None
    queda = float(bruta.get("queda_pct") or 0)
    return esquemas.ComparacaoCarga(
        proposta=bruta.get("proposta") or 0,
        vigentes=bruta.get("vigentes") or 0,
        incluidos=bruta.get("incluidos") or 0,
        alterados=bruta.get("alterados") or 0,
        inalterados=bruta.get("inalterados") or 0,
        ausentes=bruta.get("ausentes") or 0,
        queda_pct=queda,
        acima_do_limite=queda > limite,
    )


def montar_detalhe(ctx: ContextoAcesso, con: psycopg.Connection, carga_id: int) -> esquemas.DetalheCargaReferencia:
    """O contexto de `rotas.referencias._tela_carga`, em JSON."""
    registro = consultas_web.carga(con, carga_id)
    if registro is None:
        raise HTTPException(404, MSG_CARGA_INEXISTENTE)
    limite = cargas.limite_queda_configurado()
    individual = ctx.pode(Permissao.VER_REFERENCIA_INDIVIDUAL)
    return esquemas.DetalheCargaReferencia(
        carga=_carga(registro),
        comparacao=_comparacao(registro["comparacao"], limite),
        erros_linha=(
            [esquemas.ErroLinhaCarga.model_validate(e) for e in cargas.erros(con, carga_id)] if individual else None
        ),
        limite_queda_pct=limite,
        pode_decidir=ctx.pode(Permissao.UPLOAD_REFERENCIA),
    )


def _justificativa(valor: str | None, campos: dict[str, str], *, obrigatoria: bool) -> str:
    """A mesma regra de `_formulario.justificativa` das telas (obrigatória e limite de tamanho)."""
    texto = (valor or "").strip()
    if obrigatoria and not texto:
        campos["justificativa"] = "Informe a justificativa (obrigatória)."
    elif len(texto) > LIMITE_JUSTIFICATIVA:
        campos["justificativa"] = f"A justificativa tem {len(texto)} caracteres; o limite é {LIMITE_JUSTIFICATIVA}."
    return texto


# ---- leitura agregada --------------------------------------------------------------------------------


@roteador.get("/referencias", response_model=esquemas.PainelReferencias)
def painel(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.PainelReferencias:
    agregado = None
    try:
        agregado = resumo.resumo_agregado(con, _fonte(request), k_minimo=resumo.k_minimo_configurado())
    except FonteIndisponivel:
        log.warning("fonte de referência indisponível na tela de referências", extra={"rota": "/api/referencias"})
    individual = ctx.pode(Permissao.VER_REFERENCIA_INDIVIDUAL)
    situacao = consultas_web.situacao_tabelas(con)
    return esquemas.PainelReferencias(
        situacao=[
            esquemas.SituacaoTabelaReferencia(
                tabela=t,  # type: ignore[arg-type]
                rotulo=ROTULOS_TABELA[t],
                atualizado_em=situacao.get(t),
                href=f"/referencias/tabelas/{t}" if individual else None,
            )
            for t in consultas_web.TABELAS
        ],
        cargas=[_carga(c) for c in cargas.listar(con, limite=50)],
        resumo=(
            esquemas.ResumoReferenciaApi.model_validate(agregado.model_dump(mode="json"))
            if agregado is not None
            else None
        ),
        resumo_texto=agregado.como_texto() if agregado is not None else None,
        fonte_indisponivel=agregado is None,
        tabelas=[
            esquemas.TabelaReferenciaInfo(codigo=t, rotulo=ROTULOS_TABELA[t], cabecalhos=CABECALHOS_TABELA[t])  # type: ignore[arg-type]
            for t in consultas_web.TABELAS
        ],
        max_mb=MAX_ARQUIVO // (1024 * 1024),
        pode_upload=ctx.pode(Permissao.UPLOAD_REFERENCIA),
        pode_individual=individual,
        presumidos=[esquemas.Presumido.model_validate(presumidos.PRESUMIDOS[PRESUMIDO_RESUMO])],
    )


@roteador.get("/referencias/cargas/{carga_id}", response_model=esquemas.DetalheCargaReferencia, responses=_INEXISTENTE)
def carga(
    carga_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.DetalheCargaReferencia:
    return montar_detalhe(ctx, con, _id(carga_id))


# ---- cargas: envio e decisão -------------------------------------------------------------------------


def _nome_arquivo(arquivo: UploadFile) -> str:
    nome = (arquivo.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    nome = _NOME_ARQUIVO_PROIBIDO.sub("", nome).strip()[:200]
    return nome or "carga.csv"


@roteador.post(
    "/referencias/cargas",
    response_model=esquemas.ResultadoCargaReferencia,
    status_code=201,
    responses={
        411: {"model": esquemas.Erro, "description": "Sem Content-Length"},
        413: {"model": esquemas.Erro, "description": "Acima do limite (5,5 MB no corpo; 5 MB no arquivo)"},
        503: {"model": esquemas.Erro, "description": "Armazenamento de arquivos não configurado"},
    },
    openapi_extra=_CORPO_CARGA,
    dependencies=[Depends(limite_corpo)],  # resolvida antes dos parâmetros e do `exige`
)
def enviar_carga(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.UPLOAD_REFERENCIA))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> esquemas.ResultadoCargaReferencia:
    """Carga rejeitada na validação também é 201 (a carga existe, com os erros); `mensagem` diz qual foi."""
    campos: dict[str, str] = {}
    tabela = f.texto(form, "tabela", campos, maximo=40)
    if tabela not in csv_contrato.TABELAS:
        campos["tabela"] = "Escolha a tabela da carga."
    # Observação opcional: validada (limite), mas o serviço de carga audita uma justificativa fixa.
    observacao = form.get("justificativa")
    _justificativa(observacao if isinstance(observacao, str) else None, campos, obrigatoria=False)
    arquivo = form.get("arquivo")
    conteudo = b""
    if not isinstance(arquivo, UploadFile) or not arquivo.filename:
        campos["arquivo"] = "Escolha o arquivo CSV."
    else:
        conteudo = arquivo.file.read(MAX_ARQUIVO + 1)
        if len(conteudo) > MAX_ARQUIVO:
            raise HTTPException(413, "Arquivo grande demais.")
        if not conteudo:
            campos["arquivo"] = "O arquivo está vazio."
    if campos:
        raise ErroValidacaoApi(campos)
    arm = request.app.state.armazenamento
    if arm is None:
        raise HTTPException(503, MSG_ARMAZENAMENTO)
    # Fora de `con.transaction()`: o serviço confere o acesso com a conexão parada e abre a própria transação.
    try:
        carga_id = cargas.carregar(
            con,
            arm,
            tabela=tabela,  # type: ignore[arg-type]
            conteudo=conteudo,
            nome_arquivo=_nome_arquivo(arquivo),  # type: ignore[arg-type]
            ator=ctx.ator,
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.UPLOAD_REFERENCIA),
            origem="web",
        )
    except (cargas.CargaInvalida, TextoLivreRecusado) as erro:
        raise ErroValidacaoApi({"geral": str(erro)}) from None
    except AcessoNegado:
        raise HTTPException(403, MENSAGEM_PERFIL) from None
    detalhe = montar_detalhe(ctx, con, carga_id)
    rejeitada = detalhe.carga.resultado == "rejeitada"
    return esquemas.ResultadoCargaReferencia(
        mensagem=MSG_CARGA_REJEITADA if rejeitada else MSG_CARGA_RECEBIDA, carga=detalhe
    )


@roteador.post(
    "/referencias/cargas/{carga_id}/decisao",
    response_model=esquemas.ResultadoCargaReferencia,
    responses=_INEXISTENTE,
)
def decidir_carga(
    request: Request,
    carga_id: str,
    corpo: Annotated[esquemas.DecidirCarga, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.UPLOAD_REFERENCIA))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoCargaReferencia:
    """Queda acima do limite ou remoção dos ausentes sem `confirmar_queda` → 422 em `campos.confirmar_queda`."""
    cid = _id(carga_id)
    campos: dict[str, str] = {}
    justificativa = _justificativa(corpo.justificativa, campos, obrigatoria=True)
    if campos:
        raise ErroValidacaoApi(campos)
    try:
        cargas.decidir(
            con,
            carga_id=cid,
            decisao=corpo.decisao,
            ator=ctx.ator,
            justificativa=justificativa,
            remover_ausentes=corpo.remover_ausentes,
            confirmar_queda=corpo.confirmar_queda,
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.UPLOAD_REFERENCIA),
            origem="web",
        )
    except TextoLivreRecusado as erro:
        raise ErroValidacaoApi({"justificativa": str(erro)}) from None
    except cargas.CargaInexistente as erro:
        raise HTTPException(404, str(erro)) from None
    except cargas.CargaInvalida as erro:
        mensagem = str(erro)
        if "confirm" in mensagem:  # queda acima do limite ou remoção dos ausentes sem confirmação (D003-15)
            raise ErroValidacaoApi({"confirmar_queda": mensagem}) from None
        raise ErroValidacaoApi({"geral": mensagem}) from None
    except AcessoNegado:
        raise HTTPException(403, MENSAGEM_PERFIL) from None
    return esquemas.ResultadoCargaReferencia(
        mensagem=MSG_CARGA_APROVADA if corpo.decisao == "aprovada" else MSG_CARGA_RECUSADA,
        carga=montar_detalhe(ctx, con, cid),
    )


# ---- dado individualizado (VER_REFERENCIA_INDIVIDUAL) ------------------------------------------------


@roteador.get("/referencias/pendencias", response_model=esquemas.PendenciasReferencia, responses=_INDISPONIVEL)
def pendencias(
    request: Request,
    response: Response,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER_REFERENCIA_INDIVIDUAL))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.PendenciasReferencia:
    """Contagem por tipo (sem CNPJ), restrita como na tela."""
    response.headers["Cache-Control"] = "no-store"
    try:
        lista = consultas_web.pendencias_agregadas(con, _fonte(request))
    except FonteIndisponivel:
        raise HTTPException(503, MSG_FONTE) from None
    return esquemas.PendenciasReferencia(
        pendencias=[
            esquemas.PendenciaReferencia(
                tipo=p["tipo"],
                rotulo=ROTULOS_PENDENCIA.get(p["tipo"], p["tipo"]),
                descricao=p["descricao"],
                quantidade=p["quantidade"],
            )
            for p in lista
        ]
    )


def _registro(tabela: str, x: dict[str, Any]) -> esquemas.RegistroReferencia:
    if tabela == "clientes_publicos":
        esfera = x.get("esfera")
        return esquemas.RegistroReferencia(
            cnpj=x["cnpj"],
            razao_social=x["razao_social"],
            esfera=esfera,
            esfera_rotulo=ROTULOS_ESFERA.get(esfera, esfera) if esfera else None,
            uf=x.get("uf"),
            pendencia=None if esfera else "Pendente: sem esfera",
        )
    regime = x.get("regime")
    completo = bool(regime) and regime != "DESCONHECIDO"
    return esquemas.RegistroReferencia(
        cnpj=x["cnpj"],
        razao_social=x["razao_social"],
        regime=regime,
        regime_rotulo=ROTULOS_REGIME.get(regime, regime) if regime else None,
        pendencia=None if completo else "Pendente: regime " + ("desconhecido" if regime else "ausente"),
    )


@roteador.get(
    "/referencias/tabelas/{tabela}",
    response_model=esquemas.RegistrosReferencia,
    responses={**_INDISPONIVEL, 404: {"model": esquemas.Erro, "description": "Tabela de referência inexistente"}},
)
def registros(
    request: Request,
    response: Response,
    tabela: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER_REFERENCIA_INDIVIDUAL))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    so_pendentes: Annotated[str | None, Query(max_length=10, description="1 | true | on | sim")] = None,
) -> esquemas.RegistrosReferencia:
    """Registros vigentes com CNPJ formatado e razão social (dado individualizado; não vai para a IA)."""
    response.headers["Cache-Control"] = "no-store"
    if tabela not in consultas_web.TABELAS:
        raise HTTPException(404, "Tabela de referência inexistente.")
    pendentes = so_pendentes in ("1", "true", "on", "sim")
    try:
        linhas = consultas_web.vigentes(con, _fonte(request), tabela, so_pendentes=pendentes, limite=LIMITE_REGISTROS)
    except FonteIndisponivel:
        raise HTTPException(503, MSG_FONTE) from None
    return esquemas.RegistrosReferencia(
        tabela=tabela,  # type: ignore[arg-type]
        rotulo=ROTULOS_TABELA[tabela],
        so_pendentes=pendentes,
        linhas=[_registro(tabela, x) for x in linhas],
        limite=LIMITE_REGISTROS,
    )
