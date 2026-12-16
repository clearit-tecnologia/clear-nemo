import { api } from "../api/api";
import { LinhaDoTempoVigencias } from "../componentes/BlocosPainel";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { dataCurta } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

/** `/vigencias` (spec 008 CA008-05): a linha do tempo completa (recentes, próximos, depois e não identificada). */
export function Vigencias() {
  usarTituloDocumento("Linha do tempo de vigências");
  const { recurso, recarregar } = usarRecurso((s) => api.vigencias(s), "vigencias");
  const p = recurso.estado === "ok" ? recurso.dados : null;
  return (
    <div className="pagina pagina--leitura">
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          Linha do tempo de vigências
        </h1>
        {p ? (
          <p className="pagina__sub">
            Hoje: {dataCurta(p.hoje)} · <LinkPainel href="/">Voltar ao painel</LinkPainel>
          </p>
        ) : null}
      </div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando a linha do tempo…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {p ? <LinhaDoTempoVigencias linha={p.linha_do_tempo} /> : null}
    </div>
  );
}
