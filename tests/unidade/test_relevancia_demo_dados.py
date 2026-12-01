"""Dados da demo 004 conferidos sem banco: a mesma lógica pura (camada 1, validação da camada 2, consolidação e
reavaliação) aplicada aos 15 itens fictícios dá o `esperado` do YAML, no ensaio (01/12) e no dia da demo (02/12)."""

from __future__ import annotations

from datetime import date

import pytest

from painel.coleta import catalogo
from painel.demo import etapa_004
from painel.nucleo import texto as ntexto
from painel.relevancia import avaliacao, camada1, camada2
from painel.relevancia.tipos import MOTIVOS_DE_PRAZO
from tests.unidade.test_relevancia_apoio import RAIZ, cfg, perfil

DADOS = etapa_004.carregar_dados()
FONTES = {f.codigo: f for f in catalogo.carregar(RAIZ / "config" / "fontes.yaml")[0].fontes}


def _simular(it: etapa_004.ItemResolvido, hoje: date) -> dict:
    y, fonte = it.y, FONTES[it.y.fonte]
    e = avaliacao.EntradaItem(
        item_id=it.item_id,
        titulo=y.titulo,
        papel=fonte.papel,
        natureza=y.natureza,
        trilha=fonte.trilha,
        fonte_codigo=y.fonte,
        linha_de_base=False,
        classificacao_id="c",
        tipo_item=y.classificacao.tipo,
        tributos=tuple(y.classificacao.tributos),
        temas=tuple(y.classificacao.temas),
        datas=tuple({"tipo_data": d.tipo, "data": d.data, "trecho": d.trecho, "pagina": 1} for d in it.datas),
        resumo=" ".join(y.resumo.split()),
        paginas=(it.texto,) if fonte.papel == "oficial" and it.texto else (),
    )
    r1 = camada1.avaliar(e.para_camada1(), perfil(), cfg())
    if r1.decidiu:
        assert y.camada2 is None, f"{y.id}: camada 1 decidiu, mas há resposta de camada 2"
        base = avaliacao.base_camada1(e, r1)
    else:
        assert y.camada2 is not None, f"{y.id}: vai à camada 2 sem resposta no YAML"
        enviado = camada2.texto_norma(e.para_camada2(r1.reforcos), cfg())
        r2 = camada2.validar(
            y.camada2,
            enviado["titulo"] + "\n" + enviado["texto"],
            paginas=e.paginas,
            codigos_temas=perfil().codigos_temas,
            leiaute_resolvido=False,
        )
        assert not r2.descartes, f"{y.id}: descartes {r2.descartes}"
        base = avaliacao.base_camada2(e, r2, r1.reforcos, cfg())
    n1, _ = avaliacao.montar(e, base, cfg(), it.avaliar_em, "classificacao", perfil_versao="p")
    final, motivos, reavaliado = n1.relevancia_final, n1.motivos, False
    data = e.data_referencia(hoje)
    if data is not None and 0 <= (data.data - hoje).days <= cfg().limites_dias.vigencia_365:
        n2, c2 = avaliacao.montar(e, base, cfg(), hoje, "reavaliacao_diaria", perfil_versao="p",
                                  relevancia_anterior=final)  # fmt: skip
        if not (n2.relevancia_final == final and not c2.motivos):
            reavaliado = [m.rotulo for m in n2.motivos] != [m.rotulo for m in motivos] or n2.relevancia_final != final
            final, motivos = n2.relevancia_final, n2.motivos
        sinal = n2.sinalizacao
    else:
        sinal = n1.sinalizacao
    marcas = set()
    if any(m.codigo == "trilha_zona_franca" for m in motivos) or fonte.trilha == "zona_franca":
        marcas.add("trilha_zona_franca")
    if fonte.papel == "complementar" and motivos[0].codigo == "trilha_zona_franca":
        marcas.add("sinal_buscar_ato")
    if reavaliado:
        marcas.add("reavaliacao_diaria")
    if data is not None and data.data < hoje and any(m.codigo in MOTIVOS_DE_PRAZO for m in motivos):
        marcas.add("prazo_vencido")
    dias = (data.data - hoje).days if data else None
    return {
        "relevancia": final,
        "motivo": motivos[0].codigo,
        "detalhe": motivos[0].detalhe,
        "tipo_data": data.tipo_data if data else None,
        "sinalizacao": sinal.regra if sinal else None,
        "marcas": marcas,
        "presumidos": list(cfg().presumidos_da_faixa(dias)),
    }


def test_quinze_itens_com_ids_estaveis():
    assert len(DADOS.itens) == 15
    a = etapa_004.resolver(DADOS.itens[0], date(2026, 12, 2))
    assert a.item_id == etapa_004.resolver(DADOS.itens[0], date(2026, 12, 1)).item_id
    assert all(y.fonte in FONTES for y in DADOS.itens)


@pytest.mark.parametrize("hoje", [date(2026, 12, 1), date(2026, 12, 2)], ids=["demo_0112", "dia_seguinte_0212"])
@pytest.mark.parametrize("y", DADOS.itens, ids=[y.id for y in DADOS.itens])
def test_esperado_da_demo(y, hoje):
    it = etapa_004.resolver(y, hoje)
    r = _simular(it, hoje)
    esp = y.esperado
    relevancia, motivo, marcas = esp.relevancia, esp.motivo, esp.marcas
    if esp.antes_de is not None and hoje < esp.antes_de.data:
        relevancia, motivo, marcas = esp.antes_de.relevancia, esp.antes_de.motivo or motivo, esp.antes_de.marcas
    assert (r["relevancia"], r["motivo"]) == (relevancia, motivo)
    if esp.detalhe:
        assert r["detalhe"] == esp.detalhe
    if esp.tipo_data:
        assert r["tipo_data"] == esp.tipo_data
    assert r["sinalizacao"] == esp.sinalizacao
    if marcas is not None:
        assert r["marcas"] == set(marcas)
    if esp.presumidos is not None:
        assert r["presumidos"] == esp.presumidos


@pytest.mark.parametrize("y", [y for y in DADOS.itens if y.sugestao], ids=lambda y: y.id)
def test_trechos_da_sugestao_estao_no_texto_enviado(y):
    it = etapa_004.resolver(y, date(2026, 12, 2))
    prova = y.titulo + "\n" + it.texto[: cfg().camada2_caracteres_texto]
    assert all(ntexto.contem_trecho(prova, t) for t in y.sugestao.trechos)


def test_datas_relativas_e_trecho():
    assert etapa_004.resolver_data("+30d", date(2026, 12, 2)) == date(2027, 1, 1)
    assert etapa_004.resolver_data("-2d", date(2026, 12, 2)) == date(2026, 11, 30)
    with pytest.raises(etapa_004.SementeDemoRecusada):
        etapa_004.resolver_data("amanhã", date(2026, 12, 2))
    nt = etapa_004.resolver(next(y for y in DADOS.itens if y.id.startswith("06")), date(2026, 12, 2))
    assert [d.tipo for d in nt.datas] == ["homologacao", "producao"]
    assert nt.datas[1].trecho == "A obrigatoriedade em produção começa em 15/02/2027."
