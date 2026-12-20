import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api/api";
import type { RegistrosReferencia } from "../api/modelos";
import { Carregando } from "../componentes/Estados";
import { ErroReferencia, SemAcessoIndividual } from "../componentes/EstadosReferencia";
import { SeloTom } from "../componentes/Selos";
import { pode, usarSessao } from "../util/sessao";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

const ROTULOS: Record<string, string> = { clientes_publicos: "Clientes públicos", fornecedores: "Fornecedores" };
const VERDADEIRO = ["1", "true", "on", "sim"];

/**
 * `/referencias/tabelas/:tabela?so_pendentes=1` (spec 003 §5.3): registros vigentes com CNPJ e razão social.
 * Dado individualizado: só com ver_referencia_individual (sem ela, a tela nem consulta a API); não vai para a IA.
 */
export function ReferenciaTabela() {
  const { tabela = "" } = useParams();
  const [busca] = useSearchParams();
  const soPendentes = VERDADEIRO.includes(busca.get("so_pendentes") ?? "");
  const titulo = ROTULOS[tabela] ?? "Tabela de referência";
  usarTituloDocumento(soPendentes ? `${titulo}: pendentes` : titulo);
  const permitido = pode(usarSessao(), "ver_referencia_individual");
  const base = `/referencias/tabelas/${encodeURIComponent(tabela)}`;

  return (
    <div className="pagina">
      <p className="voltar">
        <Link to="/referencias">Voltar às referências</Link>
      </p>
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          {titulo}
        </h1>
      </div>
      {permitido ? (
        <>
          <div className="mensagem mensagem--aviso">
            <p>
              <strong>Dados individualizados:</strong> acesso restrito às administradoras. Estes dados não são enviados à IA.
            </p>
          </div>
          <nav className="abas segmentado" aria-label="Filtro de registros">
            <ul>
              <li>
                <Link className="abas__link" to={base} aria-current={soPendentes ? undefined : "page"}>
                  Todos
                </Link>
              </li>
              <li>
                <Link className="abas__link" to={`${base}?so_pendentes=1`} aria-current={soPendentes ? "page" : undefined}>
                  Só pendentes
                </Link>
              </li>
            </ul>
          </nav>
          <Registros tabela={tabela} soPendentes={soPendentes} />
        </>
      ) : (
        <SemAcessoIndividual />
      )}
    </div>
  );
}

function Registros({ tabela, soPendentes }: { tabela: string; soPendentes: boolean }) {
  const { recurso, recarregar } = usarRecurso(
    (s) => api.registrosReferencia(tabela, soPendentes, s),
    `referencias-tabela|${tabela}|${soPendentes}`,
  );
  if (recurso.estado === "carregando") return <Carregando texto="Carregando os registros…" />;
  if (recurso.estado === "erro") return <ErroReferencia erro={recurso.erro} aoTentarDeNovo={recarregar} />;
  return <TabelaRegistros r={recurso.dados} />;
}

function TabelaRegistros({ r }: { r: RegistrosReferencia }) {
  const clientes = r.tabela === "clientes_publicos";
  const legenda = `${r.so_pendentes ? "Registros pendentes" : "Registros vigentes"} (${r.linhas.length.toLocaleString("pt-BR")})`;
  return (
    <>
      <div className="tabela-rolavel" role="region" aria-label={legenda} tabIndex={0}>
        <table className="tabela">
          <caption>{legenda}</caption>
          <thead>
            <tr>
              <th scope="col">CNPJ</th>
              <th scope="col">Razão social</th>
              {clientes ? (
                <>
                  <th scope="col">Esfera</th>
                  <th scope="col">UF</th>
                </>
              ) : (
                <th scope="col">Regime</th>
              )}
            </tr>
          </thead>
          <tbody>
            {r.linhas.map((l, i) => (
              <tr key={`${l.cnpj}|${i}`}>
                <td>
                  <code>{l.cnpj}</code>
                </td>
                <td>{l.razao_social}</td>
                {clientes ? (
                  <>
                    <td>{l.pendencia ? <SeloTom rotulo={l.pendencia} tom="aviso" /> : (l.esfera_rotulo ?? l.esfera)}</td>
                    <td>{l.uf ?? "—"}</td>
                  </>
                ) : (
                  <td>{l.pendencia ? <SeloTom rotulo={l.pendencia} tom="aviso" /> : (l.regime_rotulo ?? l.regime)}</td>
                )}
              </tr>
            ))}
            {!r.linhas.length ? (
              <tr>
                <td colSpan={clientes ? 4 : 3}>{r.so_pendentes ? "Nenhum registro pendente." : "Nenhum registro."}</td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
      {r.linhas.length >= r.limite ? (
        <p className="nota">Mostrando os primeiros {r.limite.toLocaleString("pt-BR")} registros.</p>
      ) : null}
    </>
  );
}
