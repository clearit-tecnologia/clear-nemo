"""Coletor `tabela`: arquivo das tabelas de CST e cClassTrib do Portal DF-e SVRS (spec 001 §6.10, RF02).

Baixa o arquivo (URL direta ou link achado na página por `seletor_link_arquivo`), arquiva com hash e
cria nova `documento_versao` + `coleta.tabela_nova_versao` quando o hash muda. Arquivo que não abre,
sem as colunas obrigatórias ou abaixo do mínimo de linhas = falha `formato_invalido`, nunca "sem mudança".

Formato real em aberto (D001-12): `csv` valida colunas e linhas com a stdlib; `xlsx` e `pdf` só
conferem a assinatura do arquivo (validação de colunas de XLSX entra com openpyxl se a D001-12
confirmar XLSX); `desconhecido` só exige arquivo não vazio.
"""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import PurePosixPath
from urllib.parse import urljoin, urlsplit

from painel.coleta.contrato import Anexo, Candidato, ContextoColeta, FalhaColeta, FonteVigente, ResultadoColeta
from painel.coleta.normalizacao import hash_texto, html_para_soup
from painel.coleta.parametros import ParametrosTabela
from painel.nucleo.arquivos import sha256


def validar(conteudo: bytes, p: ParametrosTabela, origem: str) -> int:
    """Valida o arquivo pelo formato. Devolve o nº de linhas de dados (0 quando não se aplica)."""
    if not conteudo:
        raise FalhaColeta("formato_invalido", f"arquivo vazio em {origem}")
    if p.formato == "csv":
        try:
            texto = conteudo.decode(p.codificacao_csv)
        except (UnicodeDecodeError, LookupError):
            raise FalhaColeta("formato_invalido", f"CSV em {origem} não está em {p.codificacao_csv}") from None
        linhas = list(csv.reader(io.StringIO(texto), delimiter=p.separador_csv))
        if not linhas:
            raise FalhaColeta("formato_invalido", f"CSV vazio em {origem}")
        cabecalho = [c.strip().lower() for c in linhas[0]]
        faltando = [c for c in p.colunas_obrigatorias if c.strip().lower() not in cabecalho]
        if faltando:
            raise FalhaColeta("formato_invalido", f"colunas ausentes em {origem}: {', '.join(faltando)}")
        dados = [linha for linha in linhas[1:] if any(c.strip() for c in linha)]
        if len(dados) < p.minimo_linhas:
            raise FalhaColeta("formato_invalido", f"{len(dados)} linha(s) em {origem}; mínimo {p.minimo_linhas}")
        return len(dados)
    if p.formato == "xlsx":
        try:
            with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
                if "xl/workbook.xml" not in z.namelist():
                    raise FalhaColeta("formato_invalido", f"arquivo em {origem} não é uma planilha XLSX")
        except zipfile.BadZipFile:
            raise FalhaColeta("formato_invalido", f"XLSX corrompido em {origem}") from None
        return 0
    if p.formato == "pdf" and not conteudo.startswith(b"%PDF"):
        raise FalhaColeta("formato_invalido", f"arquivo em {origem} não é PDF")
    return 0


class ColetorTabela:
    tipo = "tabela"
    Parametros = ParametrosTabela

    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta:
        p = ParametrosTabela.model_validate(fonte.parametros)
        url_arquivo = fonte.url
        if p.seletor_link_arquivo:
            pagina = ctx.http.get(fonte.url)
            soup = html_para_soup(pagina.conteudo, pagina.cabecalhos.get("content-type"))
            link = soup.select_one(p.seletor_link_arquivo)
            if link is None or not link.get("href"):
                raise FalhaColeta("seletor_ausente", f"link do arquivo ('{p.seletor_link_arquivo}') não encontrado")
            url_arquivo = urljoin(pagina.url, link["href"])
        resp = ctx.http.get(url_arquivo)
        linhas = validar(resp.conteudo, p, url_arquivo)
        nome = PurePosixPath(urlsplit(url_arquivo).path).name or None
        anexo = Anexo(url=url_arquivo, conteudo=resp.conteudo, tipo_mime=resp.tipo_mime, nome_original=nome)
        return ResultadoColeta(
            hash_normalizado=hash_texto(sha256(resp.conteudo)),
            url=url_arquivo,
            candidatos=[
                Candidato(
                    url=url_arquivo,
                    titulo=f"{fonte.nome} — arquivo publicado",
                    natureza="documento",
                    chave_canonica=f"tabela:{fonte.codigo}",
                    anexo=anexo,
                    tabela=True,
                )
            ],
            total_candidatos=1,
            metadados={"linhas": linhas, "formato": p.formato},
        )
