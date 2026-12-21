import { CabecalhoPagina } from "../componentes/CabecalhoPagina";
import { NOMES_TELA, ROTULOS_AUDITORIA, rotuloEtapa } from "../util/rotulos";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/api";
import type { ItemDescartado, ResultadoDecisao } from "../api/modelos";
import { Citacao } from "../componentes/Citacao";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { Paginacao } from "../componentes/Paginacao";
import { SeloRelevancia } from "../componentes/Selos";
import { ROTULO_PAPEL, ROTULO_RELEVANCIA, dataHora, textoPrazo } from "../util/formato";
import { pode, usarSessao } from "../util/sessao";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { FormConfirmarDescarte } from "./FormConfirmarDescarte";
import { FormReclassificar } from "./FormReclassificar";

type Painel = "confirmar" | "reclassificar" | null;

function Acoes({
  item,
  sinalizado,
  aoConcluir,
  aoRecarregar,
  idTitulo,
}: {
  item: ItemDescartado;
  sinalizado: boolean;
  aoConcluir: (r: ResultadoDecisao) => void;
  aoRecarregar: () => void;
  idTitulo: string;
}) {
  const [aberto, setAberto] = useState<Painel>(null);
  const idPainel = `${idTitulo}-acao`;
  const alternar = (p: Exclude<Painel, null>) => setAberto((a) => (a === p ? null : p));
  return (
    <div className="bloco o-que-fazer">
      <p className="bloco__rotulo">O que fazer</p>
      <div className="o-que-fazer__acoes">
        {sinalizado ? (
          <button
            type="button"
            className={`botao ${aberto === "confirmar" ? "botao--primario" : "botao--secundario"}`}
            aria-expanded={aberto === "confirmar"}
            aria-controls={aberto === "confirmar" ? idPainel : undefined}
            aria-describedby={idTitulo}
            onClick={() => alternar("confirmar")}
          >
            Confirmar descarte
          </button>
        ) : null}
        <button
          type="button"
          className={`botao ${aberto === "reclassificar" ? "botao--primario" : "botao--secundario"}`}
          aria-expanded={aberto === "reclassificar"}
          aria-controls={aberto === "reclassificar" ? idPainel : undefined}
          aria-describedby={idTitulo}
          onClick={() => alternar("reclassificar")}
        >
          Reclassificar
        </button>
      </div>
      {aberto ? (
        <div id={idPainel}>
          {aberto === "confirmar" ? (
            <FormConfirmarDescarte
              itemId={item.item_id}
              avaliacaoId={item.avaliacao_id}
              aoConcluir={aoConcluir}
              aoRecarregar={aoRecarregar}
            />
          ) : (
            <FormReclassificar
              itemId={item.item_id}
              numeroBase={item.numero}
              relevanciaAtual={item.relevancia}
              aoConcluir={aoConcluir}
              aoRecarregar={aoRecarregar}
              nivelTitulo={3}
            />
          )}
        </div>
      ) : null}
    </div>
  );
}

