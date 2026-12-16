import { api } from "../api/api";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { dataCurta } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { Prioridade } from "./Painel";

/** `/prioridades` (spec 008 §6.2): a lista completa das Prioridades da semana, na ordem do servidor (ADR-96). */
export function PrioridadesPagina() {
  usarTituloDocumento("Prioridades da semana");
  const { recurso, recarregar } = usarRecurso((s) => api.prioridades(s), "prioridades");
  const p = recurso.estado === "ok" ? recurso.dados : null;
  return (
    <div className="pagina pagina--leitura">
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          Prioridades da semana
        </h1>
        {p ? (
          <p className="pagina__sub">
            Hoje: {dataCurta(p.hoje)} · {p.prioridades.total.toLocaleString("pt-BR")}{" "}
            {p.prioridades.total === 1 ? "prioridade" : "prioridades"} · <LinkPainel href="/">Voltar ao painel</LinkPainel>
          </p>
        ) : null}
      </div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando as prioridades…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {p?.prioridades.aviso_acoes ? <p className="mensagem mensagem--aviso">{p.prioridades.aviso_acoes}</p> : null}
      {p ? <h2 className="sr-only">Todas as prioridades</h2> : null}
      {p && p.prioridades.linhas.length ? (
        <ol className="lista-cartoes lista-cartoes--compacta" aria-label="Prioridades da semana">
          {p.prioridades.linhas.map((l, i) => (
            <li key={`${l.tipo}-${l.ref_id}`}>
              <Prioridade l={l} i={i} />
            </li>
          ))}
        </ol>
      ) : null}
      {p && !p.prioridades.linhas.length ? (
        <EstadoVazio>
          <p>Nada com prazo nos próximos {p.prioridades.janela_dias} dias.</p>
        </EstadoVazio>
      ) : null}
    </div>
  );
}
