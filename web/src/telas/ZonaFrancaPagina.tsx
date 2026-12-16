import { api } from "../api/api";
import { ListaItensResumo } from "../componentes/BlocosPainel";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { dataCurta } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

/** `/zona-franca` (spec 008 CA008-03, §5.2): os itens contados no bloco Zona Franca / Suframa. */
export function ZonaFrancaPagina() {
  usarTituloDocumento("Zona Franca / Suframa: itens");
  const { recurso, recarregar } = usarRecurso((s) => api.zonaFranca(s), "zona-franca");
  const p = recurso.estado === "ok" ? recurso.dados : null;
  return (
    <div className="pagina pagina--leitura">
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          Zona Franca / Suframa: itens
        </h1>
        {p ? (
          <p className="pagina__sub">
            Hoje: {dataCurta(p.hoje)} · <LinkPainel href="/mapa">Mapa de Benefícios</LinkPainel> ·{" "}
            <LinkPainel href="/">Voltar ao painel</LinkPainel>
          </p>
        ) : null}
      </div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando os itens…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {p ? (
        <>
          <section className="secao" aria-labelledby="zf-alteracoes">
            <h2 id="zf-alteracoes">Alterações da LC 214 por capítulo ({p.alteracoes.length.toLocaleString("pt-BR")})</h2>
            {p.alteracoes.length ? (
              <ListaItensResumo itens={p.alteracoes} rotulo="Alterações da LC 214 por capítulo" />
            ) : (
              <p className="nota">Nenhuma alteração de capítulo.</p>
            )}
          </section>
          <section className="secao" aria-labelledby="zf-itens">
            <h2 id="zf-itens">Itens da trilha Zona Franca ({p.itens.length.toLocaleString("pt-BR")})</h2>
            {p.itens.length ? (
              <ListaItensResumo itens={p.itens} rotulo="Itens da trilha Zona Franca" />
            ) : (
              <p className="nota">Nenhum item na trilha.</p>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
