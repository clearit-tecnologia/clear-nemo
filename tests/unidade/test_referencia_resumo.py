"""Resumo agregado (003-T08, ADR-29), configuração da porta (003-T07) e isolamento de importação (CA003-14)."""

import json
import subprocess
import sys
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from painel.nucleo.config import ConfiguracaoInvalida
from painel.referencia import fontes, resumo
from painel.referencia.fontes import ClientePublico, Fornecedor
from tests.apoio import gerar_cnpj

C = gerar_cnpj.gerar(12, semente=555)


def clientes():
    esferas = ["UNIAO", "UNIAO", "UNIAO", "ESTADO", "ESTADO", "ESTADO", "MUNICIPIO", "DF", None]
    ufs = ["DF", "AM", "AM", "AM", "RR", "SP", "RR", "DF", "AC"]
    return [
        ClientePublico(c, f"Cliente Fictício {i}", e, uf, f"Vila Fictícia {i}")
        for i, (c, e, uf) in enumerate(zip(C, esferas, ufs, strict=False))
    ]


def fornecedores(com_pct=True):
    regimes = ["SIMPLES", "SIMPLES", "SIMPLES", "MEI"]
    pcts = [Decimal("10.5"), Decimal(20), None, Decimal("1.25")] if com_pct else [None] * 4
    return [
        Fornecedor(c, f"Fornecedor Fictício {i}", r, p)
        for i, (c, r, p) in enumerate(zip([*C[9:], C[0]], regimes, pcts, strict=True))
    ]


def test_contagens_e_supressao():
    r = resumo.resumo_da_diferenca(clientes=clientes(), fornecedores=fornecedores(), k_minimo=3)
    # 9 clientes (3 + 3 exatos, DF, MUNICIPIO e sem esfera com 1): o total vira faixa (6 + 3 a 6 + 3·2)
    assert r.total_clientes == "entre_9_e_12" and r.total_fornecedores == "entre_4_e_5"
    assert r.clientes_por_esfera == {"UNIAO": 3, "ESTADO": 3, "DF": "menos_de_3", "MUNICIPIO": "menos_de_3"}
    assert r.fornecedores_por_regime == {
        "SIMPLES": 3, "SIMPLES_HIBRIDO": 0, "REGULAR": 0, "MEI": "menos_de_3", "DESCONHECIDO": 0,
    }  # fmt: skip
    assert r.esferas_por_uf == {}  # nenhuma UF × esfera com 3 ou mais
    assert r.compras_por_regime_pct == {"SIMPLES": Decimal("30.50")}  # MEI (1 fornecedor) omitido
    assert r.pendencias == {"cliente_sem_esfera": "menos_de_3", "fornecedor_regime_desconhecido": 0}
    r5 = resumo.resumo_da_diferenca(clientes=clientes(), k_minimo=5)
    assert r5.clientes_por_esfera["UNIAO"] == "menos_de_5" and r5.total_clientes == "entre_5_e_20"
    sem_supressao = [_cliente(i, "UNIAO", "AM") for i in range(4)]
    assert resumo.resumo_da_diferenca(clientes=sem_supressao).total_clientes == 4


def test_sem_percentual_usa_so_contagem():
    r = resumo.resumo_da_diferenca(fornecedores=fornecedores(com_pct=False))
    assert r.compras_por_regime_pct is None
    assert "não informada" in r.como_texto()


def test_texto_deterministico_e_versao_pelo_conteudo():
    a = resumo.resumo_da_diferenca(clientes=clientes(), fornecedores=fornecedores(), atualizado_em=date(2026, 11, 26))
    b = resumo.resumo_da_diferenca(
        clientes=list(reversed(clientes())), fornecedores=fornecedores(), atualizado_em=date(2026, 11, 26)
    )
    assert a == b and a.como_texto() == b.como_texto() and a.versao == b.versao
    c = resumo.resumo_da_diferenca(
        clientes=clientes()[:-1], fornecedores=fornecedores(), atualizado_em=date(2026, 11, 26)
    )
    assert c.versao != a.versao
    texto = a.como_texto()
    assert "Atualização: 26/11/2026." in texto
    assert "Distrito Federal: menos de 3" in texto and "Simples Nacional: 30,50%" in texto
    assert "clientes públicos sem esfera: menos de 3" in texto and "Clientes públicos: entre 9 e 12." in texto
    canonico = json.dumps(a.model_dump(mode="json", exclude={"versao"}), sort_keys=True, ensure_ascii=False,
                          separators=(",", ":"))  # fmt: skip
    import hashlib

    assert a.versao == hashlib.sha256(canonico.encode()).hexdigest()


