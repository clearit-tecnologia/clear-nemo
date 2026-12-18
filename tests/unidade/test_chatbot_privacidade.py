"""Máscara da pergunta do chatbot (D007-08, D007-18, D007-26; CA007-14, CA007-15). Sem banco: catálogo montado na mão
e porta `FonteReferencia` falsa."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import ClassVar

import pytest

from painel import chatbot
from painel.chatbot import privacidade as pv
from painel.referencia.fontes import ClientePublico, FonteIndisponivel, Fornecedor, SituacaoFonte

CFG = chatbot.carregar().privacidade
ORGAO = "Órgão Federal Fictício de Teste 01"  # demo/dados/003_clientes_publicos.csv


def _catalogo() -> pv.Catalogo:
    return pv.Catalogo.montar(
        [
            (ORGAO, pv.CLIENTE_PUBLICO),
            ("Estado do Amazonas", pv.CLIENTE_PUBLICO),
            ("Município de Manaus", pv.CLIENTE_PUBLICO),
            ("Prefeitura Fictícia de Teste 03", pv.CLIENTE_PUBLICO),
            ("Distribuidora Fictícia Norte LTDA", pv.FORNECEDOR),
            ("Distribuidora Fictícia Norte", pv.CLIENTE_PUBLICO),  # empate: cliente público prevalece
            ("12345678 Joana Fictícia Serviços", pv.FORNECEDOR),  # MEI: base do CNPJ na frente sai
            ("Sesi", pv.FORNECEDOR),  # curto demais (PRESUMIDO fis-d007-18-nomes)
            ("Manaus S.A.", pv.FORNECEDOR),  # variante sem sufixo ("manaus") tem 1 palavra: não entra
            ("Brasil Ltda", pv.FORNECEDOR),
            ("Zona Franca", pv.FORNECEDOR),  # nunca mascarar
        ],
        CFG,
    )


def test_ca15_nome_de_cliente_publico_vira_setor_sem_acento_e_sem_caixa():
    for pergunta in (f"O {ORGAO} entra no split payment?", "O orgao federal ficticio  de teste 01 entra no split?"):
        r = pv.mascarar_pergunta(pergunta, _catalogo(), CFG)
        assert "[cliente do setor público]" in r.texto and "Fictício" not in r.texto and "ficticio" not in r.texto
        assert r.mascaras == {"cnpj": 0, "cpf": 0, "cliente_publico": 1, "cliente_privado": 0, "fornecedor": 0}
        assert r.mascarada


def test_fornecedor_sufixo_societario_empate_e_mei():
    cat = _catalogo()
    r = pv.mascarar_pergunta("A Distribuidora Fictícia Norte Ltda. e a Joana Fictícia Serviços pagam IBS?", cat, CFG)
    assert r.texto == "A [fornecedor]. e a [fornecedor] pagam IBS?"
    r = pv.mascarar_pergunta("E a Distribuidora Ficticia Norte?", cat, CFG)
    assert r.texto == "E a [cliente do setor público]?" and r.mascaras["cliente_publico"] == 1


def test_nome_nao_reconhecido_curto_e_jurisdicao_ficam():
    cat = _catalogo()
    texto = "No Estado do Amazonas e no Município de Manaus, o Sesi e a Empresa Desconhecida pagam CBS?"
    r = pv.mascarar_pergunta(texto, cat, CFG)
    assert r.texto == texto and not r.mascarada
    assert pv.so_jurisdicao("estado do amazonas") and pv.so_jurisdicao("uniao")
    assert not pv.so_jurisdicao("prefeitura ficticia de teste 03")


def test_jurisdicao_sempre_mesmo_sem_municipio():
    """Município de <nome>, Estado do/da <nome>, União: jurisdição, mesmo com o município do cliente nulo."""
    cat = pv.Catalogo.montar(
        [("Município de Vila Fictícia Alfa", pv.CLIENTE_PUBLICO), ("Estado da Terra Fictícia", pv.CLIENTE_PUBLICO),
         ("Governo do Estado do Amazonas", pv.CLIENTE_PUBLICO), ("União", pv.CLIENTE_PUBLICO)],
        CFG,
    )  # fmt: skip
    assert cat.nomes == {}
    texto = "O Município de Vila Fictícia Alfa e o Estado da Terra Fictícia recolhem IBS?"
    assert pv.mascarar_pergunta(texto, cat, CFG).texto == texto


def test_temas_e_lugares_da_zfm_nunca_mascarados():
    cat = _catalogo()
    for texto in ("Benefícios da ZFM em Manaus", "Quais regras valem no Brasil?", "A Zona Franca continua?"):
        r = pv.mascarar_pergunta(texto, cat, CFG)
        assert r.texto == texto and not r.mascarada, texto
    # o nome completo, com o sufixo, continua mascarado
    assert pv.mascarar_pergunta("A Manaus S.A. paga IBS?", cat, CFG).texto == "A [fornecedor] paga IBS?"
    assert "zona franca" not in cat.nomes and "manaus" not in cat.nomes and "brasil" not in cat.nomes


def test_limite_de_palavra_e_nome_mais_longo_primeiro():
    cat = pv.Catalogo.montar([("Alfa Beta", pv.FORNECEDOR), ("Alfa Beta Gama", pv.CLIENTE_PUBLICO)], CFG)
    assert pv.mascarar_pergunta("Alfa Beta Gama e Alfa Betania", cat, CFG).texto == (
        "[cliente do setor público] e Alfa Betania"
    )


def test_cliente_privado_configurado_mas_nao_produzido():
    # PRESUMIDO(fis-d007-18-cliente-privado)
    assert CFG.rotulos.cliente_privado == "[cliente do setor privado]"
    r = pv.mascarar_pergunta(f"O {ORGAO} e a Distribuidora Fictícia Norte LTDA", _catalogo(), CFG)
    assert r.mascaras["cliente_privado"] == 0


def test_ca14_cpf_cnpj_e_alfanumerico_e_dv_invalido():
    texto = (
        "CPF 52998224725, CNPJ 11.222.333/0001-81, alfanumérico 12ABC34501DE35, errado 12345678900 e "
        "11222333000100; protocolo ABCDEFGHIJKL12 e telefone 92 3333-4444"
    )
    r = pv.mascarar_pergunta(texto, pv.VAZIO, CFG)
    for valor in ("52998224725", "11.222.333/0001-81", "12ABC34501DE35", "12345678900", "11222333000100"):
        assert valor not in r.texto
    assert "ABCDEFGHIJKL12" in r.texto and "3333-4444" in r.texto
    assert (r.mascaras["cpf"], r.mascaras["cnpj"]) == (2, 3)
    # sem a opção (PRESUMIDO fis-d007-26-dv desligado), o número com dígito errado fica
    sem = CFG.model_copy(update={"mascarar_dv_invalido": False})
    assert "12345678900" in pv.mascarar_pergunta(texto, pv.VAZIO, sem).texto


class _FonteFalsa:
    nome: ClassVar[str] = "falsa"

    def __init__(self, versao: str | None = "1", falhar: bool = False, vazia: bool = False) -> None:
        self.versao, self.falhar, self.vazia, self.leituras = versao, falhar, vazia, 0

    def clientes_publicos(self, con) -> Iterator[ClientePublico]:
        self.leituras += 1
        if not self.vazia:
            yield ClientePublico("00000000000191", ORGAO, "UNIAO", "DF", None)

    def fornecedores(self, con) -> Iterator[Fornecedor]:
        if not self.vazia:
            yield Fornecedor("00000000000272", "Fornecedor Fictício de Teste 09", None, None)

    def situacao(self, con) -> SituacaoFonte:
        if self.falhar:
            raise FonteIndisponivel("fora do ar")
        return SituacaoFonte(self.nome, datetime(2026, 12, 18, tzinfo=UTC), self.versao)


def test_catalogo_em_cache_por_situacao_e_falha_alta():
    fonte = _FonteFalsa("cache-1")
    a = pv.catalogo(None, fonte, CFG, ambiente="demo")
    assert pv.catalogo(None, fonte, CFG, ambiente="demo") is a and fonte.leituras == 1
    fonte.versao = "cache-2"
    assert pv.catalogo(None, fonte, CFG, ambiente="demo") is not a and fonte.leituras == 2
    assert pv.mascarar_pergunta("O Fornecedor Fictício de Teste 09?", a, CFG).texto == "O [fornecedor]?"
    with pytest.raises(FonteIndisponivel):
        pv.catalogo(None, _FonteFalsa(falhar=True), CFG, ambiente="demo")


@pytest.mark.parametrize("versao", [None, "referencia:1"], ids=["sem_versao", "versao_sem_linhas"])
def test_sem_carga_aprovada_indisponivel_em_producao_e_aviso_nos_demais(versao, caplog):
    with pytest.raises(FonteIndisponivel, match="sem carga aprovada"):
        pv.catalogo(None, _FonteFalsa(versao and f"{versao}-prod", vazia=True), CFG, ambiente="producao")
    for ambiente in ("dev", "demo", "homologacao"):
        cat = pv.catalogo(None, _FonteFalsa(versao and f"{versao}-{ambiente}", vazia=True), CFG, ambiente=ambiente)
        assert cat.nomes == {}
    assert "sem carga aprovada" in caplog.text


def test_catalogo_grande_montado_uma_vez_mesmo_em_paralelo():
    import threading
    import time

    class Grande(_FonteFalsa):
        def clientes_publicos(self, con):
            self.leituras += 1
            for n in range(20_000):
                yield ClientePublico(f"{n:014d}", f"Órgão Fictício Número {n} de Teste", None, "AM", None)

    fonte = Grande("grande-1")
    t0 = time.monotonic()
    threads = [threading.Thread(target=pv.catalogo, args=(None, fonte, CFG), kwargs={"ambiente": "demo"})
               for _ in range(4)]  # fmt: skip
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert fonte.leituras == 1  # montagens concorrentes esperam a primeira
    cat = pv.catalogo(None, fonte, CFG, ambiente="demo")
    r = pv.mascarar_pergunta("O Órgão Fictício Número 19999 de Teste e o órgão fictício número 7 de teste", cat, CFG)
    assert r.mascaras["cliente_publico"] == 2 and "Número" not in r.texto
    assert time.monotonic() - t0 < 5


def test_dobrar_preserva_indices():
    texto = "Órgão ÇÃO ﬁm ß"
    assert len(pv.dobrar(texto)) == len(texto) and pv.dobrar("Órgão") == "orgao"
