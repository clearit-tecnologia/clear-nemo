import { Link } from "react-router-dom";
import { api } from "../api/api";
import { Carregando } from "../componentes/Estados";
import { ErroReferencia, SemAcessoIndividual } from "../componentes/EstadosReferencia";
import { pode, usarSessao } from "../util/sessao";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

const TITULO = "Pendências das tabelas de referência";

/** `/referencias/pendencias` (spec 003 §5.4; RF13; CA003-12): contagem por tipo, sem CNPJ; restrita como na tela antiga. */
export function ReferenciaPendencias() {
  usarTituloDocumento(TITULO);
  const permitido = pode(usarSessao(), "ver_referencia_individual");
  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to="/referencias">Voltar às referências</Link>
      </p>
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          {TITULO}
        </h1>
        <p className="pagina__sub">
          Cliente público sem esfera e fornecedor sem regime (ou com regime DESCONHECIDO) geram pendência. Elas são resolvidas com
          uma nova carga.
        </p>
      </div>
      {permitido ? <Lista /> : <SemAcessoIndividual />}
    </div>
  );
}

function Lista() {
  const { recurso, recarregar } = usarRecurso((s) => api.pendenciasReferencia(s), "referencias-pendencias");
  if (recurso.estado === "carregando") return <Carregando texto="Carregando as pendências…" />;
  if (recurso.estado === "erro") return <ErroReferencia erro={recurso.erro} aoTentarDeNovo={recarregar} />;
  const lista = recurso.dados.pendencias;
  return (
    <div className="tabela-rolavel" role="region" aria-label="Pendências abertas" tabIndex={0}>
      <table className="tabela">
        <caption className="sr-only">Pendências abertas</caption>
        <thead>
          <tr>
            <th scope="col">Tipo</th>
            <th scope="col">Descrição</th>
            <th scope="col" className="tabela__numero">
              Quantidade
            </th>
          </tr>
        </thead>
        <tbody>
          {lista.map((p) => (
            <tr key={p.tipo}>
              <td>{p.rotulo}</td>
              <td>{p.descricao}</td>
              <td className="tabela__numero">{p.quantidade.toLocaleString("pt-BR")}</td>
            </tr>
          ))}
          {!lista.length ? (
            <tr>
              <td colSpan={3}>Nenhuma pendência.</td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
