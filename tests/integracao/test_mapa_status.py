"""Mudança de status do Mapa de Benefícios (CA003-06, CA003-17, D003-06, D003-11)."""

from __future__ import annotations

import pytest

from painel.nucleo.arquivos import Armazenamento
from painel.referencia import mapa
from painel.referencia.acesso import AcessoNegado
from tests.integracao.perfil_aux import ADMS, conectar, consulta, criar_item, semear

IPI = "zfm_compra_revenda_ao_ipi"
PIS = "zfm_compra_revenda_ao_pis"
TRECHO = "Fica extinto o benefício de IPI na compra de equipamentos para revenda na Amazônia Ocidental"


@pytest.fixture
def amb(banco, tmp_path):
    semear(banco)
    arm = Armazenamento(tmp_path / "arquivos")
    with conectar(banco) as con:
        itens = {
            "oficial": criar_item(con, arm),
            "complementar": criar_item(con, arm, papel="complementar", texto=None),
            "sem_extracao": criar_item(con, arm, texto=None),
            "extracao_falhou": criar_item(con, arm, extracao_falhou=True),
        }
    return arm, itens


def _mudar(banco, arm, **kw):
    kw.setdefault("ator", "bianca")
    kw.setdefault("justificativa", "Conforme ato oficial")
    with conectar(banco) as con:
        return mapa.mudar_status(con, arm, administradoras=ADMS, **kw)


def _vigente(banco, codigo):
    return consulta(banco, "SELECT * FROM referencia.beneficio_vigente WHERE codigo = %s", codigo)[0]


def _revisao(banco):
    return consulta(banco, "SELECT revisao FROM referencia.mapa_revisao")[0]["revisao"]


def test_sem_evidencia_e_recusado(banco, amb):  # CA003-06
    arm, _ = amb
    with pytest.raises(mapa.EvidenciaInvalida, match="exige evidência de fonte oficial"):
        _mudar(banco, arm, codigo=IPI, status="alterado")
    assert _vigente(banco, IPI)["status"] == "em_duvida" and _revisao(banco) == 4


def test_item_complementar_e_recusado(banco, amb):  # CA003-06, Princípio 1
    arm, itens = amb
    with pytest.raises(mapa.EvidenciaInvalida, match="fonte complementar"):
        _mudar(
            banco, arm, codigo=IPI, status="alterado", evidencia_item_id=itens["complementar"], evidencia_trecho=TRECHO
        )
    assert _revisao(banco) == 4


def test_trecho_literal_e_aceito_auditado_e_publicado(banco, amb):  # CA003-06
    arm, itens = amb
    trecho = "fica EXTINTO o benefício de IPI na compra de equipamentos\n para revenda"  # forma diferente, mesmo texto
    revisao = _mudar(
        banco, arm, codigo=IPI, status="extinto", evidencia_item_id=itens["oficial"], evidencia_trecho=trecho
    )
    assert revisao == 5
    v = _vigente(banco, IPI)
    assert (v["numero"], v["status"], v["evidencia_verificada"], v["origem"], v["autor"]) == (
        2,
        "extinto",
        "sim",
        "humano",
        "bianca",
    )
    assert v["evidencia_item_id"] == itens["oficial"]
    aud = consulta(
        banco,
        "SELECT antes, depois, justificativa FROM nucleo.auditoria WHERE entidade = 'referencia.beneficio' "
        "AND operacao = 'mudar_status'",
    )
    assert len(aud) == 1
    assert (aud[0]["antes"]["status"], aud[0]["depois"]["status"]) == ("em_duvida", "extinto")
    assert aud[0]["justificativa"] == "Conforme ato oficial"
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'mapa.status_alterado' ORDER BY id")[-1]
    assert ev["payload"] == {
        "beneficio_codigo": IPI,
        "status_anterior": "em_duvida",
        "status_novo": "extinto",
        "substituido_por_codigo": None,
        "revisao": 5,
        "sugestao_id": None,
    }