def test_data_em_sao_paulo():
    r = resumo.resumo_da_diferenca(clientes=clientes(), atualizado_em=datetime(2026, 11, 27, 1, 30, tzinfo=UTC))
    assert r.atualizado_em == date(2026, 11, 26)


def test_vazio():
    r = resumo.resumo_da_diferenca()
    assert r.como_texto().endswith("Sem dados de referência carregados.")
    assert r.compras_por_regime_pct is None


def _strings_livres(schema: dict, defs: dict, caminho: str = "") -> list[str]:
    achados = []
    if "$ref" in schema:
        return _strings_livres(defs[schema["$ref"].split("/")[-1]], defs, caminho)
    tipos = [sub.get("type") for sub in schema.get("anyOf", [])]
    if sorted(tipos) == ["number", "string"]:  # Decimal: aceita número ou texto numérico, nunca texto livre
        return []
    if schema.get("type") == "string" and not ({"enum", "const", "pattern", "format"} & schema.keys()):
        achados.append(caminho)
    for chave in ("anyOf", "oneOf", "allOf", "prefixItems"):
        for i, sub in enumerate(schema.get(chave, [])):
            achados += _strings_livres(sub, defs, f"{caminho}/{chave}{i}")
    for nome, sub in schema.get("properties", {}).items():
        achados += _strings_livres(sub, defs, f"{caminho}.{nome}")
    for chave in ("items", "additionalProperties", "propertyNames"):
        if isinstance(schema.get(chave), dict):
            achados += _strings_livres(schema[chave], defs, f"{caminho}/{chave}")
    return achados


def test_modelo_sem_campo_de_texto_livre():
    schema = resumo.ResumoReferencia.model_json_schema()
    assert _strings_livres(schema, schema.get("$defs", {})) == []
    assert schema.get("additionalProperties") is False
    with pytest.raises(ValueError):
        resumo.ResumoReferencia.model_validate(
            resumo.resumo_da_diferenca().model_dump() | {"total_clientes": "Prefeitura Fictícia"}
        )
    with pytest.raises(ValueError):
        resumo.ResumoReferencia.model_validate(resumo.resumo_da_diferenca().model_dump() | {"observacao": "x"})
    with pytest.raises(ValueError):
        resumo.ResumoReferencia.model_validate(
            resumo.resumo_da_diferenca().model_dump() | {"compras_por_regime_pct": {"MEI": "Fornecedor Fictício"}}
        )


def test_k_minimo_configurado(monkeypatch):
    monkeypatch.delenv("PAINEL_REFERENCIA_RESUMO_K_MINIMO", raising=False)
    assert resumo.k_minimo_configurado() == 3
    monkeypatch.setenv("PAINEL_REFERENCIA_RESUMO_K_MINIMO", "5")
    assert resumo.k_minimo_configurado() == 5
    for invalido in ("0", "1", "2", "-3", "tres"):
        monkeypatch.setenv("PAINEL_REFERENCIA_RESUMO_K_MINIMO", invalido)
        with pytest.raises(ConfiguracaoInvalida, match="maior ou igual a 3"):
            resumo.k_minimo_configurado()


