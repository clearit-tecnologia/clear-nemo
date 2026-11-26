"""Coletor `inlabs`: DOU em XML pelo INLABS, com credencial (spec 001 §6.1 e §6.8).

- Credencial ausente = falha `credencial_ausente`; login recusado = `credencial_recusada`, sem
  nova tentativa de login (evita bloqueio da conta). Login verificado pelo cookie de sessão.
- Edição do dia em America/Sao_Paulo. Todas as seções (D001-07): DO1, DO2 e DO3 regulares e as extras.
- Edição já processada = `sem_mudanca` sem nenhuma requisição (a fonte roda de hora em hora até a
  edição sair). ZIP ausente em **dia útil** (calendário de feriados) depois do prazo = `zip_ausente`;
  extra ausente não é falha. ZIP que não começa por `PK` ou corrompido = `zip_invalido`.
- Filtro em duas etapas (D001-15): (1) metadados — seções prioritárias passam, as demais só com termo
  forte; (2) termos, por palavra inteira sem acento/caixa. **Todo ZIP é arquivado** e as contagens por
  etapa ficam em `coleta.inlabs_edicao`; `painel inlabs refiltrar` reaplica o filtro depois.
- XML lido sem resolver entidades nem acessar a rede; todo acesso pelo cliente educado.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import zipfile
import zlib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from urllib.parse import urlsplit

from painel.coleta import chaves, normalizacao, xmlseguro
from painel.coleta.contrato import (
    Anexo,
    Candidato,
    ContextoColeta,
    EdicaoInlabs,
    FalhaColeta,
    FonteVigente,
    ResultadoColeta,
)
from painel.coleta.parametros import ParametrosInlabs
from painel.coleta.termos import Termos
from painel.nucleo import calendario, tempo

log = logging.getLogger(__name__)
MAX_DATAS_LEMBRADAS = 10
INTERVALO_EXTRAS = timedelta(hours=3)  # edições extras: conferidas no máximo a cada 3 h (404 = não existe)
CORTE_EXTRAS_DIA_ANTERIOR = time(12, 0)  # até meio-dia, as extras do dia anterior ainda são conferidas


@dataclass(frozen=True)
class Avaliacao:
    passou: bool
    etapa1: bool
    termos: list[str]
    forte: bool
    orgao_prioritario: bool
    pontuacao: int


class FiltroDou:
    """Filtro em duas etapas da D001-15. Reusado pela coleta e pela refiltragem."""

    def __init__(self, p: ParametrosInlabs) -> None:
        self.p = p
        self.termos = Termos(p.termos)
        self.fortes = Termos(p.termos_fortes)
        self.orgaos = Termos(p.orgaos_prioritarios)
        assinatura = json.dumps(
            [p.termos, p.termos_fortes, p.orgaos_prioritarios, p.secoes_prioritarias], ensure_ascii=False
        )
        self.versao = "dou-1/" + hashlib.sha256(assinatura.encode()).hexdigest()[:12]

    def avaliar(self, secao: str, orgao: str, corpo: str) -> Avaliacao:
        forte = self.fortes.casa(corpo)
        etapa1 = secao in self.p.secoes_prioritarias or forte
        encontrados = self.termos.encontrados(corpo) if etapa1 else []
        orgao_prio = self.orgaos.casa(orgao)
        pontuacao = (2 if orgao_prio else 0) + len(encontrados) + (3 if forte else 0)
        return Avaliacao(bool(etapa1 and encontrados), etapa1, encontrados, forte, orgao_prio, pontuacao)


def candidatos_da_edicao(
    dia: date, secao: str, arquivos: list[tuple[str, bytes]], filtro: FiltroDou
) -> tuple[list[Candidato], int, int]:
    """Devolve (candidatos, passaram na etapa 1, passaram na etapa 2)."""
    cands: list[Candidato] = []
    etapa1 = 0
    for nome, xml in arquivos:
        raiz = xmlseguro.ler(xml, f"{secao}/{nome}")
        corpo = " ".join("".join(raiz.itertext()).split())
        artigo = next((e for e in raiz.iter() if xmlseguro.local(e.tag) == "article"), None)
        orgao = (artigo.get("artCategory") or "") if artigo is not None else ""
        av = filtro.avaliar(secao, orgao, corpo)
        etapa1 += av.etapa1
        if not av.passou:
            continue
        identifica = _primeiro_texto(raiz, "Identifica") or nome
        publicado = _data_br(artigo.get("pubDate")) if artigo is not None else None
        url = f"inlabs://{dia.isoformat()}/{secao}/{nome}"
        metadados = {
            "secao": secao,
            "arquivo": nome,
            "termos": av.termos,
            "termo_forte": av.forte,
            "orgao": orgao[:300],
            "orgao_prioritario": av.orgao_prioritario,
            "pontuacao": av.pontuacao,
            "filtro_versao": filtro.versao,
        }
        if artigo is not None:
            for attr, chave in (("pdfPage", "pdf_page"), ("artType", "tipo_ato"), ("pubName", "pub_name")):
                if artigo.get(attr):
                    metadados[chave] = artigo.get(attr)
        cands.append(
            Candidato(
                url=url,
                titulo=identifica[:500],
                natureza="documento",
                publicado_em=publicado,
                chave_canonica=chaves.chave_ato(identifica),
                anexo=Anexo(url=url, conteudo=xml, tipo_mime="application/xml", nome_original=nome),
                metadados=metadados,
            )
        )
    return cands, etapa1, len(cands)


class ColetorInlabs:
    tipo = "inlabs"
    Parametros = ParametrosInlabs

    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta:
        p = ParametrosInlabs.model_validate(fonte.parametros)
        agora = ctx.relogio.agora()
        dia = tempo.hoje_local_de(agora)
        meta = ctx.anterior.metadados
        processadas: dict[str, list[str]] = {s: list(v) for s, v in (meta.get("edicoes_processadas") or {}).items()}
        # extras: guardamos o hash do ZIP já processado (o ZIP de extras pode crescer ao longo do dia)
        extras_hash: dict[str, str] = dict(meta.get("extras_processadas") or {})
        pendentes: list[tuple[date, str, bool]] = [
            (dia, s, False) for s in p.secoes if dia.isoformat() not in processadas.get(s, [])
        ]
        extras_em = meta.get("extras_verificadas_em")
        if extras_em is None or agora - datetime.fromisoformat(extras_em) >= INTERVALO_EXTRAS:
            dias_extras = [dia]
            if tempo.para_local(agora).time() < CORTE_EXTRAS_DIA_ANTERIOR:
                dias_extras.append(dia - timedelta(days=1))  # extra publicada tarde no dia anterior
            pendentes += [(d, s, True) for d in dias_extras for s in p.secoes_extras if s not in p.secoes]
        if not pendentes:
            return self._resultado(
                fonte, dia, processadas, [], ctx.anterior.hash_normalizado, extras_em=extras_em, extras_hash=extras_hash
            )
        if any(extra for _, _, extra in pendentes):
            extras_em = agora.isoformat()

        self._login(fonte, ctx, p)
        filtro = FiltroDou(p)
        candidatos: list[Candidato] = []
        edicoes: list[EdicaoInlabs] = []
        assinatura: list[str] = []
        ausentes: list[str] = []
        for data_ed, secao, extra in pendentes:
            obrigatoria = secao in p.secoes_obrigatorias and data_ed == dia
            conteudo = self._baixar_zip(ctx, p, data_ed, secao, agora, extra=extra, obrigatoria=obrigatoria)
            if conteudo is None:
                if not extra and self._ausente_apos_prazo(p, data_ed, agora):
                    ausentes.append(secao)
                continue  # ainda não publicada (antes do prazo, dia não útil ou extra inexistente)
            sha = hashlib.sha256(conteudo).hexdigest()
            chave_extra = f"{data_ed.isoformat()}/{secao}"
            if extra and extras_hash.get(chave_extra) == sha:
                continue  # extra sem novidade desde a última verificação
            arquivos = self._ler_zip(conteudo, p, secao)
            cands, etapa1, etapa2 = candidatos_da_edicao(data_ed, secao, arquivos, filtro)
            candidatos.extend(cands)
            edicoes.append(
                EdicaoInlabs(
                    data=data_ed,
                    secao=secao,
                    total_materias=len(arquivos),
                    etapa1=etapa1,
                    etapa2=etapa2,
                    filtro_versao=filtro.versao,
                    zip=Anexo(
                        url=f"inlabs://{data_ed.isoformat()}/{secao}.zip",
                        conteudo=conteudo,
                        tipo_mime="application/zip",
                        nome_original=f"{data_ed.isoformat()}-{secao}.zip",
                    ),
                )
            )
            assinatura.append(sha)
            if extra:
                extras_hash[chave_extra] = sha
            else:
                processadas.setdefault(secao, []).append(data_ed.isoformat())
                processadas[secao] = processadas[secao][-MAX_DATAS_LEMBRADAS:]
        if ausentes:
            # seção regular não obrigatória ausente depois do prazo: registra e tenta de novo na próxima execução
            log.warning(
                "seção do DOU ainda não publicada depois do prazo", extra={"secoes": ausentes, "data": dia.isoformat()}
            )
        extras_hash = {k: v for k, v in extras_hash.items() if k >= (dia - timedelta(days=2)).isoformat()}
        res = self._resultado(
            fonte,
            dia,
            processadas,
            candidatos,
            ctx.anterior.hash_normalizado,
            assinatura,
            extras_em=extras_em,
            extras_hash=extras_hash,
        )
        res.edicoes_inlabs = edicoes
        return res

    def _ausente_apos_prazo(self, p: ParametrosInlabs, dia: date, agora: datetime) -> bool:
        prazo = tempo.local_para_utc(dia, time.fromisoformat(p.prazo_publicacao))
        return calendario.dia_util(dia, set(p.feriados)) and agora >= prazo

    # ---- partes -----------------------------------------------------------------------------

    def _resultado(
        self,
        fonte,
        dia: date,
        processadas,
        candidatos,
        hash_anterior,
        assinatura=None,
        extras_em: str | None = None,
        extras_hash: dict[str, str] | None = None,
    ):
        if hash_anterior is not None and not candidatos and not assinatura:
            h = hash_anterior  # nenhuma edição nova baixada: sem mudança
        else:
            base = dia.isoformat() + "|" + "|".join(sorted(assinatura or [])) + "|" + repr(sorted(processadas.items()))
            h = normalizacao.hash_texto(base)
        return ResultadoColeta(
            hash_normalizado=h,
            versao_normalizacao=normalizacao.versao([]),
            url=fonte.url,
            candidatos=candidatos,
            total_candidatos=len(candidatos),
            metadados={
                "edicoes_processadas": processadas,
                "extras_verificadas_em": extras_em,
                "extras_processadas": extras_hash or {},
            },
        )

    def _login(self, fonte: FonteVigente, ctx: ContextoColeta, p: ParametrosInlabs) -> None:
        seg = ctx.segredos
        email = getattr(seg, "email", None)
        senha = getattr(seg, "senha", None)
        dominio = urlsplit(p.url_base).hostname
        if email is None or senha is None or not email.get_secret_value() or not senha.get_secret_value():
            raise FalhaColeta(
                "credencial_ausente", "credenciais do INLABS ausentes (INLABS_EMAIL/INLABS_SENHA)", dominio=dominio
            )
        try:
            ctx.http.post(
                f"{p.url_base}/logar.php",
                dados={"email": email.get_secret_value(), "password": senha.get_secret_value()},
                aceitar=(200,),
            )
        except FalhaColeta as falha:
            if falha.tipo == "acesso_negado":
                raise FalhaColeta(
                    "credencial_recusada", "login no INLABS recusado", dominio=dominio, bloqueio=True
                ) from None
            raise
        if not any(c.name == p.cookie_sessao for c in ctx.http.cookies.jar):
            raise FalhaColeta(  # suspende: repetir login recusado pode bloquear a conta (D001-17)
                "credencial_recusada", "login no INLABS recusado (sem cookie de sessão)", dominio=dominio, bloqueio=True
            )

    def _baixar_zip(
        self,
        ctx: ContextoColeta,
        p: ParametrosInlabs,
        dia: date,
        secao: str,
        agora: datetime,
        *,
        extra: bool = False,
        obrigatoria: bool = True,
    ) -> bytes | None:
        nome = f"{dia.isoformat()}-{secao}.zip"
        resp = ctx.http.get(
            f"{p.url_base}/index.php?p={dia.isoformat()}&dl={nome}",
            aceitar=(200, 404),
            tamanho_max_mb=p.max_zip_mb,
        )
        dia_util = calendario.dia_util(dia, set(p.feriados))
        prazo = tempo.local_para_utc(dia, time.fromisoformat(p.prazo_publicacao))
        if resp.status == 404 or not resp.conteudo:
            if dia_util and agora >= prazo and not extra and obrigatoria:
                raise FalhaColeta("zip_ausente", f"edição {nome} indisponível depois das {p.prazo_publicacao}")
            return None
        if not resp.conteudo.startswith(b"PK"):
            if resp.tipo_mime == "text/html" and (extra or not obrigatoria or not (dia_util and agora >= prazo)):
                return None  # página no lugar do ZIP antes do prazo: edição ainda não saiu
            raise FalhaColeta("zip_invalido", f"edição {nome} não é um ZIP")
        return resp.conteudo

    def _ler_zip(self, conteudo: bytes, p: ParametrosInlabs, secao: str):
        try:
            z = zipfile.ZipFile(io.BytesIO(conteudo))
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > p.max_arquivos_zip:
                raise FalhaColeta(
                    "zip_invalido", f"ZIP {secao} com {len(infos)} arquivos (limite {p.max_arquivos_zip})"
                )
            total = sum(i.file_size for i in infos)
            if total > p.max_descompactado_mb * 1024 * 1024:
                raise FalhaColeta("zip_invalido", f"ZIP {secao} descompactado passa de {p.max_descompactado_mb} MB")
            saida = []
            for i in infos:
                if not i.filename.lower().endswith(".xml"):
                    continue
                nome = i.filename.replace("\\", "/").rsplit("/", 1)[-1]
                saida.append((nome, z.read(i)))
            return saida
        except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError):
            raise FalhaColeta("zip_invalido", f"ZIP {secao} corrompido") from None


def _primeiro_texto(raiz, nome: str) -> str:
    for e in raiz.iter():
        if xmlseguro.local(e.tag) == nome:
            return " ".join("".join(e.itertext()).split())
    return ""


def _data_br(valor: str | None) -> datetime | None:
    if not valor:
        return None
    try:
        d = datetime.strptime(valor.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None
    return tempo.local_para_utc(d, time(0, 0))