def test_trecho_ausente_do_texto_e_recusado(banco, amb):  # D003-11
    arm, itens = amb
    with pytest.raises(mapa.EvidenciaInvalida, match="não foi encontrado no texto extraído"):
        _mudar(
            banco,
            arm,
            codigo=IPI,
            status="extinto",
            evidencia_item_id=itens["oficial"],
            evidencia_trecho="Fica mantido o benefício de IPI para sempre",
        )
    with pytest.raises(mapa.EvidenciaInvalida, match="curto demais"):
        _mudar(banco, arm, codigo=IPI, status="extinto", evidencia_item_id=itens["oficial"], evidencia_trecho="IPI")
    assert _revisao(banco) == 4


@pytest.mark.parametrize("item", ["sem_extracao", "extracao_falhou"])
def test_item_sem_extracao_e_aceito_com_marca(banco, amb, item):  # D003-11
    arm, itens = amb
    _mudar(banco, arm, codigo=IPI, status="alterado", evidencia_item_id=itens[item], evidencia_trecho=TRECHO)
    assert _vigente(banco, IPI)["evidencia_verificada"] == "sem_extracao"


def test_evidencia_incompleta_e_recusada(banco, amb):
    arm, itens = amb
    with pytest.raises(mapa.EvidenciaInvalida, match="os dois"):
        _mudar(banco, arm, codigo=IPI, status="alterado", evidencia_item_id=itens["oficial"])


def test_voltar_a_em_duvida_so_com_justificativa(banco, amb):  # CA003-06
    arm, itens = amb
    _mudar(banco, arm, codigo=IPI, status="extinto", evidencia_item_id=itens["oficial"], evidencia_trecho=TRECHO)
    with pytest.raises(mapa.MapaInvalido, match="justificativa"):
        _mudar(banco, arm, codigo=IPI, status="em_duvida", justificativa="  ")
    assert _mudar(banco, arm, codigo=IPI, status="em_duvida", justificativa="Ato suspenso; reavaliar") == 6
    v = _vigente(banco, IPI)
    assert (v["numero"], v["status"], v["evidencia_item_id"], v["evidencia_verificada"]) == (3, "em_duvida", None, None)


def test_so_base_legal_mantem_a_evidencia(banco, amb):
    arm, itens = amb
    _mudar(banco, arm, codigo=IPI, status="mantido", evidencia_item_id=itens["oficial"], evidencia_trecho=TRECHO)
    _mudar(banco, arm, codigo=IPI, status="mantido", base_legal="LC 214/2025, art. 444")
    v = _vigente(banco, IPI)
    assert (v["base_legal"], v["status"], v["evidencia_item_id"]) == (
        "LC 214/2025, art. 444",
        "mantido",
        itens["oficial"],
    )
    with pytest.raises(mapa.MapaInvalido, match="Nada a alterar"):
        _mudar(banco, arm, codigo=IPI, status="mantido")


def test_ator_fora_da_lista_e_recusado(banco, amb):  # CA003-02 no serviço
    arm, itens = amb
    with pytest.raises(AcessoNegado):
        _mudar(
            banco,
            arm,
            codigo=IPI,
            status="extinto",
            evidencia_item_id=itens["oficial"],
            evidencia_trecho=TRECHO,
            ator="visitante",
        )
    assert _revisao(banco) == 4
    assert consulta(banco, "SELECT count(*) AS n FROM nucleo.auditoria WHERE operacao = 'acesso_negado'")[0]["n"] == 1


def test_beneficio_e_status_desconhecidos(banco, amb):
    arm, _ = amb
    with pytest.raises(mapa.BeneficioInexistente):
        _mudar(banco, arm, codigo="nao_existe", status="em_duvida")
    with pytest.raises(mapa.MapaInvalido, match="Status desconhecido"):
        _mudar(banco, arm, codigo=IPI, status="revogado")


# ---- substituído (CA003-17) --------------------------------------------------------------------


def _substituir(banco, arm, itens, codigo=PIS, **kw):
    return _mudar(
        banco,
        arm,
        codigo=codigo,
        status="substituido",
        evidencia_item_id=itens["oficial"],
        evidencia_trecho=TRECHO,
        **kw,
    )


