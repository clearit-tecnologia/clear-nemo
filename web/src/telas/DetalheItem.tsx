import { useId } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/api";
import type { DetalheItem as Detalhe } from "../api/modelos";
import { CartaoDecisao, ResumoIa, TextoTitulo, TopoItem, resumoIa } from "../componentes/CartaoDecisao";
import { Fonte } from "../componentes/Fonte";
import { LinkPainel } from "../componentes/LinkPainel";
import { Citacao } from "../componentes/Citacao";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { ROTULO_ESTADO_REVISAO, ROTULO_ORIGEM, ROTULO_RELEVANCIA, dataCurta, dataHora, textoPrazo } from "../util/formato";
import { pode, usarSessao } from "../util/sessao";
import { ROTULOS_AUDITORIA, rotuloEtapa } from "../util/rotulos";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { NOTA_FICTICIA, urlFicticia } from "../util/url";
import { FormReclassificar } from "./FormReclassificar";

function Sinalizacao({ s }: { s: NonNullable<Detalhe["sinalizacao"]> }) {
  const prazo = textoPrazo(s.data_referencia, s.tipo_data, s.dias_ate_data);
  return (
    <section className="secao secao--cartao aviso" aria-labelledby="sinal-titulo">
      <h2 id="sinal-titulo">Sinalização de prazo</h2>
      <p>
        {s.regra_texto ?? "Uma regra indicou que este item merece revisão."}
        {s.relevancia_indicada ? ` Relevância indicada: ${ROTULO_RELEVANCIA[s.relevancia_indicada as keyof typeof ROTULO_RELEVANCIA] ?? s.relevancia_indicada}.` : ""}{" "}
        {prazo.texto}.
      </p>
      {s.trecho_data ? <Citacao texto={s.trecho_data} /> : null}
      {s.motivo_descarte ? <p>Motivo do descarte: {s.motivo_descarte}</p> : null}
    </section>
  );
}

function Motivos({ d }: { d: Detalhe }) {
  return (
    <details className="divulgacao divulgacao--cartao">
      <summary>Motivos da relevância ({d.motivos.length})</summary>
      <ol className="lista-motivos">
        {d.motivos.map((m, i) => (
          <li key={`${m.codigo}-${i}`}>
            <p className="lista-motivos__texto">{m.texto}</p>
            <dl className="pares">
              {m.regra ? (
                <div className="pares__auditoria">
                  <dt>{ROTULOS_AUDITORIA.regra}</dt>
                  <dd>
                    <code>{m.regra}</code>
                  </dd>
                </div>
              ) : null}
              {m.detalhe ? (
                <div>
                  <dt>Detalhe</dt>
                  <dd>{m.detalhe}</dd>
                </div>
              ) : null}
              {m.termo ? (
                <div>
                  <dt>Termo encontrado</dt>
                  <dd>{m.termo}</dd>
                </div>
              ) : null}
              {m.data ? (
                <div>
                  <dt>Data</dt>
                  <dd>{dataCurta(m.data)}</dd>
                </div>
              ) : null}
              {m.pagina ? (
                <div>
                  <dt>Página</dt>
                  <dd>{m.pagina}</dd>
                </div>
              ) : null}
            </dl>
            {m.trecho ? <Citacao texto={m.trecho} /> : null}
          </li>
        ))}
      </ol>
    </details>
  );
}