function CartaoDescartado({
  item,
  sinalizado,
  podeDecidir,
  aoConcluir,
  aoRecarregar,
}: {
  item: ItemDescartado;
  sinalizado: boolean;
  podeDecidir: boolean;
  aoConcluir: (r: ResultadoDecisao) => void;
  aoRecarregar: () => void;
}) {
  const idTitulo = `descartado-${item.item_id}`;
  const s = item.sinalizacao;
  const prazo = s ? textoPrazo(s.data_referencia, s.tipo_data, s.dias_ate_data) : null;
  const indicada = s?.relevancia_indicada;
  return (
    <article className={`cartao ${sinalizado ? "cartao--lista cartao--sinalizado" : "cartao--compacta"}`} aria-labelledby={idTitulo}>
      <p className="cartao__topo">
        <SeloRelevancia valor={item.relevancia} />
        {sinalizado ? <span className="etiqueta etiqueta--alerta">Sinalizado pela data</span> : null}
        {prazo ? <span className={`etiqueta etiqueta--prazo prazo prazo--${prazo.tom}`}>{prazo.texto}</span> : null}
        {item.linha_de_base ? <span className="etiqueta">Linha de base</span> : null}
      </p>
      <h3 className="cartao__titulo" id={idTitulo}>
        <Link to={`/itens/${encodeURIComponent(item.item_id)}`}>
          <span className="trecho-fonte">{item.titulo}</span>
        </Link>
      </h3>

      {s ? (
        <div className="bloco bloco--porque">
          <p className="bloco__rotulo">Por que olhar de novo</p>
          <p className="razao-principal">
            Descartado por regra, mas a data indica atenção
            {s.regra_texto ? ` (${s.regra_texto})` : ""}.
          </p>
          {indicada ? (
            <p className="nota">
              Relevância indicada pela data:{" "}
              {ROTULO_RELEVANCIA[indicada as keyof typeof ROTULO_RELEVANCIA] ?? indicada}.
            </p>
          ) : null}
          {s.trecho_data ? <Citacao texto={s.trecho_data} /> : null}
        </div>
      ) : null}

      <div className="bloco">
        <p className="bloco__rotulo">Por que foi descartado</p>
        <p className={s ? "" : "razao-principal"}>{item.motivo_texto}</p>
        {item.justificativa ? <p className="nota">{item.justificativa}</p> : null}
      </div>

      <details className="divulgacao">
        <summary>Fonte, motivo e trecho</summary>
        <div className="divulgacao__corpo">
          <dl className="pares">
            <div>
              <dt>Fonte</dt>
              <dd>
                {item.fonte_nome ?? "Fonte não informada"} · {ROTULO_PAPEL[item.papel] ?? item.papel}
              </dd>
            </div>
            {item.regra ? (
              <div className="pares__auditoria">
                <dt>{ROTULOS_AUDITORIA.regra}</dt>
                <dd>
                  <code>{item.regra}</code>
                </dd>
              </div>
            ) : null}
            {item.termo ? (
              <div>
                <dt>Termo encontrado</dt>
                <dd>{item.termo}</dd>
              </div>
            ) : null}
            <div>
              <dt>Avaliado em</dt>
              <dd>
                {dataHora(item.avaliado_em)}, na {rotuloEtapa(item.camada)} <span className="nota">(avaliação nº {item.numero})</span>
              </dd>
            </div>
          </dl>
          {item.trecho ? <Citacao texto={item.trecho} /> : null}
        </div>
      </details>

      {podeDecidir ? (
        <Acoes item={item} sinalizado={sinalizado} aoConcluir={aoConcluir} aoRecarregar={aoRecarregar} idTitulo={idTitulo} />
      ) : null}
    </article>
  );
}

export function Descartados() {
  usarTituloDocumento("Descartados");
  const sessao = usarSessao();
  const podeDecidir = pode(sessao, "reclassificar");
  const [params] = useSearchParams();
  const pagina = Math.max(1, Number.parseInt(params.get("pagina") ?? "1", 10) || 1);
  const { recurso, recarregar } = usarRecurso((s) => api.descartados(pagina, s), `descartados|${pagina}`);
  const [mensagem, setMensagem] = useState("");
  const d = recurso.estado === "ok" ? recurso.dados : null;

  function concluir(r: ResultadoDecisao) {
    setMensagem(r.mensagem);
    recarregar();
  }

  return (
    <div className="pagina pagina--leitura">
      <CabecalhoPagina
        titulo={NOMES_TELA.descartados}
        sub="Itens que as regras ou a IA marcaram como fora do interesse. Os sinalizados vêm primeiro: a data pede uma segunda olhada."
      />

      <div aria-live="polite">{mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}</div>

      {recurso.estado === "carregando" ? <Carregando texto="Carregando os descartados…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {d ? (
        <>
          <section className="secao secao--primeira" aria-labelledby="sinalizados-titulo">
            <h2 id="sinalizados-titulo">Descartado por regra, mas a data indica atenção</h2>
            {d.sinalizados.length ? (
              <ol className="lista-cartoes">
                {d.sinalizados.map((i) => (
                  <li key={i.item_id}>
                    <CartaoDescartado item={i} sinalizado podeDecidir={podeDecidir} aoConcluir={concluir} aoRecarregar={recarregar} />
                  </li>
                ))}
              </ol>
            ) : (
              <EstadoVazio>
                <p>Nenhum descartado com data que peça atenção.</p>
              </EstadoVazio>
            )}
          </section>

          <section className="secao" aria-labelledby="descartados-titulo">
            <h2 id="descartados-titulo">Descartados</h2>
            {d.descartados.length ? (
              <ol className="lista-cartoes lista-cartoes--compacta">
                {d.descartados.map((i) => (
                  <li key={i.item_id}>
                    <CartaoDescartado
                      item={i}
                      sinalizado={false}
                      podeDecidir={podeDecidir}
                      aoConcluir={concluir}
                      aoRecarregar={recarregar}
                    />
                  </li>
                ))}
              </ol>
            ) : (
              <EstadoVazio>
                <p>Nenhum item descartado.</p>
              </EstadoVazio>
            )}
            <Paginacao
              paginacao={d.paginacao}
              hrefDaPagina={(p) => (p > 1 ? `/descartados?pagina=${p}` : "/descartados")}
              rotulo="Páginas dos descartados"
            />
          </section>
        </>
      ) : null}
    </div>
  );
}
