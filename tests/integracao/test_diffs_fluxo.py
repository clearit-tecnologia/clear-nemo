"""Diffs de ponta a ponta: NT fictícia em PDF (CA002-09 a 12) e tabela cClassTrib (CA002-16)."""

from datetime import timedelta
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle

from painel.coleta import executor
from tests.integracao.classificacao_aux import contexto, processar_tudo
from tests.integracao.coleta_aux import ambiente, consulta, fonte
from tests.servidor_falso import RespostaFalsa

CAB_L = ["#", "Campo", "Ele", "Pai", "Tipo", "Ocor.", "Tam.", "Descrição"]
CAB_R = ["Regra", "Campo", "Descrição", "Efeito"]


def nt_pdf(
    destino: Path, versao: str, tam: str, *, campo_novo: bool, condicao: str, regra_nova: bool, producao: str
) -> bytes:
    estilo = getSampleStyleSheet()["Normal"]
    grade = TableStyle([("GRID", (0, 0), (-1, -1), 0.5, "black")])
    leiaute = [
        CAB_L,
        ["UB01", "gIBSCBS", "G", "imposto", "", "0-1", "", "Grupo IBS/CBS"],
        ["UB12", "cClassTrib", "E", "gIBSCBS", "N", "1-1", tam, "Código de classificação"],
    ]
    if campo_novo:
        leiaute.append(["UB13", "vRedutor", "E", "gIBSCBS", "N", "0-1", "13v2", "Valor do redutor"])
    regras = [CAB_R, ["UB12-10", "cClassTrib", f"Rejeição se {condicao}", "Rej."]]
    if regra_nova:
        regras.append(["UB13-10", "vRedutor", "Rejeição se vRedutor negativo", "Rej."])
    doc = SimpleDocTemplate(str(destino), pagesize=A4)
    doc.build(
        [
            Paragraph(f"Nota Técnica 2025.002 — Versão {versao}. Leiaute da NF-e para o IBS e a CBS.", estilo),
            Paragraph("Cronograma de implantação.", estilo),
            Paragraph("Ambiente de homologação a partir de 05/01/2027.", estilo),
            Paragraph(f"Ambiente de produção a partir de {producao}.", estilo),
            PageBreak(),
            Paragraph("Leiaute do grupo IBS/CBS", estilo),
            Table(leiaute, style=grade),
            PageBreak(),
            Paragraph("Regras de validação", estilo),
            Table(regras, style=grade),
        ]
    )
    return destino.read_bytes()