def test_criar_fonte_pela_configuracao(monkeypatch):
    monkeypatch.delenv("PAINEL_REFERENCIA_FONTE", raising=False)
    monkeypatch.delenv("PAINEL_REFERENCIA_API_URL", raising=False)
    assert fontes.criar_fonte(ambiente="dev").nome == "tabelas"
    assert isinstance(fontes.criar_fonte(ambiente="producao"), fontes.FonteReferencia)
    monkeypatch.setenv("PAINEL_REFERENCIA_FONTE", "api_ficticia")
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_REFERENCIA_API_URL"):
        fontes.criar_fonte(ambiente="dev")
    monkeypatch.setenv("PAINEL_REFERENCIA_API_URL", "http://127.0.0.1:9")
    assert fontes.criar_fonte(ambiente="dev").nome == "api_ficticia"
    with pytest.raises(ConfiguracaoInvalida, match="só é permitida em dev e homologação"):
        fontes.criar_fonte(ambiente="producao")
    with pytest.raises(ConfiguracaoInvalida, match="inválida"):
        fontes.criar_fonte("erp", ambiente="dev")


def test_criar_fonte_exige_ambiente_valido_e_https_fora_de_dev(monkeypatch):
    import inspect

    parametro = inspect.signature(fontes.criar_fonte).parameters["ambiente"]
    assert parametro.default is inspect.Parameter.empty and parametro.kind is inspect.Parameter.KEYWORD_ONLY
    monkeypatch.setenv("PAINEL_REFERENCIA_FONTE", "api_ficticia")
    monkeypatch.setenv("PAINEL_REFERENCIA_API_URL", "http://127.0.0.1:9")
    with pytest.raises(ConfiguracaoInvalida, match="https://"):
        fontes.criar_fonte(ambiente="homologacao")
    monkeypatch.setenv("PAINEL_REFERENCIA_API_URL", "https://api-ficticia.exemplo.invalid")
    assert fontes.criar_fonte(ambiente="homologacao").nome == "api_ficticia"
    for ambiente in ("", "Producao", "prod", "teste"):
        with pytest.raises(ConfiguracaoInvalida, match="PAINEL_AMBIENTE"):
            fontes.criar_fonte(ambiente=ambiente)
        with pytest.raises(ConfiguracaoInvalida, match="PAINEL_AMBIENTE"):
            fontes.criar_fonte("tabelas", ambiente=ambiente)


def test_ambiente_so_pelo_config_validado(monkeypatch):
    from painel.nucleo import config

    for valor in ("dev", "demo", "homologacao", "producao"):
        monkeypatch.setenv("PAINEL_AMBIENTE", valor)
        assert config.carregar_ambiente() == valor
    for valor in ("", "Producao", "prod"):
        monkeypatch.setenv("PAINEL_AMBIENTE", valor)
        with pytest.raises(ConfiguracaoInvalida, match="PAINEL_AMBIENTE"):
            config.carregar_ambiente()
    monkeypatch.delenv("PAINEL_AMBIENTE")
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_AMBIENTE"):
        config.carregar_ambiente()


def test_resumo_e_pendencias_nao_importam_tabelas_nem_cargas():
    codigo = (
        "import sys\n"
        "import painel.referencia.resumo, painel.referencia.pendencias, painel.referencia.fontes\n"
        "proibidos = ['painel.referencia.fontes.tabelas', 'painel.referencia.cargas', 'painel.referencia.csv_contrato',"
        " 'psycopg']\n"
        "print([m for m in proibidos if m in sys.modules])\n"
    )
    saida = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, check=True)
    assert saida.stdout.strip() == "[]", saida.stdout + saida.stderr


# ---- supressão complementar (auditoria de segurança/LGPD de 26/11/2026) ---------------------------


def _intervalo(valor, k: int) -> tuple[int, int]:
    """O que um atacante sabe de um número publicado: exato, `menos_de_k` ou `entre_a_e_b`."""
    if isinstance(valor, int):
        return valor, valor
    if valor.startswith("menos_de_"):
        return 1, int(valor.removeprefix("menos_de_")) - 1
    a, b = valor.removeprefix("entre_").split("_e_")
    return int(a), int(b)


def _possiveis(variaveis: dict[str, range], restricoes) -> dict[str, set[int]]:
    """Enumera todas as atribuições coerentes com o que foi publicado; devolve os valores possíveis de cada célula."""
    import itertools

    nomes = list(variaveis)
    achados: dict[str, set[int]] = {n: set() for n in nomes}
    for valores in itertools.product(*(variaveis[n] for n in nomes)):
        atrib = dict(zip(nomes, valores, strict=True))
        if all(r(atrib) for r in restricoes):
            for n, v in atrib.items():
                achados[n].add(v)
    return achados


