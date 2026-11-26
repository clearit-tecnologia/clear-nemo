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
    assert r.total_clientes == 9 and r.total_fornecedores == 4
    assert r.clientes_por_esfera == {"UNIAO": 3, "ESTADO": 3, "DF": "menos_de_3", "MUNICIPIO": "menos_de_3"}
    assert r.fornecedores_por_regime == {
        "SIMPLES": 3, "SIMPLES_HIBRIDO": 0, "REGULAR": 0, "MEI": "menos_de_3", "DESCONHECIDO": 0,
    }  # fmt: skip
    assert r.esferas_por_uf == {"AM": ("UNIAO", "ESTADO"), "DF": ("UNIAO", "DF"), "RR": ("ESTADO", "MUNICIPIO"),
                                "SP": ("ESTADO",)}  # fmt: skip
    assert r.compras_por_regime_pct["SIMPLES"] == Decimal("30.50") and r.compras_por_regime_pct["MEI"] == Decimal(
        "1.25"
    )
    assert r.pendencias == {"cliente_sem_esfera": 1, "fornecedor_regime_desconhecido": 0}
    r5 = resumo.resumo_da_diferenca(clientes=clientes(), k_minimo=5)
    assert r5.clientes_por_esfera["UNIAO"] == "menos_de_5" and r5.total_clientes == 9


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
    assert "clientes públicos sem esfera: 1" in texto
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
    monkeypatch.setenv("PAINEL_REFERENCIA_RESUMO_K_MINIMO", "0")
    with pytest.raises(ConfiguracaoInvalida):
        resumo.k_minimo_configurado()


def test_criar_fonte_pela_configuracao(monkeypatch):
    monkeypatch.delenv("PAINEL_REFERENCIA_FONTE", raising=False)
    monkeypatch.delenv("PAINEL_REFERENCIA_API_URL", raising=False)
    assert fontes.criar_fonte().nome == "tabelas"
    assert isinstance(fontes.criar_fonte(), fontes.FonteReferencia)
    monkeypatch.setenv("PAINEL_REFERENCIA_FONTE", "api_ficticia")
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_REFERENCIA_API_URL"):
        fontes.criar_fonte()
    monkeypatch.setenv("PAINEL_REFERENCIA_API_URL", "http://127.0.0.1:9")
    assert fontes.criar_fonte(ambiente="homologacao").nome == "api_ficticia"
    with pytest.raises(ConfiguracaoInvalida, match="não é permitida em produção"):
        fontes.criar_fonte(ambiente="producao")
    with pytest.raises(ConfiguracaoInvalida, match="inválida"):
        fontes.criar_fonte("erp")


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
