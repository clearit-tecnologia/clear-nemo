import { Fragment } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/api";
import { DocumentoPerfil } from "../componentes/DocumentoPerfil";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { ListaPresumidos } from "../componentes/Presumidos";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

/** `/perfil/versoes/:numero`: versão histórica do Perfil Fiscal, só leitura, com as seções alteradas. */
export function PerfilVersao() {
  const { numero = "" } = useParams();
  const titulo = `Perfil Fiscal · versão ${numero}`;
  usarTituloDocumento(titulo);
  const { recurso, recarregar } = usarRecurso((s) => api.perfilVersao(numero, s), `perfil-versao|${numero}`);
  const v = recurso.estado === "ok" ? recurso.dados : null;

  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to="/perfil">Voltar à versão vigente</Link>
      </p>
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          {titulo}
        </h1>
      </div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando a versão…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {v ? (
        <>
          <div className="mensagem mensagem--aviso">
            <p>
              <strong>Versão histórica:</strong> somente leitura.{" "}
              {v.secoes_alteradas.length ? (
                <>
                  Seções alteradas nesta versão:{" "}
                  {v.secoes_alteradas.map((s, i) => (
                    <Fragment key={s}>
                      {i ? ", " : null}
                      <a href={`#perfil-${s}`}>{v.rotulos.secoes[s] ?? s}</a>
                    </Fragment>
                  ))}
                  .
                </>
              ) : (
                "Nenhuma seção alterada em relação à versão anterior."
              )}
            </p>
          </div>
          <DocumentoPerfil documento={v.documento} rotulos={v.rotulos} presumidos={v.presumidos} alteradas={v.secoes_alteradas} />
          <ListaPresumidos presumidos={v.presumidos} />
        </>
      ) : null}
    </div>
  );
}
