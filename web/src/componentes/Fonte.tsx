import { ROTULO_PAPEL, dataHora, dataCurta } from "../util/formato";
import { NOTA_FICTICIA, urlExterna, urlFicticia } from "../util/url";
import { LinkPainel } from "./LinkPainel";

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
  /**
   * Visualizador do texto arquivado no painel (`texto_href`): quando o endereço da fonte é fictício
   * (`.invalid`, dados da demonstração), o link externo dá lugar a "Ver o documento no painel".
   */
  textoHref?: string | null;
};

/** "Aqui está a fonte": órgão, papel, publicação, captura, o documento na fonte e a página onde o item foi visto. */
export function Fonte({ nome, orgao, papel, publicadoEm, capturadoEm, url: bruta, urlDocumento, textoHref }: Props) {
  // Só site externo http(s): caminho interno ou outro esquema não vira link comum fora do roteador.
  const docExterno = urlExterna(urlDocumento, true);
  const pagExterna = urlExterna(bruta, true);
  // Endereço fictício (.invalid) nunca vira link externo: o clique não abriria nada.
  const docFicticio = urlFicticia(docExterno);
  const pagFicticia = urlFicticia(pagExterna);
  const documento = docFicticio ? null : docExterno;
  const pagina = pagFicticia ? null : pagExterna;
  // Quando a página e o documento são o mesmo endereço, basta o link do documento.
  const url = pagina && pagina !== documento ? pagina : null;
  // Um único lugar para o fictício: no "Documento" quando era o documento; senão, na "Página da fonte".
  const ficticio = docFicticio || pagFicticia ? (docFicticio ? "Documento" : "Página da fonte") : null;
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
      {ficticio === "Documento" ? <LinhaFicticia rotulo={ficticio} textoHref={textoHref} /> : null}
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
      {ficticio === "Página da fonte" ? <LinhaFicticia rotulo={ficticio} textoHref={textoHref} /> : null}
    </dl>
  );
}

/** Fonte com endereço fictício: link interno para o documento no painel (quando há) e a nota explicando. */
function LinhaFicticia({ rotulo, textoHref }: { rotulo: string; textoHref?: string | null }) {
  return (
    <div>
      <dt>{rotulo}</dt>
      <dd>
        {textoHref ? (
          <>
            <LinkPainel href={textoHref}>Ver o documento no painel</LinkPainel>{" "}
          </>
        ) : null}
        <span className="nota">{NOTA_FICTICIA}</span>
      </dd>
    </div>
  );
}