function Classificacao({ d }: { d: Detalhe }) {
  const c = d.classificacao;
  const a = d.avaliacao;
  return (
    <details className="divulgacao divulgacao--cartao">
      <summary>Classificação do documento</summary>
      <dl className="pares">
        <div>
          <dt>Tipo</dt>
          <dd>{[c.tipo, c.tipo_detalhe].filter(Boolean).join(" · ") || "Não identificado"}</dd>
        </div>
        <div>
          <dt>Tributos</dt>
          <dd>{c.tributos.join(", ") || "Nenhum identificado"}</dd>
        </div>
        <div>
          <dt>Temas</dt>
          <dd>{c.temas.join(", ") || "Nenhum identificado"}</dd>
        </div>
        <div>
          <dt>Vigência</dt>
          <dd>{c.vigencia_estado ?? "Não identificada"}</dd>
        </div>
        <div>
          <dt>Classificada em</dt>
          <dd>
            {dataHora(c.criado_em)} ({c.origem ?? "origem não informada"}, versão {c.numero})
          </dd>
        </div>
        <div>
          <dt>Relevância atual</dt>
          <dd>
            {ROTULO_RELEVANCIA[a.relevancia_final]} · {ROTULO_ORIGEM[a.origem] ?? a.origem}
            {a.relevancia_camada !== a.relevancia_final
              ? ` · a ${rotuloEtapa(a.camada)} indicou ${ROTULO_RELEVANCIA[a.relevancia_camada].toLowerCase()}`
              : ""}
            {" "}· em {dataHora(a.avaliado_em)} <span className="nota">(avaliação nº {a.numero})</span>
          </dd>
        </div>
        {a.justificativa ? (
          <div>
            <dt>Justificativa</dt>
            <dd>{a.justificativa}</dd>
          </div>
        ) : null}
      </dl>
      {c.datas.length ? (
        <>
          <p className="bloco__rotulo">Datas encontradas no texto</p>
          <ul className="lista-simples">
            {c.datas.map((dt, i) => (
              <li key={i}>
                {textoPrazo(dt.data, dt.tipo, null).texto}
                {dt.pagina ? ` (página ${dt.pagina})` : ""}
                {dt.trecho ? <Citacao texto={dt.trecho} /> : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </details>
  );
}

function Historico({ d }: { d: Detalhe }) {
  return (
    <details className="divulgacao divulgacao--cartao">
      <summary>Histórico de avaliações ({d.historico.length})</summary>
      <div className="tabela-rolavel" tabIndex={0} role="region" aria-label="Histórico de avaliações">
        <table className="tabela">
          <caption className="sr-only">Versões da avaliação deste item, da mais recente para a mais antiga</caption>
          <thead>
            <tr>
              <th scope="col" className="tabela__numero">Nº</th>
              <th scope="col">Quando</th>
              <th scope="col">Quem</th>
              <th scope="col">Relevância</th>
              <th scope="col">Justificativa</th>
            </tr>
          </thead>
          <tbody>
            {d.historico.map((h) => (
              <tr key={h.numero}>
                <td className="tabela__numero">{h.numero}</td>
                <td>{dataHora(h.criado_em)}</td>
                <td>
                  {h.ator} <span className="nota">({ROTULO_ORIGEM[h.origem] ?? h.origem})</span>
                </td>
                <td>{ROTULO_RELEVANCIA[h.relevancia_final]}</td>
                <td>{h.justificativa ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** CA008-08 (008-T07): versões arquivadas (número, captura, hash e o original) e o diagnóstico vigente. O original
 *  é rota do servidor (link comum): HTML baixa como arquivo, com sandbox, e nunca roda dentro do painel. "Ler o texto"
 *  abre o texto extraído da versão no visualizador da SPA (PRESUMIDO fis-d008-visualizador-texto). */
function Origem({ d }: { d: Detalhe }) {
  const { versoes, diagnostico } = d.origem;
  return (
    <section className="secao secao--cartao" id="versoes" aria-labelledby="versoes-titulo">
      <h2 id="versoes-titulo">Documento guardado e diagnóstico</h2>
      {versoes.length ? (
        <ol className="lista-resumo" aria-label="Versões arquivadas do documento" reversed>
          {versoes.map((v) => (
            <li key={v.versao_id}>
              <strong>Versão {v.numero}</strong> · capturada em <time dateTime={v.capturado_em}>{dataHora(v.capturado_em)}</time>
              <span className="lista-resumo__meta">
                {v.texto_href ? (
                  <>
                    <LinkPainel href={v.texto_href}>
                      Ler o texto <span className="sr-only">(versão {v.numero})</span>
                    </LinkPainel>
                    {" · "}
                  </>
                ) : null}
                <a href={v.href_original}>
                  {v.exibivel ? "Abrir o original arquivado " : "Baixar o original arquivado "}
                  <span className="sr-only">(versão {v.numero})</span>
                </a>
                {" · "}
                {urlFicticia(v.url) ? (
                  <span className="nota">{NOTA_FICTICIA}</span>
                ) : (
                  <LinkPainel href={v.url}>Endereço na fonte</LinkPainel>
                )}
              </span>
              <details className="divulgacao auditoria lista-resumo__auditoria">
                <summary>
                  {ROTULOS_AUDITORIA.titulo} <span className="sr-only">(versão {v.numero})</span>
                </summary>
                <p className="divulgacao__corpo">
                  {ROTULOS_AUDITORIA.impressao}: <code className="hash">{v.sha256}</code>
                </p>
              </details>
            </li>
          ))}
        </ol>
      ) : (
        <p className="estado-vazio__texto">
          Sem documento arquivado: notícias e proposições não têm documento; para os demais, a coleta ainda não guardou o
          arquivo.
        </p>
      )}
      <p>
        <span className="rotulo">Diagnóstico:</span>{" "}
        {diagnostico ? (
          <>
            {diagnostico.estado_revisao ? `${ROTULO_ESTADO_REVISAO[diagnostico.estado_revisao] ?? diagnostico.estado_revisao} · ` : ""}
            <LinkPainel href={diagnostico.href}>Abrir o diagnóstico</LinkPainel>
          </>
        ) : (
          "ainda não há diagnóstico para este item."
        )}
      </p>
    </section>
  );
}

function Abertura({ d, idTitulo }: { d: Detalhe | null; idTitulo: string }) {
  const i = d?.item;
  const idSelo = useId();
  const comManchete = Boolean(i?.manchete?.trim());
  return (
    <div className="abertura abertura--item">
      {i ? <TopoItem item={i} /> : null}
      <h1
        className={`titulo-pagina abertura__titulo${comManchete ? " titulo-item titulo-item--manchete" : ""}`}
        id={idTitulo}
        tabIndex={-1}
        aria-describedby={i && resumoIa(i) ? idSelo : undefined}
      >
        {i ? <TextoTitulo item={i} /> : "Item"}
      </h1>
      {i ? <ResumoIa item={i} idSelo={idSelo} /> : null}
      {i ? (
        <Fonte
          nome={i.fonte_nome}
          orgao={i.fonte_orgao}
          papel={i.papel}
          publicadoEm={i.publicado_em}
          capturadoEm={i.capturado_em}
          url={i.url_fonte}
          urlDocumento={d?.url_documento}
          textoHref={d?.texto_href}
        />
      ) : null}
      {d?.texto_href ? (
        <p className="barra-acoes abertura__acoes">
          <LinkPainel href={d.texto_href} className="botao botao--secundario">
            Ler o texto arquivado
          </LinkPainel>
        </p>
      ) : null}
    </div>
  );
}

export function DetalheItem() {
  const { id = "" } = useParams();
  const sessao = usarSessao();
  const idTitulo = useId();
  const { recurso, recarregar, definir } = usarRecurso((s) => api.item(id, s), `item|${id}`);
  const d = recurso.estado === "ok" ? recurso.dados : null;
  usarTituloDocumento(d ? d.item.titulo : "Item");

  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to="/feed">Voltar às novidades</Link>
      </p>

      <Abertura d={d} idTitulo={idTitulo} />
      {recurso.estado === "carregando" ? <Carregando texto="Carregando o item…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {d ? (
        <>
          <CartaoDecisao item={d.item} variante="detalhe" idTitulo={idTitulo} />
          {d.sinalizacao ? <Sinalizacao s={d.sinalizacao} /> : null}
          <Origem d={d} />
          <section className="secao" aria-labelledby="detalhes-titulo">
            <h2 id="detalhes-titulo">Como o Nemo chegou a isso</h2>
            <div className="pilha-cartoes">
              <Motivos d={d} />
              <Classificacao d={d} />
              <Historico d={d} />
            </div>
          </section>
          {pode(sessao, "reclassificar") ? (
            <FormReclassificar
              key={d.item.item_id}
              itemId={d.item.item_id}
              numeroBase={d.avaliacao.numero}
              relevanciaAtual={d.avaliacao.relevancia_final}
              aoConcluir={(r) => r.item && definir(r.item)}
              aoRecarregar={recarregar}
            />
          ) : null}
        </>
      ) : null}
    </div>
  );
}
