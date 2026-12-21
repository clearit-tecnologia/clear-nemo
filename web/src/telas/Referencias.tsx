import { CabecalhoPagina } from "../componentes/CabecalhoPagina";
import { NOMES_TELA } from "../util/rotulos";
import { Link } from "react-router-dom";
import { api } from "../api/api";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { ListaPresumidos, SeloSePresumido } from "../componentes/Presumidos";
import { SeloTom } from "../componentes/Selos";
import { dataHora } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

export const PRESUMIDO_RESUMO = "003-d009-ufs";

/** `/referencias` (spec 003 §5.3, §5.4; Princípio 4; CA003-08, CA003-13): situação, resumo para a IA e cargas. */
export function Referencias() {
  usarTituloDocumento(NOMES_TELA.referencias);
  const { recurso, recarregar } = usarRecurso((s) => api.referencias(s), "referencias");
  const r = recurso.estado === "ok" ? recurso.dados : null;

  return (
    <div className="pagina">
      <CabecalhoPagina
        titulo={NOMES_TELA.referencias}
        sub="Clientes públicos e fornecedores: o que a IA recebe e o histórico de cargas."
        acoes={
          r && (r.pode_upload || r.pode_individual) ? (
          <>
            {r.pode_upload ? (
              <Link className="botao botao--primario" to="/referencias/enviar">
                Enviar carga (CSV)
              </Link>
            ) : null}
            {r.pode_individual ? (
              <Link className="botao botao--secundario" to="/referencias/pendencias">
                Pendências
              </Link>
            ) : null}
          </>
          ) : null
        }
      />

      {recurso.estado === "carregando" ? <Carregando texto="Carregando as referências…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {r ? (
        <>
          <section className="secao" aria-labelledby="ref-situacao">
            <h2 id="ref-situacao">Situação das tabelas</h2>
            <ul className="grade-cartoes">
              {r.situacao.map((t) => (
                <li key={t.tabela} className="cartao">
                  <h3 className="cartao__titulo">{t.rotulo}</h3>
                  <p className="nota">{t.atualizado_em ? `Atualizada em ${dataHora(t.atualizado_em)}` : "Sem carga aprovada"}</p>
                  {t.href ? (
                    <p>
                      <LinkPainel href={t.href}>
                        Ver registros{" "}<span className="sr-only">de {t.rotulo.toLowerCase()}</span>
                      </LinkPainel>
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>

          <section className="secao cartao" aria-labelledby="ref-resumo">
            <h2 id="ref-resumo">
              O que a IA recebe (sem dados individuais) <SeloSePresumido id={PRESUMIDO_RESUMO} presumidos={r.presumidos} />
            </h2>
            <p className="nota">
              A IA recebe só contagens e percentuais por esfera, UF e regime; nunca CNPJ, razão social ou município isolado.
              Contagens pequenas aparecem como faixa (“menos de 3”), para que ninguém seja identificado por exclusão.
            </p>
            {r.fonte_indisponivel ? (
              <div className="mensagem mensagem--aviso" role="status">
                <p>
                  <strong>Fonte indisponível:</strong> não foi possível montar o resumo agora. Ele volta quando a fonte das tabelas
                  responder.
                </p>
              </div>
            ) : r.resumo_texto ? (
              <div className="tabela-rolavel" role="region" aria-label="Resumo agregado enviado à IA" tabIndex={0}>
                <pre className="bloco-mono">{r.resumo_texto}</pre>
              </div>
            ) : (
              <p className="nota">Ainda não há tabelas carregadas para resumir.</p>
            )}
          </section>

          <section className="secao" aria-labelledby="ref-cargas">
            <h2 id="ref-cargas">Histórico de cargas</h2>
            <div className="tabela-rolavel" role="region" aria-label="Tabela do histórico de cargas" tabIndex={0}>
              <table className="tabela">
                <caption className="sr-only">Histórico de cargas, da mais nova para a mais antiga</caption>
                <thead>
                  <tr>
                    <th scope="col">Carga</th>
                    <th scope="col">Tabela</th>
                    <th scope="col">Enviada em</th>
                    <th scope="col">Validação</th>
                    <th scope="col">Decisão</th>
                    <th scope="col" className="tabela__numero">
                      Aceitas
                    </th>
                    <th scope="col" className="tabela__numero">
                      Rejeitadas
                    </th>
                    <th scope="col">Enviada por</th>
                  </tr>
                </thead>
                <tbody>
                  {r.cargas.map((c) => (
                    <tr key={c.id}>
                      <td>
                        <LinkPainel href={c.href}>
                          nº {c.numero}
                          {" "}<span className="sr-only">de {c.tabela_rotulo.toLowerCase()}</span>
                        </LinkPainel>
                      </td>
                      <td>{c.tabela_rotulo}</td>
                      <td>{dataHora(c.criado_em) || "—"}</td>
                      <td>
                        <SeloTom rotulo={c.resultado_selo.rotulo} tom={c.resultado_selo.tom} />
                      </td>
                      <td>
                        {c.decisao_selo ? (
                          <SeloTom rotulo={c.decisao_selo.rotulo} tom={c.decisao_selo.tom} />
                        ) : (
                          <>
                            <span aria-hidden="true">—</span>
                            <span className="sr-only">sem decisão</span>
                          </>
                        )}
                      </td>
                      <td className="tabela__numero">{c.aceitas.toLocaleString("pt-BR")}</td>
                      <td className="tabela__numero">{c.rejeitadas.toLocaleString("pt-BR")}</td>
                      <td>{c.autor ?? "—"}</td>
                    </tr>
                  ))}
                  {!r.cargas.length ? (
                    <tr>
                      <td colSpan={8}>Nenhuma carga enviada.</td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </div>
          </section>
          <ListaPresumidos presumidos={r.presumidos} />
        </>
      ) : null}
    </div>
  );
}
