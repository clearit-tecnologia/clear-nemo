import { ROTULO_PAPEL, dataHora, dataCurta } from "../util/formato";
import { urlExterna } from "../util/url";

type Props = {
  nome?: string | null;
  orgao?: string | null;
  papel?: string | null;
  publicadoEm?: string | null;
  capturadoEm?: string | null;
  /** Página da fonte onde o item foi visto (`url_fonte`): rótulo "Página da fonte". */
  url?: string | null;
  /** Documento na fonte (`url_documento`, versão mais recente): vira o link principal quando existe. */
  urlDocumento?: string | null;
};

/** "Aqui está a fonte": órgão, papel, publicação, captura, o documento na fonte e a página onde o item foi visto. */
export function Fonte({ nome, orgao, papel, publicadoEm, capturadoEm, url: bruta, urlDocumento }: Props) {
  // Só site externo http(s): caminho interno ou outro esquema não vira link comum fora do roteador.
  const documento = urlExterna(urlDocumento, true);
  const pagina = urlExterna(bruta, true);
  // Quando a página e o documento são o mesmo endereço, basta o link do documento.
  const url = pagina && pagina !== documento ? pagina : null;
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
      {documento ? (
        <div>
          <dt>Documento</dt>
          <dd>
            <a href={documento} rel="noopener noreferrer" className="link-externo">
              Abrir o documento na fonte<span className="sr-only"> (site da fonte)</span>
            </a>
          </dd>
        </div>
      ) : null}
      {url ? (
        <div>
          <dt>Página da fonte</dt>
          <dd>
            <a href={url} rel="noopener noreferrer" className="link-externo">
              Abrir a página da fonte<span className="sr-only"> (onde o item foi visto)</span>
            </a>
          </dd>
        </div>
      ) : null}
    </dl>
  );
}
