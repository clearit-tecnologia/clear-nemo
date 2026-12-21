"""Etapa 004 da semente da demo: 15 itens fictícios avaliados pela lógica real do filtro de relevância.

Para cada item de `dados/004.yaml` (pulado se já existe, pelo id `uuid5("demo:004:<id>")`):
1. item, ocorrência (`https://demo.invalid/...`, `metadados {"demo": true}`) e captura `refiltragem` da fonte do
   catálogo (a fonte precisa existir no banco: `painel fontes sincronizar`); oficial com texto ganha o original
   fictício arquivado (documento + versão 1, `originais`);
2. texto extraído do original (oficiais) e classificação gravada pela persistência da 002, com `ator='semente-demo'`;
3. avaliação pela lógica real: camada 1; camada 2 pelo `ServicoIA` com o `AdaptadorFixo` alimentado pela resposta
   do YAML; consolidação no dia `avaliar_em` (ou no dia da semente).
Depois: reavaliação diária no dia da semente, Sugestão da IA (`relevancia.sugestao`, adaptador `fixo`, selo "demo")
e conferência do `esperado` de cada item. Qualquer divergência desfaz a semente inteira.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal

import psycopg
import yaml
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from painel.demo import ContextoSemente, SementeDemoRecusada, etapa, id_demo, originais
from painel.nucleo import tempo
from painel.relevancia.ia_modelos import SaidaRelevancia, SaidaSugestao

log = logging.getLogger(__name__)
DADOS = Path(__file__).resolve().parent / "dados" / "004.yaml"
REGRAS_VERSAO_CLASSIFICACAO = "semente-demo-004/v1"
_DATA_RELATIVA = re.compile(r"^([+-]\d{1,4})d$")
_FRASE = re.compile(r"[^.;\n]+(?:[.;]|$)", re.M)
MARCAS_TRANSITORIAS = {"em_avaliacao"}


# ---- formato do YAML ----------------------------------------------------------------------------


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DataYaml(_M):
    tipo: Literal["vigencia", "producao", "homologacao", "prazo"]
    data: str


class ClassificacaoYaml(_M):
    tipo: str
    tipo_detalhe: str | None = None
    tributos: list[Literal["CBS", "IBS", "IS", "transicao"]] = []
    temas: list[str] = []
    datas: list[DataYaml] = []
    vigencia_estado: Literal["identificada", "nao_identificada", "nao_aplicavel"] | None = None
    nt_portal: str | None = None
    nt_numero: str | None = None
    nt_versao: str | None = None


class AntesDe(_M):
    data: date
    relevancia: str
    motivo: str | None = None
    marcas: list[str] | None = None


class EsperadoYaml(_M):
    relevancia: Literal["alta", "media", "baixa", "nao_se_aplica"]
    motivo: str
    detalhe: str | None = None
    tipo_data: str | None = None
    sinalizacao: str | None = None
    marcas: list[str] | None = None
    presumidos: list[str] | None = None
    antes_de: AntesDe | None = None


class ItemYaml(_M):
    id: str = Field(pattern=r"^[0-9a-z][0-9a-z-]{2,79}$")
    fonte: str
    natureza: Literal["documento", "manchete"] = "documento"
    titulo: str
    publicado: str
    avaliar_em: str | None = None
    texto: str = ""
    resumo: str = ""
    classificacao: ClassificacaoYaml
    camada2: SaidaRelevancia | None = None
    sugestao: SaidaSugestao | None = None
    esperado: EsperadoYaml


class DadosYaml(_M):
    versao: Literal[1]
    itens: list[ItemYaml] = Field(min_length=1)


def carregar_dados(caminho: Path = DADOS) -> DadosYaml:
    try:
        dados = DadosYaml.model_validate(yaml.safe_load(Path(caminho).read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError, ValidationError) as erro:
        raise SementeDemoRecusada(f"dados da demo inválidos ({caminho}): {erro}") from None
    ids = [i.id for i in dados.itens]
    if len(ids) != len(set(ids)):
        raise SementeDemoRecusada(f"ids repetidos em {caminho}")
    return dados


# ---- resolução pura (datas relativas, texto, trechos) --------------------------------------------


def resolver_data(valor: str, hoje: date) -> date:
    m = _DATA_RELATIVA.match(valor.strip())
    if m:
        return hoje + timedelta(days=int(m.group(1)))
    try:
        return date.fromisoformat(valor.strip())
    except ValueError:
        raise SementeDemoRecusada(f"data inválida na semente: {valor!r} (use +Nd, -Nd ou aaaa-mm-dd)") from None


@dataclass(frozen=True)
class DataResolvida:
    tipo: str
    data: date
    trecho: str


@dataclass(frozen=True)
class ItemResolvido:
    y: ItemYaml
    item_id: str
    publicado_em: datetime
    avaliar_em: date
    texto: str
    datas: tuple[DataResolvida, ...]

    @property
    def vigencia_estado(self) -> str:
        if self.y.classificacao.vigencia_estado:
            return self.y.classificacao.vigencia_estado
        return "identificada" if any(d.tipo == "vigencia" for d in self.datas) else "nao_aplicavel"


def _frase_com(texto: str, literal: str) -> str | None:
    for m in _FRASE.finditer(texto):
        frase = " ".join(m.group(0).split())
        if literal in frase:
            return frase[:400]
    return None


def resolver(y: ItemYaml, hoje: date) -> ItemResolvido:
    datas = [(d.tipo, resolver_data(d.data, hoje)) for d in y.classificacao.datas]
    texto = " ".join(y.texto.split())
    for tipo, dia in datas:
        texto = texto.replace("{" + tipo + "}", dia.strftime("%d/%m/%Y"))
    if "{" in texto:
        raise SementeDemoRecusada(f"item {y.id}: marcador de data sem data correspondente no texto")
    resolvidas = []
    for tipo, dia in datas:
        trecho = _frase_com(texto, dia.strftime("%d/%m/%Y"))
        if trecho is None:
            raise SementeDemoRecusada(f"item {y.id}: a data {tipo} {dia:%d/%m/%Y} não aparece no texto")
        resolvidas.append(DataResolvida(tipo, dia, trecho))
    publicado = resolver_data(y.publicado, hoje)
    return ItemResolvido(
        y=y,
        item_id=str(id_demo("004", y.id)),
        publicado_em=tempo.local_para_utc(publicado, time(10, 0)),
        avaliar_em=resolver_data(y.avaliar_em, hoje) if y.avaliar_em else hoje,
        texto=texto,
        datas=tuple(resolvidas),
    )


# ---- gravação ------------------------------------------------------------------------------------


class _MesmaConexao:
    """`con_factory` do `ServicoIA` que devolve a conexão da semente sem fechá-la: `ia_chamada` e artefatos entram
    num savepoint da mesma transação (a semente é tudo ou nada)."""

    def __init__(self, con: psycopg.Connection) -> None:
        self.con = con

    def __call__(self) -> _MesmaConexao:
        return self

    def __enter__(self) -> psycopg.Connection:
        return self.con

    def __exit__(self, *exc: object) -> Literal[False]:
        return False


def _fontes(con: psycopg.Connection, codigos: set[str]) -> dict[str, dict[str, Any]]:
    linhas = {
        r["fonte_codigo"]: r
        for r in con.execute(
            "SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = ANY(%s)", (sorted(codigos),)
        ).fetchall()
    }
    faltam = sorted(codigos - set(linhas))
    if faltam:
        raise SementeDemoRecusada(
            f"fontes ausentes no banco: {', '.join(faltam)}. Rode `painel fontes sincronizar` antes da semente."
        )
    return linhas


def _captura(con: psycopg.Connection, fonte: dict[str, Any], agora: datetime) -> int:
    """Uma captura `refiltragem` por fonte (não conta como coleta: a saúde das fontes continua real)."""
    linha = con.execute(
        """SELECT id FROM coleta.captura WHERE fonte_codigo = %s AND disparo = 'refiltragem'
             AND metadados @> '{"demo": true}' ORDER BY id LIMIT 1""",
        (fonte["fonte_codigo"],),
    ).fetchone()
    if linha:
        return linha["id"]
    return con.execute(
        """INSERT INTO coleta.captura (fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em,
             resultado, duracao_ms, hash_normalizado, metadados)
           VALUES (%s, %s, %s, 'refiltragem', %s, %s, 'sucesso', 0, %s, %s) RETURNING id""",
        (fonte["id"], fonte["fonte_codigo"], fonte["url"], agora, agora, "0" * 64, Jsonb({"demo": True})),
    ).fetchone()["id"]


def _gravar_item(ctx: ContextoSemente, it: ItemResolvido, fonte: dict[str, Any], captura_id: int, agora) -> None:
    con, y = ctx.con, it.y
    con.execute(
        """INSERT INTO coleta.item (id, papel, natureza, trilha, titulo, publicado_em, linha_de_base, captura_id)
           VALUES (%s, %s, %s, %s, %s, %s, false, %s)""",
        (it.item_id, fonte["papel"], y.natureza, fonte["trilha"], y.titulo, it.publicado_em, captura_id),
    )
    metadados: dict[str, Any] = {"demo": True}
    if y.resumo:
        metadados["resumo" if fonte["papel"] == "complementar" else "ementa"] = " ".join(y.resumo.split())
    con.execute(
        """INSERT INTO coleta.ocorrencia (item_id, fonte_versao_id, fonte_codigo, captura_id, url, titulo_na_fonte,
             publicado_em, capturado_em, metadados) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (it.item_id, fonte["id"], fonte["fonte_codigo"], captura_id, f"https://demo.invalid/004/{y.id}", y.titulo,
         it.publicado_em, agora, Jsonb(metadados)),
    )  # fmt: skip
    if fonte["papel"] == "oficial" and it.texto:  # original fictício arquivado (fis-d008-visualizador-texto)
        originais.gravar_original(ctx, item_id=it.item_id, fonte_codigo=fonte["fonte_codigo"], slug=y.id,
                                  texto=it.texto, captura_id=captura_id, capturado_em=agora)  # fmt: skip


