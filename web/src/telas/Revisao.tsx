import { CabecalhoPagina } from "../componentes/CabecalhoPagina";
import { NOMES_TELA } from "../util/rotulos";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/api";
import type { LinhaRevisao, Relevancia } from "../api/modelos";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { Filtros } from "../componentes/Filtros";
import { LinkPainel } from "../componentes/LinkPainel";
import { Pilula, SeloRelevancia } from "../componentes/Selos";
import { ROTULO_ESTADO_REVISAO, ROTULO_NIVEL, dataHora } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

const RELEVANCIAS = [
  { valor: "alta", rotulo: "Alta" },
  { valor: "media", rotulo: "Média" },
];

export const NIVEL_ESTADO_REVISAO: Record<string, Relevancia> = {
  aguardando_revisao: "media",
  aprovado: "baixa",
  ajustado: "baixa",
  descartado: "nao_se_aplica",
};

const ROTULO_EFEITO: Record<string, string> = { negativo: "Efeito negativo", positivo: "Efeito positivo", misto: "Efeito misto", a_avaliar: "Efeito a avaliar", neutro: "Efeito neutro" };

function CartaoRevisao({ d }: { d: LinhaRevisao }) {
  const id = `revisao-${d.id}`;
  const rel = d.relevancia === "alta" || d.relevancia === "media" || d.relevancia === "baixa" ? d.relevancia : null;
  const [principal, ...outras] = d.razoes;
  return (
    <article className="cartao cartao--lista" aria-labelledby={id}>
      <p className="cartao__topo">
        {rel ? <SeloRelevancia valor={rel} /> : null}
        <Pilula nivel={NIVEL_ESTADO_REVISAO[d.estado] ?? "nao_se_aplica"} prefixo="Estado" rotulo={ROTULO_ESTADO_REVISAO[d.estado] ?? d.estado} />
        <span className="etiqueta">Prioridade {(ROTULO_NIVEL[d.nivel] ?? d.nivel).toLowerCase()}</span>
        <span className="etiqueta">{ROTULO_EFEITO[d.efeito] ?? d.efeito}</span>
      </p>
      <h2 className="cartao__titulo" id={id}>
        <Link to={`/revisao/${encodeURIComponent(d.id)}`}>
          <span className="trecho-fonte">{d.titulo}</span>
        </Link>
      </h2>
      {principal ? (
        <div className="bloco bloco--porque">
          <p className="bloco__rotulo">Por que revisar</p>
          <p className="razao-principal">{principal}</p>
          {outras.length ? (
            <ul className="razoes">
              {outras.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
      {d.destaques.length ? (
        <ul className="contagens" aria-label="Destaques">
          {d.destaques.map((x) => (
            <li key={x.codigo} className={`etiqueta etiqueta--${x.codigo}`}>
              {x.texto}
            </li>
          ))}
        </ul>
      ) : null}
      <p className="cartao__rodape">
        <span>Gerado em {dataHora(d.criado_em)}</span>
        <LinkPainel href={`/itens/${d.item_id}`} className="link-discreto" aria-describedby={id}>
          Ver o item
        </LinkPainel>
      </p>
    </article>
  );
}

export function Revisao() {
  usarTituloDocumento(NOMES_TELA.revisao);
  const [params, setParams] = useSearchParams();
  const estado = params.get("estado") ?? "";
  const relevancia = params.get("relevancia") ?? "";
  const { recurso, recarregar } = usarRecurso((s) => api.revisao({ estado, relevancia }, s), `revisao|${estado}|${relevancia}`);
  const r = recurso.estado === "ok" ? recurso.dados : null;

  return (
    <div className="pagina pagina--leitura">
      <CabecalhoPagina
        titulo={NOMES_TELA.revisao}
        sub="Pré-diagnósticos da IA para o time fiscal revisar: por que olhar, o que destacam e em que situação estão."
      />

      <Filtros
        rotulo="Filtrar os diagnósticos"
        campos={[
          { nome: "estado", rotulo: "Estado", opcoes: r?.estados ?? [], vazio: "Todos os estados" },
          { nome: "relevancia", rotulo: "Relevância", opcoes: RELEVANCIAS, vazio: "Todas" },
        ]}
        valores={{ estado, relevancia }}
        aoAplicar={(v) => setParams(Object.fromEntries(Object.entries(v).filter(([, x]) => x)))}
        hrefLimpar="/revisao"
      />

      {recurso.estado === "carregando" ? <Carregando texto="Carregando os diagnósticos…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {r && r.diagnosticos.length === 0 ? (
        <EstadoVazio>
          <p>Nenhum diagnóstico com esses filtros.</p>
        </EstadoVazio>
      ) : null}
      {r && r.diagnosticos.length ? (
        <ol className="lista-cartoes" aria-label="Diagnósticos">
          {r.diagnosticos.map((d) => (
            <li key={d.id}>
              <CartaoRevisao d={d} />
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  );
}