NOVO = {
    "codigo": "zfm_credito_presumido_cbs",
    "nome": "CBS — crédito presumido na Zona Franca",
    "tributo": "CBS",
    "operacao": "Compra de equipamentos para revenda",
    "regiao": ["AM", "AC", "RO", "RR"],
    "base_legal": "LC 214/2025, arts. 444 a 450",
}


def test_substituido_sem_substituto_e_recusado(banco, amb):  # CA003-17
    arm, itens = amb
    with pytest.raises(mapa.MapaInvalido, match="indique o benefício substituto"):
        _substituir(banco, arm, itens)
    assert _vigente(banco, PIS)["status"] == "em_duvida"


def test_substituido_com_substituto_novo_cria_beneficio_e_vinculo(banco, amb):  # CA003-17
    arm, itens = amb
    revisao = _substituir(banco, arm, itens, substituto_novo=NOVO)
    assert revisao == 6  # versão 1 do substituto + versão 2 do PIS
    pis = _vigente(banco, PIS)
    novo = _vigente(banco, NOVO["codigo"])
    assert (pis["status"], pis["substituido_por_codigo"], pis["substituido_por_id"]) == (
        "substituido",
        NOVO["codigo"],
        novo["beneficio_id"],
    )
    assert (novo["status"], novo["base_legal"], novo["origem_beneficio"]) == (
        "em_duvida",
        NOVO["base_legal"],
        "substituto",
    )
    aud = consulta(
        banco,
        "SELECT entidade_id, operacao FROM nucleo.auditoria WHERE entidade = 'referencia.beneficio' "
        "AND tipo_ator = 'pessoa' ORDER BY id",
    )
    assert aud == [
        {"entidade_id": NOVO["codigo"], "operacao": "criar_substituto"},
        {"entidade_id": PIS, "operacao": "mudar_status"},
    ]
    with conectar(banco) as con:
        m = mapa.mapa_vigente(con)
    assert {b.codigo: b.substituido_por for b in m.beneficios}[PIS] == NOVO["codigo"]
    assert m.revisao == 6 and len(m.beneficios) == 5


def test_substituto_novo_invalido_nao_grava_nada(banco, amb):
    arm, itens = amb
    with pytest.raises(mapa.MapaInvalido, match=r"substituto_novo\.regiao"):
        _substituir(banco, arm, itens, substituto_novo=NOVO | {"regiao": []})
    with pytest.raises(mapa.MapaInvalido, match="Já existe"):
        _substituir(banco, arm, itens, substituto_novo=NOVO | {"codigo": IPI})
    assert _revisao(banco) == 4


def test_substituido_por_existente_e_aceito(banco, amb):  # CA003-17
    arm, itens = amb
    _substituir(banco, arm, itens, substituido_por="zfm_compra_revenda_ao_cofins")
    assert _vigente(banco, PIS)["substituido_por_codigo"] == "zfm_compra_revenda_ao_cofins"


def test_autossubstituicao_e_ciclo_sao_recusados(banco, amb):  # CA003-17
    arm, itens = amb
    with pytest.raises(mapa.MapaInvalido, match="a si mesmo"):
        _substituir(banco, arm, itens, substituido_por=PIS)
    with pytest.raises(mapa.MapaInvalido, match="a si mesmo"):
        _substituir(banco, arm, itens, substituto_novo=NOVO | {"codigo": PIS})
    _substituir(banco, arm, itens, substituido_por="zfm_compra_revenda_ao_cofins")  # PIS -> Cofins
    _substituir(banco, arm, itens, codigo="zfm_compra_revenda_ao_cofins", substituido_por=IPI)  # Cofins -> IPI
    with pytest.raises(mapa.MapaInvalido, match="ciclo"):
        _substituir(banco, arm, itens, codigo=IPI, substituido_por=PIS)  # IPI -> PIS fecharia o ciclo
    assert _vigente(banco, IPI)["status"] == "em_duvida"


def test_substituto_so_com_status_substituido(banco, amb):
    arm, itens = amb
    with pytest.raises(mapa.MapaInvalido, match="só se indica"):
        _mudar(
            banco,
            arm,
            codigo=PIS,
            status="alterado",
            evidencia_item_id=itens["oficial"],
            evidencia_trecho=TRECHO,
            substituido_por=IPI,
        )


