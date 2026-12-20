"""Contrato da API JSON (sem banco): fixtures de exemplo validadas contra os modelos, OpenAPI versionado em dia e
mensagens de validação em pt-BR."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import BaseModel

from painel.web.api import contrato, esquemas
from painel.web.api import erros as erros_api

RAIZ = Path(__file__).resolve().parents[2]
FIXTURES = RAIZ / "tests" / "fixtures" / "api"
CONTRATO = RAIZ / contrato.ARQUIVO_PADRAO

MODELOS: dict[str, type[BaseModel]] = {
    "sessao.json": esquemas.Sessao,
    "entrada.json": esquemas.Entrada,
    "entrada_ja_autenticado.json": esquemas.Entrada,
    "corpo_entrar.json": esquemas.Entrar,
    "entrada_resultado.json": esquemas.ResultadoEntrada,
    "saida_resultado.json": esquemas.ResultadoSaida,
    "erro_credencial.json": esquemas.Erro,
    "erro_bloqueio.json": esquemas.Erro,
    "estado.json": esquemas.Estado,
    "dashboard_leitura.json": esquemas.Dashboard,
    "pagina_prioridades.json": esquemas.PaginaPrioridades,
    "vigencias.json": esquemas.PaginaVigencias,
    "zona_franca.json": esquemas.PaginaZonaFranca,
    "pendencia.json": esquemas.PaginaPendencia,
    "feed_governo.json": esquemas.Feed,
    "tema_novidades.json": esquemas.NovidadesTema,
    "item.json": esquemas.DetalheItem,
    "item_texto.json": esquemas.TextoItem,
    "descartados.json": esquemas.Descartados,
    "resumo_do_dia.json": esquemas.ResumoDia,
    "resumo_do_dia_leitura.json": esquemas.ResumoDia,
    "erro_sem_sessao.json": esquemas.Erro,
    "erro_csrf.json": esquemas.Erro,
    "erro_perfil.json": esquemas.Erro,
    "erro_validacao.json": esquemas.Erro,
    "erro_conflito.json": esquemas.Erro,
    "corpo_reclassificar.json": esquemas.Reclassificar,
    "corpo_confirmar_descarte.json": esquemas.ConfirmarDescarte,
    # F2: revisão, plano de ação, alertas e chatbot
    "revisao_fila.json": esquemas.ListaRevisao,
    "revisao_detalhe.json": esquemas.DetalheRevisao,
    "revisao_detalhe_leitura.json": esquemas.DetalheRevisao,
    "revisao_resultado.json": esquemas.ResultadoRevisao,
    "revisao_proposta_acoes.json": esquemas.PropostaAcoes,
    "revisao_resultado_geracao.json": esquemas.ResultadoGeracao,
    "acoes.json": esquemas.ListaAcoes,
    "acao.json": esquemas.DetalheAcao,
    "acao_resultado_evidencia.json": esquemas.ResultadoAcao,
    "alertas.json": esquemas.ListaAlertas,
    "alerta.json": esquemas.DetalheAlerta,
    "alertas_marcacao.json": esquemas.ResultadoMarcacao,
    "chat_resposta.json": esquemas.ResultadoPergunta,
    "chat_resposta_mascarada.json": esquemas.ResultadoPergunta,
    "chat_pergunta_gravada.json": esquemas.PerguntaGravada,
    "chat_historico.json": esquemas.HistoricoChat,
    "corpo_decidir_revisao.json": esquemas.DecidirRevisao,
    "corpo_ajustar_revisao.json": esquemas.AjustarRevisao,
    "corpo_gerar_acoes.json": esquemas.GerarAcoes,
    "corpo_mudar_status.json": esquemas.MudarStatus,
    "corpo_encerrar_acao.json": esquemas.EncerrarAcao,
    "corpo_marcar_lidos.json": esquemas.MarcarLidos,
    "corpo_pergunta.json": esquemas.Pergunta,
    # 007, lote 2: fila, cancelamento e estado do chatbot
    "chat_estado.json": esquemas.EstadoChat,
    "chat_cancelada.json": esquemas.PerguntaCancelada,
    "erro_chat_fila_cheia.json": esquemas.ErroChat,
    "erro_chat_em_andamento.json": esquemas.ErroChat,
    "erro_chat_ja_terminou.json": esquemas.ErroCancelamento,
}


def test_toda_fixture_tem_modelo():
    assert {p.name for p in FIXTURES.glob("*.json")} == set(MODELOS)


@pytest.mark.parametrize("nome", sorted(MODELOS))
def test_fixture_valida_contra_o_modelo(nome):
    """Ida e volta sem perda: nenhum campo a mais nem a menos que o contrato (erros e entrada omitem os nulos)."""
    dados = json.loads((FIXTURES / nome).read_text(encoding="utf-8"))
    modelo = MODELOS[nome].model_validate(dados)
    assert modelo.model_dump(mode="json", exclude_none=nome.startswith(("erro_", "entrada"))) == dados


def test_limites_do_corpo_de_entrada():
    """O formulário `POST /entrar` saiu (ADR-100, 20/12/2026): os limites ficam só no corpo da API; o `destino`
    aceito no corpo cobre o dobro do que `destino_seguro` deixa passar (o excesso vira o início da SPA)."""
    from painel.web.rotas import acesso

    limites = {nome: campo.metadata[0].max_length for nome, campo in esquemas.Entrar.model_fields.items()}
    assert limites == {"usuario": 200, "senha": 1024, "destino": acesso.LIMITE_DESTINO * 2}
    assert erros_api.ENTRAR_SPA == acesso.ENTRAR_SPA


def test_fixtures_de_leitura_e_do_resumo():
    dashboard = json.loads((FIXTURES / "dashboard_leitura.json").read_text(encoding="utf-8"))
    assert dashboard["pendencias"] is None
    resumo = json.loads((FIXTURES / "resumo_do_dia.json").read_text(encoding="utf-8"))
    assert 1 <= len(resumo["frases"]) <= 7 and resumo["presumidos"] == []  # DSH-12 definido em 15/12/2026
    assert all("R$" not in f["texto"] for f in resumo["frases"])
    assert set(resumo["contagens"]) == set(esquemas.ContagensResumo.model_fields)


def test_fixtures_da_f2():
    def ler(nome: str) -> dict:
        return json.loads((FIXTURES / nome).read_text(encoding="utf-8"))

    leitura = ler("revisao_detalhe_leitura.json")
    assert leitura["pode_decidir"] is False and leitura["pode_gerar"] is False
    assert ler("revisao_detalhe.json")["pode_decidir"] is True
    alerta = ler("alerta.json")
    assert alerta["corpo_blocos"]["titulo"] and "<" not in json.dumps(alerta["corpo_blocos"], ensure_ascii=False)
    mascarada = ler("chat_resposta_mascarada.json")
    assert mascarada["pergunta"].count("[CPF]") == 1 and "[cliente do setor público]" in mascarada["pergunta"]
    assert mascarada["mascaras"]["cpf"] == 1 and mascarada["mascaras"]["cliente_publico"] == 1
    citacoes = ler("chat_resposta.json")["resposta"]["citacoes"]
    assert {c["origem"] for c in citacoes} == {"norma", "diagnostico"} and all(c["vigente"] for c in citacoes)
    assert all((c["origem"] == "diagnostico") == (c["rotulo"] is not None) for c in citacoes)
    hrefs_versao = [c["versao_href"] for c in citacoes if c["versao_href"]]
    assert hrefs_versao and all(h.startswith("/itens/") and h.endswith("/original") for h in hrefs_versao)
    # PRESUMIDO(fis-d007-texto-href): norma com extração → texto arquivado no visualizador; diagnóstico → null
    assert all((c["texto_href"] is None) == (c["origem"] == "diagnostico") for c in citacoes)
    assert all(c["texto_href"].startswith(c["item_href"] + "/texto?extracao=") for c in citacoes if c["texto_href"])
    historico = ler("chat_historico.json")
    assert historico["escopo"] == "proprio" and all("trecho" not in f for x in historico["linhas"] for f in x["fontes"])
    hrefs = [a["href"] for a in ler("acoes.json")["acoes"]] + [a["href"] for a in ler("alertas.json")["alertas"]]
    assert hrefs and all(h.startswith(("/acoes/", "/alertas/")) for h in hrefs)  # telas atuais; a SPA mapeia
    assert all(e["href"].startswith("/acoes/") for e in ler("acao.json")["evidencias"])


def test_corpo_html_documentado_como_so_previa():
    descricao = esquemas.DetalheAlerta.model_fields["corpo_html"].description or ""
    assert "SÓ PARA A PRÉVIA" in descricao and "corpo_blocos" in descricao


def test_contrato_versionado_em_dia():
    """Mudou `esquemas` ou uma rota da API? Rode `painel web exportar-contrato` e versione o arquivo."""
    assert CONTRATO.read_text(encoding="utf-8") == contrato.serializar(contrato.gerar())


def test_contrato_so_tem_a_api_e_erros_no_formato_do_painel():
    c = contrato.gerar()
    assert c["paths"] and all(p.startswith("/api/") for p in c["paths"])
    assert {"/api/sessao", "/api/sessao/entrada", "/api/sessao/sair",
            "/api/estado", "/api/dashboard", "/api/prioridades", "/api/vigencias", "/api/zona-franca",
            "/api/temas/{codigo}", "/api/pendencias/{tipo}", "/api/feed", "/api/itens/{item_id}",
            "/api/itens/{item_id}/texto", "/api/relevancia/descartados", "/api/itens/{item_id}/reclassificar",
            "/api/itens/{item_id}/confirmar-descarte", "/api/resumo-do-dia",
            # F2
            "/api/revisao", "/api/revisao/{diagnostico_id}", "/api/revisao/{diagnostico_id}/aprovar",
            "/api/revisao/{diagnostico_id}/descartar", "/api/revisao/{diagnostico_id}/ajustar",
            "/api/revisao/{diagnostico_id}/gerar-acoes", "/api/revisao/{diagnostico_id}/acoes",
            "/api/acoes", "/api/acoes/{acao_id}", "/api/acoes/{acao_id}/status", "/api/acoes/{acao_id}/concluir",
            "/api/acoes/{acao_id}/cancelar", "/api/acoes/{acao_id}/evidencias",
            "/api/alertas", "/api/alertas/{alerta_id}", "/api/alertas/{alerta_id}/nao-lido",
            "/api/alertas/marcar-lidos", "/api/chat/perguntas", "/api/chat/historico",
            # 007, lote 2
            "/api/chat/perguntas/fluxo", "/api/chat/perguntas/{pergunta_id}/cancelar",
            "/api/chat/estado", "/api/chat/perguntas/{pergunta_id}",
            # 003, referências
            "/api/referencias", "/api/referencias/cargas", "/api/referencias/cargas/{carga_id}",
            "/api/referencias/cargas/{carga_id}/decisao", "/api/referencias/pendencias",
            "/api/referencias/tabelas/{tabela}",
            # 003, perfil e mapa
            "/api/perfil", "/api/perfil/versoes/{numero}", "/api/perfil/secoes/{secao}",
            "/api/mapa", "/api/mapa/beneficios/{codigo}", "/api/mapa/beneficios/{codigo}/status",
            "/api/mapa/sugestoes/{sugestao_id}/decisao"} == set(c["paths"])  # fmt: skip
    multipart = c["paths"]["/api/acoes/{acao_id}/evidencias"]["post"]["requestBody"]["content"]
    assert set(multipart) == {"multipart/form-data"}
    assert "HTTPValidationError" not in json.dumps(c)
    fluxo = c["paths"]["/api/chat/perguntas/fluxo"]["post"]["responses"]
    assert set(fluxo["200"]["content"]) == {"text/event-stream"} and {"429", "503"} <= set(fluxo)
    for operacoes in c["paths"].values():
        for op in operacoes.values():
            assert op["responses"]["401"]["content"]["application/json"]["schema"]["$ref"].endswith("/Erro")


@pytest.mark.parametrize(
    ("erro", "esperado"),
    [
        ({"type": "missing", "loc": ("body", "numero_base")}, {"numero_base": "Campo obrigatório."}),
        ({"type": "int_parsing", "loc": ("query", "pagina")}, {"pagina": "Informe um número inteiro."}),
        ({"type": "greater_than_equal", "loc": ("query", "pagina"), "ctx": {"ge": 1}},
         {"pagina": "Informe um valor a partir de 1."}),
        ({"type": "literal_error", "loc": ("body", "relevancia"), "ctx": {"expected": "'alta' or 'media'"}},
         {"relevancia": "Valor inválido; use um destes: alta or media."}),
        ({"type": "model_attributes_type", "loc": ("body",)}, {"geral": "O corpo precisa ser um objeto JSON."}),
        ({"type": "algo_novo", "loc": ("body", "x")}, {"x": "Valor inválido."}),
    ],
)  # fmt: skip
def test_mensagens_de_validacao_em_portugues(erro, esperado):
    assert erros_api.campos_da_validacao([erro]) == esperado


def test_codigos_de_erro():
    assert erros_api.http(403, "qualquer").body and b'"perfil"' in erros_api.http(403, "x").body
    from painel.acesso.autorizacao import MENSAGEM_CSRF

    assert b'"csrf"' in erros_api.http(403, MENSAGEM_CSRF).body
    for status, codigo in (
        (404, b"nao_encontrado"),
        (409, b"conflito"),
        (413, b"corpo_grande"),
        (503, b"indisponivel"),
    ):
        r = erros_api.http(status, None)
        assert r.status_code == status and codigo in r.body and r.media_type == "application/json"
    assert erros_api.caminho_eh_api("/api/feed") and erros_api.caminho_eh_api("/api")
    assert not erros_api.caminho_eh_api("/apis") and not erros_api.caminho_eh_api("/app/api")


def test_fixture_do_fluxo_do_chat_valida_evento_a_evento():
    """`chat_fluxo.txt` (`text/event-stream`): `id` sequencial, cada `data` válido contra o campo de mesmo nome de
    `EventosFluxoChat`, `recebida` primeiro e um único terminal no fim."""
    texto = (FIXTURES / "chat_fluxo.txt").read_text(encoding="utf-8")
    assert texto.endswith("\n\n")
    campos_modelo = esquemas.EventosFluxoChat.model_fields
    nomes, ids = [], []
    for bloco in texto.split("\n\n")[:-1]:
        if bloco == ": ping":
            continue
        linhas = dict(linha.split(": ", 1) for linha in bloco.split("\n"))
        assert set(linhas) == {"id", "event", "data"}
        ids.append(int(linhas["id"]))
        nomes.append(linhas["event"])
        modelo = campos_modelo[linhas["event"]].annotation.__args__[0]  # `Evento* | None`
        modelo.model_validate(json.loads(linhas["data"]))
    assert ids == list(range(1, len(ids) + 1))
    assert nomes[0] == "recebida" and nomes[-1] == "fim"
    assert sum(n in ("fim", "cancelada", "erro") for n in nomes) == 1