def reconstruir(r: resumo.ResumoReferencia) -> dict[str, set[int]]:
    """Ataque por subtração: usa células, totais, pendências, presença por UF e percentuais publicados.

    Clientes: total = Σ esferas + sem_esfera. Fornecedores: total = Σ regimes + sem_regime (célula oculta) e
    pendência = DESCONHECIDO + sem_regime. Presença de esfera em m UFs implica pelo menos m·k clientes; regime
    com percentual publicado implica pelo menos k fornecedores (e, se omitido, menos de k)."""
    k = r.k_minimo
    clientes: dict[str, range] = {}
    for e in resumo.ESFERAS:
        a, b = _intervalo(r.clientes_por_esfera[e], k)
        clientes[e] = range(a, b + 1)
    a, b = _intervalo(r.pendencias["cliente_sem_esfera"], k)
    clientes["sem_esfera"] = range(a, b + 1)
    tc = _intervalo(r.total_clientes, k)
    presencas = {e: sum(e in esf for esf in r.esferas_por_uf.values()) for e in resumo.ESFERAS}
    rest_c = [
        lambda x: tc[0] <= sum(x.values()) <= tc[1],
        *[(lambda x, e=e: x[e] >= presencas[e] * k) for e in resumo.ESFERAS],
    ]
    saida = {f"cliente:{n}": v for n, v in _possiveis(clientes, rest_c).items()}

    forn: dict[str, range] = {}
    for reg in resumo.REGIMES:
        a, b = _intervalo(r.fornecedores_por_regime[reg], k)
        forn[reg] = range(a, b + 1)
    tf = _intervalo(r.total_fornecedores, k)
    forn["sem_regime"] = range(0, tf[1] + 1)
    pf = _intervalo(r.pendencias["fornecedor_regime_desconhecido"], k)
    rest_f = [
        lambda x: tf[0] <= sum(x.values()) <= tf[1],
        lambda x: pf[0] <= x["DESCONHECIDO"] + x["sem_regime"] <= pf[1],
    ]
    if r.compras_por_regime_pct is not None:
        for reg in resumo.REGIMES:
            if reg in r.compras_por_regime_pct:
                rest_f.append(lambda x, reg=reg: x[reg] >= k)
            else:
                rest_f.append(lambda x, reg=reg: x[reg] < k)
    saida |= {f"fornecedor:{n}": v for n, v in _possiveis(forn, rest_f).items()}
    return saida


def _verdade(clientes_, fornecedores_) -> dict[str, int]:
    from collections import Counter

    ce = Counter(c.esfera for c in clientes_)
    fr = Counter(f.regime for f in fornecedores_)
    v = {f"cliente:{e}": ce.get(e, 0) for e in resumo.ESFERAS} | {"cliente:sem_esfera": ce.get(None, 0)}
    v |= {f"fornecedor:{reg}": fr.get(reg, 0) for reg in resumo.REGIMES} | {"fornecedor:sem_regime": fr.get(None, 0)}
    return v


def _celulas_reconstruidas(clientes_, fornecedores_, k: int) -> list[str]:
    """Células com 1 ≤ n < k cujo valor o atacante consegue fixar ou estreitar (deveria ser qualquer um de 1..k−1)."""
    r = resumo.resumo_da_diferenca(clientes=clientes_, fornecedores=fornecedores_, k_minimo=k)
    possiveis = reconstruir(r)
    verdade = _verdade(clientes_, fornecedores_)
    for nome, valor in verdade.items():
        assert valor in possiveis[nome], f"o ataque descartou o valor verdadeiro de {nome} (ataque incoerente)"
    return [n for n, v in verdade.items() if 0 < v < k and not set(range(1, k)) <= possiveis[n]]