def _gravar_classificacao(ctx: ContextoSemente, it: ItemResolvido, papel: str, perfil_versao: str) -> None:
    from painel.classificacao import persistencia as cpersistencia
    from painel.classificacao.regras import Atributo, DataRegra

    con, c = ctx.con, it.y.classificacao
    extracao_id = None
    if papel == "oficial" and it.texto:
        extracao_id = originais.gravar_extracao(ctx, it.item_id, it.texto)  # do original arquivado em `_gravar_item`
    regra = "semente_demo"
    cpersistencia.gravar(
        con,
        cpersistencia.NovaClassificacao(
            item_id=it.item_id,
            tipo=Atributo("tipo", c.tipo, regra, trecho=it.y.titulo[:300]),
            tipo_detalhe=c.tipo_detalhe,
            tributos=[Atributo("tributo", x, regra) for x in c.tributos],
            temas=[Atributo("tema", x, regra) for x in c.temas],
            datas=[DataRegra(d.tipo, d.data, d.trecho, regra, 1 if extracao_id else None) for d in it.datas],  # type: ignore[arg-type]
            vigencia_estado=it.vigencia_estado,  # type: ignore[arg-type]
            regras_versao=REGRAS_VERSAO_CLASSIFICACAO,
            extracao_id=extracao_id,
            perfil_versao=perfil_versao,
            nt_portal=c.nt_portal,
            nt_numero=c.nt_numero,
            nt_versao=c.nt_versao,
            ator=ctx.ator,
        ),
    )


