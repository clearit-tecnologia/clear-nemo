"""Coletor `inlabs`: DOU em XML pelo INLABS, com credencial (spec 001 §6.1 e §6.8).

- Credencial ausente = falha `credencial_ausente`; login recusado = `credencial_recusada`, sem
  nova tentativa de login (evita bloqueio da conta). Login verificado pelo cookie de sessão.
- Edição do dia em America/Sao_Paulo; seções configuráveis (padrão DO1, D001-07).
- Edição já processada = `sem_mudanca` sem nenhuma requisição (a fonte pode rodar de hora em hora
  até a edição sair). ZIP ausente em dia útil depois do prazo = `zip_ausente`; ZIP que não começa por
  `PK` ou corrompido = `zip_invalido`. Limites de nº de arquivos e de tamanho descompactado.
- Só viram item as matérias que casam com os termos (pré-filtro, suposição D001-15).
- XML lido sem resolver entidades nem acessar a rede; todo acesso pelo cliente educado.
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from datetime import date, datetime, time
from urllib.parse import urlsplit

from painel.coleta import chaves, normalizacao, xmlseguro
from painel.coleta.contrato import (
    Anexo,
    Candidato,
    ContextoColeta,
    FalhaColeta,
    FonteVigente,
    ResultadoColeta,
)
from painel.coleta.parametros import ParametrosInlabs
from painel.coleta.termos import Termos
from painel.nucleo import calendario, tempo

MAX_DATAS_LEMBRADAS = 10


class ColetorInlabs:
    tipo = "inlabs"
    Parametros = ParametrosInlabs

    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta:
        p = ParametrosInlabs.model_validate(fonte.parametros)
        agora = ctx.relogio.agora()
        dia = tempo.hoje_local_de(agora)
        processadas: dict[str, list[str]] = {
            s: list(v) for s, v in (ctx.anterior.metadados.get("edicoes_processadas") or {}).items()
        }
        pendentes = [s for s in p.secoes if dia.isoformat() not in processadas.get(s, [])]
        if not pendentes:
            return self._resultado(fonte, dia, processadas, [], ctx.anterior.hash_normalizado)

        self._login(fonte, ctx, p)
        termos = Termos(p.termos)
        candidatos: list[Candidato] = []
        assinatura: list[str] = []
        for secao in pendentes:
            conteudo = self._baixar_zip(ctx, p, dia, secao, agora)
            if conteudo is None:
                continue  # ainda não publicada (antes do prazo ou fim de semana)
            for nome, xml in self._ler_zip(conteudo, p, secao):
                raiz = xmlseguro.ler(xml, f"{secao}/{nome}")
                corpo = " ".join("".join(raiz.itertext()).split())
                if not termos.casa(corpo):
                    continue
                identifica = _primeiro_texto(raiz, "Identifica") or nome
                artigo = next((e for e in raiz.iter() if xmlseguro.local(e.tag) == "article"), None)
                publicado = _data_br(artigo.get("pubDate")) if artigo is not None else None
                url = f"inlabs://{dia.isoformat()}/{secao}/{nome}"
                metadados = {"secao": secao, "arquivo": nome, "termos": termos.encontrados(corpo)}
                if artigo is not None and artigo.get("pdfPage"):
                    metadados["pdf_page"] = artigo.get("pdfPage")
                candidatos.append(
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
                assinatura.append(hashlib.sha256(xml).hexdigest())
            processadas.setdefault(secao, []).append(dia.isoformat())
            processadas[secao] = processadas[secao][-MAX_DATAS_LEMBRADAS:]
        return self._resultado(fonte, dia, processadas, candidatos, None, assinatura)

    # ---- partes -----------------------------------------------------------------------------

    def _resultado(self, fonte, dia: date, processadas, candidatos, hash_anterior, assinatura=None):
        if hash_anterior is not None and not candidatos and assinatura is None:
            h = hash_anterior
        else:
            base = dia.isoformat() + "|" + "|".join(sorted(assinatura or [])) + "|" + repr(sorted(processadas.items()))
            h = normalizacao.hash_texto(base)
        return ResultadoColeta(
            hash_normalizado=h,
            versao_normalizacao=normalizacao.versao([]),
            url=fonte.url,
            candidatos=candidatos,
            total_candidatos=len(candidatos),
            metadados={"edicoes_processadas": processadas},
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
                raise FalhaColeta("credencial_recusada", "login no INLABS recusado", dominio=dominio) from None
            raise
        if not any(c.name == p.cookie_sessao for c in ctx.http.cookies.jar):
            raise FalhaColeta("credencial_recusada", "login no INLABS recusado (sem cookie de sessão)", dominio=dominio)

    def _baixar_zip(
        self, ctx: ContextoColeta, p: ParametrosInlabs, dia: date, secao: str, agora: datetime
    ) -> bytes | None:
        nome = f"{dia.isoformat()}-{secao}.zip"
        resp = ctx.http.get(
            f"{p.url_base}/index.php?p={dia.isoformat()}&dl={nome}",
            aceitar=(200, 404),
            tamanho_max_mb=p.max_descompactado_mb,
        )
        dia_util = calendario.dia_util(dia, set(p.feriados))
        prazo = tempo.local_para_utc(dia, time.fromisoformat(p.prazo_publicacao))
        if resp.status == 404 or not resp.conteudo:
            if dia_util and agora >= prazo:
                raise FalhaColeta("zip_ausente", f"edição {nome} indisponível depois das {p.prazo_publicacao}")
            return None
        if not resp.conteudo.startswith(b"PK"):
            if resp.tipo_mime == "text/html" and not (dia_util and agora >= prazo):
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
        except zipfile.BadZipFile:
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
