import { useParams } from "react-router-dom";
import { api } from "../api/api";
import { CartaoDecisao } from "../componentes/CartaoDecisao";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { dataCurta, dataHora } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { NOTA_FICTICIA, urlExterna, urlFicticia } from "../util/url";

/** Spec 008 CA008-20: a contagem do cartão do tema leva aos mesmos itens, com fonte, versão e captura. */
export function TemaNovidades() {
  const { codigo = "" } = useParams();
  const { recurso, recarregar } = usarRecurso((s) => api.tema(codigo, s), `tema|${codigo}`);
  const t = recurso.estado === "ok" ? recurso.dados : null;
  usarTituloDocumento(t ? `Novidades: ${t.nome}` : "Novidades do tema");

  return (
    <div className="pagina pagina--leitura">
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          {t ? `Novidades: ${t.nome}` : "Novidades do tema"}
        </h1>
        {t ? (
          <p className="pagina__sub">
            De {dataCurta(t.desde)} a {dataCurta(t.hoje)} · {t.itens.length} {t.itens.length === 1 ? "item" : "itens"} ·{" "}
            <LinkPainel href="/">Voltar ao painel</LinkPainel>
          </p>
        ) : null}
      </div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando os itens do tema…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {t && t.itens.length === 0 ? (
        <EstadoVazio>
          <p>
            Nenhuma novidade de {t.nome} nos últimos {t.janela_dias} dias.
          </p>
        </EstadoVazio>
      ) : null}
      {t && t.itens.length ? (
        <ol className="lista-cartoes" aria-label={`Itens contados no cartão ${t.nome}`}>
          {t.itens.map((n) => {
            const url = urlExterna(n.item.url_fonte, true);
            return (
              <li key={n.item.item_id}>
                <CartaoDecisao item={n.item} />
                <p className="nota">
                  {url && urlFicticia(url) ? (
                    NOTA_FICTICIA
                  ) : url ? (
                    <a href={url} rel="noopener noreferrer">
                      Abrir na fonte
                    </a>
                  ) : (
                    "Fonte sem endereço"
                  )}
                  {" · "}
                  {n.versao_numero ? (
                    <>
                      <LinkPainel href={`/itens/${n.item.item_id}`}>Versão {n.versao_numero}</LinkPainel>
                      {n.versao_capturada_em ? ` capturada em ${dataHora(n.versao_capturada_em)}` : ""}
                    </>
                  ) : (
                    "Sem documento arquivado (notícia ou proposição)"
                  )}
                  {n.item.capturado_em ? ` · Primeira captura em ${dataHora(n.item.capturado_em)}` : ""}
                </p>
              </li>
            );
          })}
        </ol>
      ) : null}
    </div>
  );
}
