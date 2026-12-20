import { ROTULO_PAPEL, dataHora, dataCurta } from "../util/formato";
import { urlExterna } from "../util/url";

type Props = {
  nome?: string | null;
  orgao?: string | null;
  papel?: string | null;
  publicadoEm?: string | null;
  capturadoEm?: string | null;
  url?: string | null;
};

/** "Aqui está a fonte": órgão, papel, publicação, captura e o link do original. */
export function Fonte({ nome, orgao, papel, publicadoEm, capturadoEm, url: bruta }: Props) {
  // Só site externo http(s): caminho interno ou outro esquema não vira link comum fora do roteador.
  const url = urlExterna(bruta, true);
  return (
    <dl className="fonte">
      <div>
        <dt>Fonte</dt>
        <dd>
          {nome || "Fonte não informada"}
          {orgao && nome && !nome.startsWith(orgao) ? ` (${orgao})` : ""}
          {papel ? <span className="fonte__papel"> · {ROTULO_PAPEL[papel] ?? papel}</span> : null}
        </dd>
      </div>
      {publicadoEm ? (
        <div>
          <dt>Publicada em</dt>
          <dd>
            <time dateTime={publicadoEm}>{dataCurta(publicadoEm)}</time>
          </dd>
        </div>
      ) : null}
      {capturadoEm ? (
        <div>
          <dt>Capturada em</dt>
          <dd>
            <time dateTime={capturadoEm}>{dataHora(capturadoEm)}</time>
          </dd>
        </div>
      ) : null}
      {url ? (
        <div>
          <dt>Original</dt>
          <dd>
            <a href={url} rel="noopener noreferrer" className="link-externo">
              Abrir o texto original<span className="sr-only"> (site da fonte)</span>
            </a>
          </dd>
        </div>
      ) : null}
    </dl>
  );
}