# ---- cadastro (D003-06) ------------------------------------------------------------------------


def test_cadastro_de_beneficio_por_administradora(banco, amb):
    with conectar(banco) as con:
        bid = mapa.cadastrar_beneficio(
            con,
            codigo="sefaz_am_credito_presumido_servicos",
            nome="Crédito presumido de ICMS — Sefaz-AM",
            tributo="ICMS",
            operacao="Serviços de TI",
            regiao=["AM"],
            ator="katiane",
            justificativa="Incentivo estadual informado pelo fiscal (D003-06)",
            administradoras=ADMS,
        )
    v = _vigente(banco, "sefaz_am_credito_presumido_servicos")
    assert v["beneficio_id"] == bid
    assert (v["origem_beneficio"], v["status"], v["base_legal"], v["autor"]) == (
        "cadastro",
        "em_duvida",
        "a preencher pelo fiscal",
        "katiane",
    )
    assert _revisao(banco) == 5
    aud = consulta(banco, "SELECT operacao, justificativa FROM nucleo.auditoria WHERE operacao = 'criar_cadastro'")
    assert aud == [
        {"operacao": "criar_cadastro", "justificativa": "Incentivo estadual informado pelo fiscal (D003-06)"}
    ]


def test_cadastro_recusa_ator_fora_da_lista_sem_justificativa_e_dados_invalidos(banco, amb):
    base = {
        "codigo": "novo_beneficio",
        "nome": "Novo",
        "tributo": "ICMS",
        "operacao": "Compra",
        "regiao": ["AM"],
        "ator": "katiane",
        "justificativa": "teste",
        "administradoras": ADMS,
    }
    with conectar(banco) as con:
        with pytest.raises(AcessoNegado):
            mapa.cadastrar_beneficio(con, **base | {"ator": "visitante"})
        with pytest.raises(mapa.MapaInvalido, match="justificativa"):
            mapa.cadastrar_beneficio(con, **base | {"justificativa": ""})
        with pytest.raises(mapa.MapaInvalido, match="codigo"):
            mapa.cadastrar_beneficio(con, **base | {"codigo": "Novo Benefício"})
        with pytest.raises(mapa.MapaInvalido, match="regiao"):
            mapa.cadastrar_beneficio(con, **base | {"regiao": ["XX"]})
        with pytest.raises(mapa.MapaInvalido, match="Já existe"):
            mapa.cadastrar_beneficio(con, **base | {"codigo": IPI})
    assert _revisao(banco) == 4


CPF_FICTICIO = "529.982.247-25"  # CPF de exemplo com dígitos válidos (não é de ninguém conhecido)


@pytest.mark.parametrize(
    ("campo", "valor"),
    [("justificativa", f"Pedido do servidor {CPF_FICTICIO}"), ("ator", f"bianca {CPF_FICTICIO}"),
     ("justificativa", "x" * 1001)],
)  # fmt: skip
def test_mudar_status_e_cadastro_recusam_documento_e_justificativa_longa(banco, amb, campo, valor):
    from painel.referencia.acesso import TextoLivreRecusado

    arm, _ = amb
    revisao = _revisao(banco)
    with pytest.raises(TextoLivreRecusado) as erro:
        _mudar(banco, arm, codigo=IPI, status="em_duvida", **{campo: valor})
    assert CPF_FICTICIO not in str(erro.value) and "52998224725" not in str(erro.value)
    with conectar(banco) as con, pytest.raises(TextoLivreRecusado):
        mapa.cadastrar_beneficio(con, codigo="novo_beneficio", nome="Novo", tributo="ICMS", operacao="Compra",
                                 regiao=["AM"], administradoras=ADMS,
                                 **({"ator": "katiane", "justificativa": "teste"} | {campo: valor}))  # fmt: skip
    assert _revisao(banco) == revisao
    assert consulta(banco, "SELECT * FROM nucleo.auditoria WHERE operacao = 'acesso_negado'") == []