def _cliente(i: int, esfera, uf: str) -> ClientePublico:
    return ClientePublico(gerar_cnpj.gerar(1, semente=10_000 + i)[0], f"Cliente Fictício {i}", esfera, uf, "Vila")


def _fornecedor(i: int, regime, pct=None) -> Fornecedor:
    return Fornecedor(gerar_cnpj.gerar(1, semente=20_000 + i)[0], f"Fornecedor Fictício {i}", regime, pct)


def test_supressao_complementar_nao_deixa_reconstruir_por_subtracao():
    # o caso da auditoria: MEI = total − SIMPLES; DF e MUNICIPIO = total − UNIAO − ESTADO − sem esfera
    assert _celulas_reconstruidas(clientes(), fornecedores(), 3) == []
    # com zeros publicados: o resto (2) dividido entre duas células suprimidas daria 1 e 1
    zeros = [_cliente(i, e, "AM") for i, e in enumerate(["UNIAO"] * 5 + ["DF", "MUNICIPIO"])]
    assert _celulas_reconstruidas(zeros, [], 3) == []
    # fornecedor sem regime (célula oculta) sairia de pendência − DESCONHECIDO
    ocultos = [_fornecedor(i, r) for i, r in enumerate(["DESCONHECIDO"] * 4 + [None] + ["REGULAR"] * 3)]
    assert _celulas_reconstruidas([], ocultos, 3) == []


def test_supressao_complementar_em_dados_aleatorios():
    import random

    ufs = ["AM", "AC", "RR", "SP"]
    for semente in range(150):
        rnd = random.Random(semente)  # noqa: S311 (dados de teste, não criptografia)
        k = rnd.choice([3, 4])
        clientes_ = [
            _cliente(i, rnd.choice([*resumo.ESFERAS, "UNIAO", "ESTADO", None]), rnd.choice(ufs))
            for i in range(rnd.randint(0, 14))
        ]
        forn = [
            _fornecedor(i, rnd.choice([*resumo.REGIMES, "SIMPLES", "REGULAR", None]),
                        rnd.choice([None, Decimal(1), Decimal("2.5")]))
            for i in range(rnd.randint(0, 14))
        ]  # fmt: skip
        assert _celulas_reconstruidas(clientes_, forn, k) == [], f"semente {semente}"


def test_presenca_por_uf_so_com_pelo_menos_k():
    c = [_cliente(i, "UNIAO", "AM") for i in range(3)] + [_cliente(10 + i, "ESTADO", "AM") for i in range(2)]
    c += [_cliente(20, "UNIAO", "RR")]
    r = resumo.resumo_da_diferenca(clientes=c, k_minimo=3)
    assert r.esferas_por_uf == {"AM": ("UNIAO",)}
    assert "RR" not in r.como_texto().split("Esferas com clientes por UF:")[1].split("\n")[0]


def test_percentual_omitido_para_regime_com_menos_de_k():
    f = [_fornecedor(i, "SIMPLES", Decimal(10)) for i in range(3)] + [_fornecedor(9, "MEI", Decimal("7.5"))]
    r = resumo.resumo_da_diferenca(fornecedores=f, k_minimo=3)
    assert r.compras_por_regime_pct == {"SIMPLES": Decimal("30.00")}
    assert "MEI: 7,50%" not in r.como_texto() and "Simples Nacional: 30,00%" in r.como_texto()


def test_pendencias_com_a_mesma_supressao():
    c = [_cliente(i, "UNIAO", "AM") for i in range(3)] + [_cliente(9, None, "AM")]
    f = [_fornecedor(i, "REGULAR") for i in range(3)] + [_fornecedor(9, "DESCONHECIDO")]
    r = resumo.resumo_da_diferenca(clientes=c, fornecedores=f, k_minimo=3)
    assert r.pendencias == {"cliente_sem_esfera": "menos_de_3", "fornecedor_regime_desconhecido": "menos_de_3"}
    assert "clientes públicos sem esfera: menos de 3" in r.como_texto()


def test_k_menor_que_3_recusado_no_resumo():
    with pytest.raises(ValueError, match="k_minimo"):
        resumo.resumo_da_diferenca(clientes=clientes(), k_minimo=2)
