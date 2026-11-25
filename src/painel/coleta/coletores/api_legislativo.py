"""Coletor `api_legislativo`: proposições da Câmara e do Senado (spec 001 §6.11). Papel complementar.

- Busca diária por termos (LC 214/2025, LC 227/2026, IBS, CBS, reforma tributária) em ementa e
  indexação, com casamento por palavra inteira sem acento/caixa; acompanha a tramitação das já
  conhecidas. Guarda só tipo, número, ano, ementa, situação, data do último andamento e link
  (nunca o inteiro teor).
- Uma proposição = um item. Andamento novo = evento de tramitação; `andamentos_relevantes`
  (D001-13, lista configurável) marca os relevantes.
- Sanção com norma gerada → `chave_referida` → vínculo quando a lei for coletada.
- Senado com correspondência para a Câmara → ocorrência no item da Câmara.
- Resposta com erro, fora do formato ou sem campos obrigatórios = falha.

Formatos: Câmara API v2 (`/proposicoes`, `/proposicoes/{id}`, `/proposicoes/{id}/tramitacoes`);
Senado `materia/pesquisa/lista.json` e `materia/movimentacoes/{codigo}.json`. Fixtures sintéticas
até a validação com as APIs reais (D001-02).
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from painel.coleta import chaves, normalizacao
from painel.coleta.contrato import (
    Candidato,
    ContextoColeta,
    FalhaColeta,
    FonteVigente,
    ResultadoColeta,
    TramitacaoColetada,
)
from painel.coleta.http import falha_desafio, parece_desafio
from painel.coleta.parametros import ParametrosLegislativo
from painel.coleta.termos import Termos
from painel.nucleo import tempo

CAMPOS_PADRAO = {
    "camara": ["id", "siglaTipo", "numero", "ano", "ementa"],
    "senado": ["Codigo", "Sigla", "Numero", "Ano", "Ementa"],
}


def chave_proposicao(casa: str, sigla: str, numero: Any, ano: Any) -> str:
    return f"proposicao-{casa}:{str(sigla).strip().upper()}-{int(numero)}/{int(ano)}"


def _json(resp, origem: str) -> Any:
    try:
        return json.loads(resp.conteudo)
    except (ValueError, UnicodeDecodeError):
        if parece_desafio(resp.conteudo):
            raise falha_desafio(resp.url, resp.conteudo) from None
        raise FalhaColeta("formato_invalido", f"resposta não é JSON em {origem}") from None


def _exigir(obj: Any, campos: list[str], origem: str) -> None:
    if not isinstance(obj, dict):
        raise FalhaColeta("formato_invalido", f"registro fora do formato em {origem}")
    faltando = [c for c in campos if obj.get(c) in (None, "")]
    if faltando:
        raise FalhaColeta("formato_invalido", f"campos obrigatórios ausentes em {origem}: {', '.join(faltando)}")


def _data(valor: str | None) -> datetime | None:
    if not valor:
        return None
    try:
        d = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        try:
            d = datetime.strptime(str(valor)[:10], "%d/%m/%Y")
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=tempo.FUSO_LOCAL)
    return d.astimezone(UTC)


class ColetorLegislativo:
    tipo = "api_legislativo"
    Parametros = ParametrosLegislativo

    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta:
        p = ParametrosLegislativo.model_validate(fonte.parametros)
        termos = Termos(p.termos)
        relevantes = Termos(p.andamentos_relevantes)
        regra = hashlib.sha256(json.dumps(p.andamentos_relevantes, ensure_ascii=False).encode()).hexdigest()[:12]
        campos = p.campos_obrigatorios or CAMPOS_PADRAO[p.casa]
        base = fonte.url.rstrip("/")
        if p.casa == "camara":
            cands = self._camara(base, ctx, p, termos, relevantes, regra, campos)
        else:
            cands = self._senado(base, ctx, p, termos, relevantes, regra, campos)
        assinatura = sorted(
            f"{c.chave_canonica}|{','.join(sorted(t.id_externo for t in c.tramitacoes))}|{c.chave_referida}"
            for c in cands
        )
        return ResultadoColeta(
            hash_normalizado=normalizacao.hash_texto("\n".join(assinatura)),
            versao_normalizacao=normalizacao.versao([regra]),
            url=fonte.url,
            candidatos=cands,
            total_candidatos=len(cands),
        )

    # ---- comum ------------------------------------------------------------------------------

    def _tramitacao(
        self,
        id_externo: str,
        quando: datetime | None,
        situacao: str | None,
        descricao: str,
        relevantes: Termos,
        regra: str,
    ) -> TramitacaoColetada:
        texto = f"{situacao or ''} {descricao}"
        return TramitacaoColetada(
            id_externo=id_externo,
            ocorrido_em=quando or datetime(1970, 1, 1, tzinfo=UTC),
            situacao=situacao,
            descricao=descricao[:2000],
            relevante=relevantes.casa(texto),
            regra_versao=regra,
        )

    def _norma_gerada(self, tramitacoes: list[TramitacaoColetada]) -> str | None:
        for t in sorted(tramitacoes, key=lambda x: x.ocorrido_em, reverse=True):
            texto = f"{t.situacao or ''} {t.descricao}"
            if any(k in texto.lower() for k in ("norma jur", "sanç", "sancion", "transformad")):
                chave = chaves.chave_ato(texto)
                if chave:
                    return chave
        return None

    # ---- Câmara -----------------------------------------------------------------------------

    def _camara(self, base, ctx, p, termos, relevantes, regra, campos) -> list[Candidato]:
        inicio = (tempo.hoje_local_de(ctx.relogio.agora()) - timedelta(days=p.dias_busca)).isoformat()
        ids: dict[int, dict[str, Any]] = {}
        for termo in p.termos:
            url = f"{base}/proposicoes?" + urlencode(
                {
                    "keywords": termo,
                    "dataApresentacaoInicio": inicio,
                    "ordem": "ASC",
                    "ordenarPor": "id",
                    "itens": p.itens_por_pagina,
                }
            )
            for _ in range(p.max_paginas):
                dados = _json(ctx.http.get(url, cabecalhos={"Accept": "application/json"}), url)
                if not isinstance(dados, dict) or not isinstance(dados.get("dados"), list):
                    raise FalhaColeta("formato_invalido", f"resposta sem 'dados' em {url}")
                for prop in dados["dados"]:
                    _exigir(prop, campos, url)
                    ids.setdefault(int(prop["id"]), prop)
                prox = next((lk.get("href") for lk in dados.get("links") or [] if lk.get("rel") == "next"), None)
                if not prox:
                    break
                url = prox
        conhecidas = {chave: info for chave, info in ctx.anterior.proposicoes.items()}
        saida = []
        vistos: set[str] = set()
        for pid, prop in ids.items():
            chave = chave_proposicao("camara", prop["siglaTipo"], prop["numero"], prop["ano"])
            det = _json(
                ctx.http.get(f"{base}/proposicoes/{pid}", cabecalhos={"Accept": "application/json"}),
                f"proposição {pid}",
            ).get("dados")
            if not isinstance(det, dict):
                raise FalhaColeta("formato_invalido", f"detalhe da proposição {pid} fora do formato")
            if chave not in conhecidas and not termos.casa(f"{prop.get('ementa', '')} {det.get('keywords') or ''}"):
                continue  # a busca da API é ampla; vale o casamento por palavra inteira
            saida.append(self._candidato_camara(base, ctx, pid, prop, det, chave, relevantes, regra))
            vistos.add(chave)
        for chave in conhecidas:
            if chave in vistos or not chave.startswith("proposicao-camara:"):
                continue
            pid = ctx.anterior.proposicoes[chave].get("id_externo")
            if pid is None:
                continue
            det = _json(
                ctx.http.get(f"{base}/proposicoes/{pid}", cabecalhos={"Accept": "application/json"}),
                f"proposição {pid}",
            ).get("dados")
            _exigir(det, campos, f"proposição {pid}")
            saida.append(self._candidato_camara(base, ctx, int(pid), det, det, chave, relevantes, regra))
        return saida

    def _candidato_camara(self, base, ctx, pid, prop, det, chave, relevantes, regra) -> Candidato:
        tram = _json(
            ctx.http.get(f"{base}/proposicoes/{pid}/tramitacoes", cabecalhos={"Accept": "application/json"}),
            f"tramitações {pid}",
        ).get("dados")
        if not isinstance(tram, list):
            raise FalhaColeta("formato_invalido", f"tramitações da proposição {pid} fora do formato")
        tramitacoes = [
            self._tramitacao(
                f"{t.get('sequencia')}",
                _data(t.get("dataHora")),
                t.get("descricaoSituacao"),
                " ".join(x for x in (t.get("descricaoTramitacao"), t.get("despacho")) if x),
                relevantes,
                regra,
            )
            for t in tram
            if t.get("sequencia") is not None
        ]
        status = det.get("statusProposicao") or {}
        ultimo = max((t.ocorrido_em for t in tramitacoes), default=None)
        sigla, numero, ano = prop["siglaTipo"], prop["numero"], prop["ano"]
        return Candidato(
            url=f"https://www.camara.leg.br/propostas-legislativas/{pid}",
            titulo=f"{sigla} {numero}/{ano} — {prop['ementa']}"[:500],
            natureza="proposicao",
            chave_canonica=chave,
            chave_referida=self._norma_gerada(tramitacoes),
            publicado_em=_data(det.get("dataApresentacao")),
            tramitacoes=tramitacoes,
            metadados={
                "casa": "camara",
                "chave": chave,
                "id_externo": str(pid),
                "tipo": sigla,
                "numero": numero,
                "ano": ano,
                "ementa": prop["ementa"],
                "situacao": status.get("descricaoSituacao"),
                "ultimo_andamento_em": ultimo.isoformat() if ultimo else None,
            },
        )

    # ---- Senado -----------------------------------------------------------------------------

    def _senado(self, base, ctx, p, termos, relevantes, regra, campos) -> list[Candidato]:
        inicio = (tempo.hoje_local_de(ctx.relogio.agora()) - timedelta(days=p.dias_busca)).strftime("%Y%m%d")
        materias: dict[str, dict[str, Any]] = {}
        for termo in p.termos:
            url = f"{base}/materia/pesquisa/lista.json?" + urlencode(
                {"palavraChave": termo, "dataInicioApresentacao": inicio}
            )
            dados = _json(ctx.http.get(url, cabecalhos={"Accept": "application/json"}), url)
            try:
                lista = dados["PesquisaBasicaMateria"].get("Materias", {}) or {}
            except (KeyError, TypeError, AttributeError):
                raise FalhaColeta("formato_invalido", f"resposta sem 'PesquisaBasicaMateria' em {url}") from None
            itens = lista.get("Materia", []) if isinstance(lista, dict) else []
            if isinstance(itens, dict):
                itens = [itens]
            for m in itens:
                _exigir(m, campos, url)
                materias.setdefault(str(m["Codigo"]), m)
        for chave, info in ctx.anterior.proposicoes.items():
            if chave.startswith("proposicao-senado:") and info.get("id_externo") and info["id_externo"] not in materias:
                materias[info["id_externo"]] = {"_conhecida": chave}
        saida = []
        for codigo, m in materias.items():
            mov = _json(
                ctx.http.get(f"{base}/materia/movimentacoes/{codigo}.json", cabecalhos={"Accept": "application/json"}),
                f"matéria {codigo}",
            )
            try:
                mat = mov["MovimentacaoMateria"]["Materia"]
            except (KeyError, TypeError):
                raise FalhaColeta("formato_invalido", f"movimentações da matéria {codigo} fora do formato") from None
            ident = mat.get("IdentificacaoMateria") or {}
            if "_conhecida" in m:
                m = {
                    "Codigo": codigo,
                    "Sigla": ident.get("SiglaSubtipoMateria"),
                    "Numero": ident.get("NumeroMateria"),
                    "Ano": ident.get("AnoMateria"),
                    "Ementa": (mat.get("DadosBasicosMateria") or {}).get("EmentaMateria"),
                }
                _exigir(m, campos, f"matéria {codigo}")
            chave = chave_proposicao("senado", m["Sigla"], m["Numero"], m["Ano"])
            if chave not in ctx.anterior.proposicoes and not termos.casa(f"{m['Ementa']} {m.get('Indexacao') or ''}"):
                continue
            informes = mat.get("Informes") or []
            if isinstance(informes, dict):
                informes = [informes]
            tramitacoes = [
                self._tramitacao(
                    str(i.get("Codigo") or i.get("Sequencia")),
                    _data(i.get("Data")),
                    (i.get("Situacao") or {}).get("Descricao")
                    if isinstance(i.get("Situacao"), dict)
                    else i.get("Situacao"),
                    str(i.get("Descricao") or ""),
                    relevantes,
                    regra,
                )
                for i in informes
                if (i.get("Codigo") or i.get("Sequencia")) is not None
            ]
            corresp = None
            outro = mat.get("CasaIniciadora") or {}
            if (
                isinstance(outro, dict)
                and str(outro.get("Sigla", "")).upper() in ("CD", "CAMARA")
                and outro.get("Numero")
            ):
                corresp = chave_proposicao(
                    "camara", outro.get("SiglaTipo") or m["Sigla"], outro["Numero"], outro.get("Ano") or m["Ano"]
                )
            ultimo = max((t.ocorrido_em for t in tramitacoes), default=None)
            saida.append(
                Candidato(
                    url=f"https://www25.senado.leg.br/web/atividade/materias/-/materia/{codigo}",
                    titulo=f"{m['Sigla']} {m['Numero']}/{m['Ano']} — {m['Ementa']}"[:500],
                    natureza="proposicao",
                    chave_canonica=chave,
                    chave_correspondente=corresp,
                    chave_referida=self._norma_gerada(tramitacoes),
                    tramitacoes=tramitacoes,
                    metadados={
                        "casa": "senado",
                        "chave": chave,
                        "id_externo": codigo,
                        "tipo": m["Sigla"],
                        "numero": m["Numero"],
                        "ano": m["Ano"],
                        "ementa": m["Ementa"],
                        "situacao": tramitacoes[-1].situacao if tramitacoes else None,
                        "ultimo_andamento_em": ultimo.isoformat() if ultimo else None,
                    },
                )
            )
        return saida