def _com_resposta(servico, ambiente: str, resposta: BaseModel, extra: dict[str, Any] | None = None) -> None:
    import json

    from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo

    bruto = json.dumps(resposta.model_dump(mode="json") | (extra or {}), ensure_ascii=False)
    servico.adaptador = AdaptadorFixo(ambiente=ambiente, respostas=[bruto])


def _avaliar(ctx: ContextoSemente, it: ItemResolvido, servico, perfil, cfg, resumo: str) -> None:
    from painel.relevancia import avaliacao, camada1, camada2, persistencia

    e = avaliacao.carregar_entrada(ctx.con, ctx.armazenamento, it.item_id)
    if e is None:
        raise SementeDemoRecusada(f"item {it.y.id}: classificação não encontrada depois de gravada")
    r1 = camada1.avaliar(e.para_camada1(), perfil, cfg)
    if r1.decidiu:
        if it.y.camada2 is not None:
            raise SementeDemoRecusada(
                f"item {it.y.id}: a camada 1 decidiu ({r1.motivo.rotulo if r1.motivo else '?'}), "
                "mas o YAML traz resposta de camada 2"
            )
        base = avaliacao.base_camada1(e, r1)
    else:
        if it.y.camada2 is None:
            raise SementeDemoRecusada(f"item {it.y.id}: o item foi à camada 2, mas o YAML não traz `camada2`")
        # O YAML traz a resposta no schema v1; com o v2 configurado (20/12/2026), a demo vai sem manchete (null).
        extra = None if camada2.modelo_da_tarefa(servico) is SaidaRelevancia else {"manchete": None, "impacto": None}
        _com_resposta(servico, ctx.ambiente, it.y.camada2, extra)
        r2 = camada2.executar(servico, e.para_camada2(r1.reforcos), perfil, cfg, resumo_referencia=resumo)
        base = avaliacao.base_camada2(e, r2, r1.reforcos, cfg)
    nova, _ = avaliacao.montar(
        e,
        base,
        cfg,
        it.avaliar_em,
        "classificacao",
        perfil_versao=perfil.versao,
        confirmadas=avaliacao.datas_confirmadas(ctx.con, it.item_id),
        ator=ctx.ator,
    )
    if it.avaliar_em < ctx.hoje:
        nova.criado_em = tempo.local_para_utc(it.avaliar_em, time(9, 0))
    persistencia.gravar(ctx.con, nova)


