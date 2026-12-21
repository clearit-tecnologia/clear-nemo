import { CabecalhoPagina } from "../componentes/CabecalhoPagina";
import { NOMES_TELA } from "../util/rotulos";
import { useLocation } from "react-router-dom";
import { api } from "../api/api";
import { DocumentoPerfil } from "../componentes/DocumentoPerfil";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { ListaPresumidos } from "../componentes/Presumidos";
import { Versoes } from "../componentes/Versoes";
import { dataHora } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

/** Mensagem de sucesso passada pela navegação (ex.: depois de salvar uma seção). */
export function mensagemDaNavegacao(estado: unknown): string {
  return estado && typeof estado === "object" && "mensagem" in estado && typeof estado.mensagem === "string" ? estado.mensagem : "";
}

/** `/perfil` (spec 003 §5.1; CA003-02, CA003-03): versão vigente, seções, histórico e links de edição. */
export function Perfil() {
  usarTituloDocumento("Perfil Fiscal");
  const local = useLocation();
  const mensagem = mensagemDaNavegacao(local.state);
  const { recurso, recarregar } = usarRecurso((s) => api.perfil(s), "perfil");
  const p = recurso.estado === "ok" ? recurso.dados : null;

  return (
    <div className="pagina pagina--leitura">
      <CabecalhoPagina
        titulo={NOMES_TELA.perfil}
        sub={
          p?.vigente ? (
            <>
              Versão vigente <strong>{p.vigente.numero}</strong>, por {p.vigente.autor}, em {dataHora(p.vigente.criado_em)}.
            </>
          ) : null
        }
      >
        {p?.vigente?.justificativa ? <p className="nota">Justificativa: {p.vigente.justificativa}</p> : null}
      </CabecalhoPagina>

      <div aria-live="polite">{mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}</div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando o Perfil Fiscal…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {p ? (
        <>
          {!p.documento.aprovado_pelo_fiscal ? (
            <div className="mensagem mensagem--aviso">
              <p>
                <strong>Atenção:</strong> palavras-chave aguardando aprovação do fiscal. Os temas, as exclusões e os termos da
                trilha Zona Franca foram redigidos pela equipe e ainda não foram validados.
              </p>
            </div>
          ) : null}
          {!p.pode_editar ? <p className="nota">O seu perfil pode consultar o Perfil Fiscal, mas não editá-lo.</p> : null}

          <DocumentoPerfil
            documento={p.documento}
            rotulos={p.rotulos}
            presumidos={p.presumidos}
            editaveis={p.pode_editar ? p.secoes_editaveis : []}
          />

          <div className="secao pilha-cartoes">
            <Versoes versoes={p.versoes} titulo="Histórico de versões" />
          </div>
          {p.versoes.length ? (
            <nav className="secao" aria-label="Abrir uma versão do perfil">
              <p className="nota">Abrir versão:</p>
              <ul className="lista-chips">
                {p.versoes.map((v) => (
                  <li key={v.numero}>
                    <LinkPainel href={v.href} className="chip chip--link">
                      <span className="sr-only">Versão</span> {v.numero}
                      {v.vigente ? (
                        <>
                          {" "}
                          <span className="sr-only">(vigente)</span>
                        </>
                      ) : null}
                    </LinkPainel>
                  </li>
                ))}
              </ul>
            </nav>
          ) : null}
          <ListaPresumidos presumidos={p.presumidos} />
        </>
      ) : null}
    </div>
  );
}