def test_diff_de_nt_entre_versoes(banco, servidor, tmp_path):
    v120 = nt_pdf(
        tmp_path / "a.pdf",
        "1.20",
        "3",
        campo_novo=False,
        condicao="cClassTrib inexistente",
        regra_nova=False,
        producao="01/02/2027",
    )
    v130 = nt_pdf(
        tmp_path / "b.pdf",
        "1.30",
        "6",
        campo_novo=True,
        condicao="cClassTrib inexistente na tabela vigente",
        regra_nova=True,
        producao="01/03/2027",
    )
    s = servidor()
    s.definir("/robots.txt", "")
    base = "<html><body><div id='conteudoDinamico'>" + "Notas técnicas publicadas no portal da NF-e. " * 6
    link120 = '<a href="/nt-2025-002-v120.pdf">Nota Técnica 2025.002 - Versão 1.20</a>'
    link130 = '<a href="/nt-2025-002-v130.pdf">Nota Técnica 2025.002 - Versão 1.30</a>'
    s.definir("/nts", base + link120 + "</div></body></html>", base + link120 + link130 + "</div></body></html>")
    s.definir("/nt-2025-002-v120.pdf", RespostaFalsa(200, v120, {"Content-Type": "application/pdf"}))
    s.definir("/nt-2025-002-v130.pdf", RespostaFalsa(200, v130, {"Content-Type": "application/pdf"}))
    fonte(
        banco,
        "nfe-notas-tecnicas",
        "html",
        s.url("/nts"),
        parametros={"seletor_conteudo": "#conteudoDinamico", "regra_chave": "nota_tecnica_nfe"},
    )
    amb = ambiente(banco, tmp_path)
    ctx = contexto(banco, amb)
    executor.executar(amb, "nfe-notas-tecnicas")
    processar_tudo(ctx)
    amb.relogio.avancar(timedelta(hours=6))
    executor.executar(amb, "nfe-notas-tecnicas")
    processar_tudo(ctx)

    diff = consulta(banco, "SELECT * FROM classificacao.diff_nt")
    assert len(diff) == 1
    d = diff[0]
    assert (d["nt_portal"], d["nt_numero"], d["versao_anterior"], d["versao_nova"]) == (
        "nfe",
        "2025.002",
        "1.20",
        "1.30",
    )
    assert (d["qtd_campos"], d["qtd_regras"], d["qtd_datas"], d["sem_alteracao_estrutural"]) == (2, 2, 1, False)
    entradas = consulta(
        banco,
        "SELECT secao, operacao, chave, atributo, valor_anterior, valor_novo, pagina_nova "
        "FROM classificacao.diff_nt_entrada ORDER BY secao, chave",
    )
    resumo = {(e["secao"], e["operacao"], e["chave"], e["atributo"]) for e in entradas}
    assert resumo == {
        ("campo", "alterado", "UB12", "tamanho"),
        ("campo", "incluido", "UB13", None),
        ("regra", "alterado", "UB12-10", "texto"),
        ("regra", "incluido", "UB13-10", None),
        ("data", "alterado", "producao", "data"),
    }  # CA002-09, 10 e 11
    tam = next(e for e in entradas if e["chave"] == "UB12")
    assert (tam["valor_anterior"], tam["valor_novo"], tam["pagina_nova"]) == ("3", "6", 2)
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'classificacao.diff_nt_gerado'")[0]["payload"]
    assert ev["producao_nova"] == "2027-03-01"
    texto = amb.armazenamento.abrir(d["diff_textual_sha256"]).decode()
    assert "01/03/2027" in texto


def test_diff_de_tabela_sem_llm(banco, servidor, tmp_path):
    h1 = "CST;cClassTrib;Descrição\n000;000001;Tributação integral\n200;200001;Redução de 60%\n"
    h2 = (
        "CST;cClassTrib;Descrição\n000;000001;Tributação integral\n200;200001;Redução de 60% (art. 138)\n"
        "410;410001;Imunidade\n"
    )
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/cclasstrib.csv", *[RespostaFalsa(200, x.encode(), {"Content-Type": "text/csv"}) for x in (h1, h2)])
    fonte(
        banco,
        "svrs-cclasstrib",
        "tabela",
        s.url("/cclasstrib.csv"),
        diaria_apos="07:00",
        intervalo=None,
        parametros={"formato": "csv", "colunas_obrigatorias": ["CST", "cClassTrib"], "minimo_linhas": 2},
    )
    amb = ambiente(banco, tmp_path)
    ctx = contexto(banco, amb, ia=object())  # IA "ligada": tabela é 100% regra
    executor.executar(amb, "svrs-cclasstrib")
    executor.executar(amb, "svrs-cclasstrib")
    processar_tudo(ctx)
    d = consulta(banco, "SELECT * FROM classificacao.diff_tabela")[0]
    assert (d["qtd_incluidos"], d["qtd_removidos"], d["qtd_alterados"]) == (1, 0, 1)
    ent = consulta(
        banco,
        "SELECT codigo, operacao, coluna, valor_anterior, valor_novo "
        "FROM classificacao.diff_tabela_entrada ORDER BY codigo",
    )
    assert [(e["codigo"], e["operacao"], e["coluna"]) for e in ent] == [
        ("200001", "alterado", "Descrição"),
        ("410001", "incluido", None),
    ]
    c = consulta(banco, "SELECT tipo, tributos, temas, vigencia_estado FROM classificacao.vigente")[0]
    assert (c["tipo"], c["tributos"], c["temas"], c["vigencia_estado"]) == (
        "tabela",
        ["CBS", "IBS"],
        ["cclasstrib"],
        "nao_aplicavel",
    )
    assert consulta(banco, "SELECT count(*) AS n FROM nucleo.trabalho WHERE fila = 'ia'")[0]["n"] == 0
