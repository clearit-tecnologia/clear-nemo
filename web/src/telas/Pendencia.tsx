import { useParams } from "react-router-dom";
import { api } from "../api/api";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { dataCurta } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

/** Spec 008 CA008-17: cada contagem do cartão "Pendências de processamento" leva aos itens que a compõem. */
export function Pendencia() {
  const { tipo = "" } = useParams();
  const { recurso, recarregar } = usarRecurso((s) => api.pendencia(tipo, s), `pendencia|${tipo}`);
  const p = recurso.estado === "ok" ? recurso.dados : null;
  const titulo = p ? `Pendências: ${p.rotulo}` : "Pendências de processamento";
  usarTituloDocumento(titulo);

  return (
    <div className="pagina pagina--leitura">
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          {titulo}
        </h1>
        {p ? (
          <p className="pagina__sub">
            Hoje: {dataCurta(p.hoje)} · {p.itens.length.toLocaleString("pt-BR")} {p.itens.length === 1 ? "item" : "itens"} ·{" "}
            <LinkPainel href="/">Voltar ao painel</LinkPainel>
          </p>
        ) : null}
      </div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando as pendências…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {p && p.itens.length === 0 ? (
        <EstadoVazio>
          <p>Nenhum item nesta pendência.</p>
        </EstadoVazio>
      ) : null}
      {p && p.itens.length ? (
        <ul className="lista-simples" aria-label={p.rotulo}>
          {p.itens.map((i, n) => (
            <li key={`${i.item_id}|${n}`}>
              <LinkPainel href={i.href}>{i.titulo}</LinkPainel>
              {i.detalhe ? <span className="nota"> · {i.detalhe}</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
