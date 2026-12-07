import type { VersaoHistorico } from "../api/modelos";
import { ROTULO_ORIGEM, dataHora } from "../util/formato";

/** Histórico de versões (a mais recente primeiro) em disclosure com tabela. */
export function Versoes({ versoes, titulo = "Versões" }: { versoes: VersaoHistorico[]; titulo?: string }) {
  if (!versoes.length) return null;
  return (
    <details className="divulgacao divulgacao--cartao">
      <summary>
        {titulo} <span className="divulgacao__conta">({versoes.length})</span>
      </summary>
      <div className="tabela-rolavel" tabIndex={0} role="region" aria-label={titulo}>
        <table className="tabela">
          <caption className="sr-only">{titulo}, da mais recente para a mais antiga</caption>
          <thead>
            <tr>
              <th scope="col">Nº</th>
              <th scope="col">Quando</th>
              <th scope="col">Quem</th>
              <th scope="col">Justificativa</th>
            </tr>
          </thead>
          <tbody>
            {versoes.map((v) => (
              <tr key={v.numero}>
                <td>
                  {v.numero}
                  {v.vigente ? <span className="nota"> (vigente)</span> : null}
                </td>
                <td>{dataHora(v.criado_em)}</td>
                <td>
                  {v.autor} <span className="nota">({ROTULO_ORIGEM[v.origem] ?? v.origem})</span>
                </td>
                <td>{v.justificativa ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