def _sugerir(ctx: ContextoSemente, it: ItemResolvido, servico, perfil, cfg) -> bool:
    from painel.relevancia import avaliacao, camada2, persistencia, sugestao

    if it.y.sugestao is None:
        return False
    if ctx.con.execute("SELECT 1 FROM relevancia.sugestao_ia WHERE item_id = %s", (it.item_id,)).fetchone():
        return False
    v = persistencia.vigente(ctx.con, it.item_id)
    e = avaliacao.carregar_entrada(ctx.con, ctx.armazenamento, it.item_id)
    assert v is not None and e is not None
    enviado = camada2.texto_norma(e.para_camada2(), cfg)
    _com_resposta(servico, ctx.ambiente, it.y.sugestao)
    s = sugestao.gerar(
        servico,
        titulo=enviado["titulo"],
        texto=enviado["texto"],
        perfil=perfil,
        relevancia=v["relevancia_final"],
        motivos=", ".join(m.rotulo for m in persistencia.motivos_de(ctx.con, v["id"])),
        data_referencia=(
            f"{'produção' if v['tipo_data_referencia'] == 'producao' else 'vigência'} em "
            f"{v['data_referencia']:%d/%m/%Y}"
            if v["data_referencia"]
            else ""
        ),
    )
    if s.resultado != "ok":
        raise SementeDemoRecusada(f"item {it.y.id}: Sugestão da IA da semente falhou ({s.causa})")
    sugestao.gravar(ctx.con, it.item_id, v["id"], s)
    return True


def _conferir(ctx: ContextoSemente, it: ItemResolvido, cfg) -> list[str]:
    from painel.relevancia import consultas

    esp = it.y.esperado
    relevancia, motivo, marcas = esp.relevancia, esp.motivo, esp.marcas
    if esp.antes_de is not None and ctx.hoje < esp.antes_de.data:
        relevancia, motivo, marcas = esp.antes_de.relevancia, esp.antes_de.motivo or motivo, esp.antes_de.marcas
    d = consultas.detalhe_item(ctx.con, it.item_id, cfg=cfg)
    if d is None:
        return [f"{it.y.id}: sem avaliação"]
    erros = []
    if d.item.relevancia != relevancia:
        erros.append(f"{it.y.id}: relevância {d.item.relevancia}, esperada {relevancia}")
    if d.item.motivo_codigo != motivo:
        erros.append(f"{it.y.id}: motivo {d.item.motivo_codigo}, esperado {motivo}")
    if esp.detalhe and (not d.motivos or d.motivos[0]["detalhe"] != esp.detalhe):
        erros.append(f"{it.y.id}: detalhe do motivo diferente de {esp.detalhe}")
    if esp.tipo_data and d.item.tipo_data != esp.tipo_data:
        erros.append(f"{it.y.id}: tipo de data {d.item.tipo_data}, esperado {esp.tipo_data}")
    regra = d.sinalizacao["regra"] if d.sinalizacao else None
    if regra != esp.sinalizacao:
        erros.append(f"{it.y.id}: sinalização {regra}, esperada {esp.sinalizacao}")
    if marcas is not None and set(d.item.marcas) - MARCAS_TRANSITORIAS != set(marcas):
        erros.append(f"{it.y.id}: marcas {sorted(d.item.marcas)}, esperadas {sorted(marcas)}")
    if esp.presumidos is not None and d.item.presumidos != esp.presumidos:
        erros.append(f"{it.y.id}: presumidos {d.item.presumidos}, esperados {esp.presumidos}")
    if it.y.sugestao is not None and (d.sugestao_ia is None or not d.sugestao_ia.demo):
        erros.append(f"{it.y.id}: Sugestão da IA (demo) ausente")
    return erros


@etapa("004", depende=["003"])
def semear_004(ctx: ContextoSemente) -> dict[str, Any]:
    from painel.nucleo.config import AMBIENTES
    from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
    from painel.nucleo.ia.configuracao import carregar_tarefas
    from painel.nucleo.ia.privacidade import GuardaPrivacidade
    from painel.nucleo.ia.servico import ServicoIA
    from painel.nucleo.tempo import RelogioSistema
    from painel.referencia import resumo as rresumo
    from painel.referencia.fontes import criar_fonte
    from painel.referencia.perfil import LeitorPerfil
    from painel.relevancia import config as rconfig
    from painel.relevancia import reavaliacao
    from painel.relevancia.tipos import PerfilRelevancia

    con = ctx.con
    dados = carregar_dados()
    cfg = rconfig.carregar()
    perfil = PerfilRelevancia.de_vigente(LeitorPerfil().vigente(con))
    fontes = _fontes(con, {i.fonte for i in dados.itens})
    agora = RelogioSistema().agora()
    servico = ServicoIA(
        AdaptadorFixo(ambiente=ctx.ambiente, respostas=[]),
        _MesmaConexao(con),
        ctx.armazenamento,
        RelogioSistema(),
        carregar_tarefas(),
        GuardaPrivacidade(),
    )
    servico.registrar_artefatos()
    ambiente_fonte = ctx.ambiente if ctx.ambiente in AMBIENTES else "dev"
    resumo = rresumo.resumo_agregado(
        con, criar_fonte(ambiente=ambiente_fonte), rresumo.k_minimo_configurado()
    ).como_texto()

    itens = [resolver(y, ctx.hoje) for y in dados.itens]
    criados = 0
    capturas: dict[str, int] = {}
    for it in itens:
        if con.execute("SELECT 1 FROM coleta.item WHERE id = %s", (it.item_id,)).fetchone():
            continue
        fonte = fontes[it.y.fonte]
        if fonte["fonte_codigo"] not in capturas:
            capturas[fonte["fonte_codigo"]] = _captura(con, fonte, agora)
        _gravar_item(ctx, it, fonte, capturas[fonte["fonte_codigo"]], agora)
        _gravar_classificacao(ctx, it, fonte["papel"], perfil.versao)
        _avaliar(ctx, it, servico, perfil, cfg, resumo)
        criados += 1
    reav = reavaliacao.reavaliar_prazos(con, ctx.hoje, cfg=cfg, ator=ctx.ator)
    sugestoes = sum(_sugerir(ctx, it, servico, perfil, cfg) for it in itens)
    erros = [e for it in itens for e in _conferir(ctx, it, cfg)]
    if erros:
        raise SementeDemoRecusada("semente da 004 diverge do esperado; nada foi gravado:\n- " + "\n- ".join(erros))
    return {
        "itens_criados": criados,
        "itens_existentes": len(itens) - criados,
        "reavaliacao": reav.__dict__,
        "sugestoes_criadas": sugestoes,
    }
