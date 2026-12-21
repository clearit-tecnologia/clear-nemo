import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/api";
import type { DetalheRevisao, Diagnostico, ResultadoRevisao } from "../api/modelos";
import { Alternador } from "../componentes/Alternador";
import { Citacao } from "../componentes/Citacao";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { FormJustificativa } from "../componentes/FormJustificativa";
import { LinkPainel } from "../componentes/LinkPainel";
import { Pilula, SeloPresumido, SeloRelevancia } from "../componentes/Selos";
import { Versoes } from "../componentes/Versoes";
import { ROTULO_ESFORCO, ROTULO_ESTADO_REVISAO, ROTULO_NIVEL, dataCurta, dataHora } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { NOTA_FICTICIA, urlExterna, urlFicticia } from "../util/url";
import { usarRecurso } from "../util/usarRecurso";
import { FormAjustarRevisao } from "./FormAjustarRevisao";
import { NIVEL_ESTADO_REVISAO } from "./Revisao";

const ROTULO_DECISAO: Record<string, string> = { aprovado: "Aprovado", ajustado: "Ajustado", descartado: "Descartado" };

function Prioridade({ d }: { d: Diagnostico }) {
  const p = d.prioridade;
  return (
    <div className="bloco">
      <p className="bloco__rotulo">Prioridade</p>
      <ul className="contagens" aria-label="Prioridade">
        <li className="chip">
          <strong>{ROTULO_NIVEL[p.nivel] ?? p.nivel}</strong> prioridade
        </li>
        <li className="chip">
          urgência <strong>{(ROTULO_NIVEL[p.urgencia] ?? p.urgencia).toLowerCase()}</strong>
        </li>
        <li className="chip">
          esforço <strong>{(ROTULO_ESFORCO[p.esforco] ?? p.esforco).toLowerCase()}</strong>
        </li>
      </ul>
      <p className="nota">
        {p.justificativa} <SeloPresumido id={p.presumido_id} />
      </p>
    </div>
  );
}

function Conteudo({ d }: { d: Diagnostico }) {
  return (
    <>
      <div className="bloco bloco--porque">
        <p className="bloco__rotulo">Como afeta a ClearIT</p>
        <p className="razao-principal">{d.como_afeta}</p>
        <p className="nota">
          {d.efeito_rotulo} · confiança {Math.round(d.confianca * 100)}%{d.baixa_confianca ? " (baixa)" : ""}
          {d.vigencia_pendente ? " · vigência ainda não identificada" : ""}
        </p>
        {d.pendencias_avaliacao.length ? (
          <ul className="razoes">
            {d.pendencias_avaliacao.map((x, i) => (
              <li key={i}>{x}</li>
            ))}
          </ul>
        ) : null}
      </div>
      <Prioridade d={d} />
      {d.acoes.length ? (
        <div className="bloco">
          <p className="bloco__rotulo">Ações sugeridas</p>
          <ol className="lista-simples">
            {d.acoes.map((a) => (
              <li key={a.indice}>
                {a.acao}
                <span className="nota">
                  {" "}
                  · {a.area_rotulo} · esforço {(ROTULO_ESFORCO[a.esforco] ?? a.esforco).toLowerCase()}
                  {a.prazo_data ? ` · prazo ${dataCurta(a.prazo_data)}` : ""}
                  {a.prazo_esgotado ? " · prazo esgotado" : ""}
                </span>
              </li>
            ))}
          </ol>
        </div>
      ) : null}
      {d.contornos.length ? (
        <div className="bloco">
          <p className="bloco__rotulo">Como contornar</p>
          <ul className="lista-simples">
            {d.contornos.map((c, i) => (
              <li key={i}>
                {c.alternativa}
                <span className="nota"> · riscos: {c.riscos}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {d.juridico.requer ? (
        <div className="bloco mensagem mensagem--aviso">
          <p className="bloco__rotulo">Requer o jurídico</p>
          <p>
            Destino: {d.juridico.destino} <SeloPresumido id={d.juridico.destino_presumido_id} />
          </p>
          {d.juridico.motivos.length ? <p>Motivos: {d.juridico.motivos.join("; ")}</p> : null}
          {d.juridico.termos.length ? <p>Termos: {d.juridico.termos.join(", ")}</p> : null}
        </div>
      ) : null}
      {d.fundamentos.length ? (
        <div className="bloco">
          <p className="bloco__rotulo">Fundamentos (trechos da fonte)</p>
          <ul className="lista-trechos">
            {d.fundamentos.map((f) => (
              <li key={f.ordem}>
                <Citacao texto={f.trecho} />
                <p className="nota">
                  {[f.fonte_nome, f.pagina ? `página ${f.pagina}` : null, f.capturado_em ? `capturado em ${dataHora(f.capturado_em)}` : null]
                    .filter(Boolean)
                    .join(" · ")}
                  <LinkOriginal url={f.url} />
                </p>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {d.briefing ? (
        <details className="divulgacao">
          <summary>Briefing para o fornecedor do sistema</summary>
          <div className="divulgacao__corpo">
            <p>{d.briefing.o_que_mudou}</p>
            <dl className="pares">
              <div>
                <dt>Homologação</dt>
                <dd>{d.briefing.homologacao ? dataCurta(d.briefing.homologacao) : "Não informado na NT"}</dd>
              </div>
              <div>
                <dt>Produção</dt>
                <dd>{d.briefing.producao ? dataCurta(d.briefing.producao) : "Não informado na NT"}</dd>
              </div>
            </dl>
            {d.briefing.campos_afetados.length ? (
              <ul className="lista-simples">
                {d.briefing.campos_afetados.map((c) => (
                  <li key={c.chave}>
                    <code>{c.chave}</code> · {c.operacao}
                    {c.antes || c.depois ? ` (${c.antes ?? "—"} → ${c.depois ?? "—"})` : ""}
                  </li>
                ))}
              </ul>
            ) : null}
            <Citacao texto={d.briefing.texto_pronto} />
          </div>
        </details>
      ) : null}
    </>
  );
}

export function RevisaoDetalhe() {
  const { id = "" } = useParams();
  const { recurso, recarregar, definir } = usarRecurso((s) => api.revisaoDetalhe(id, s), `revisao|${id}`);
  const [mensagem, setMensagem] = useState("");
  const r = recurso.estado === "ok" ? recurso.dados : null;
  usarTituloDocumento(r ? r.diag.item_titulo : "Diagnóstico");
  const idTitulo = "revisao-titulo";

  function concluir(x: ResultadoRevisao) {
    setMensagem(x.mensagem);
    definir(x.revisao);
  }

  const decisoes = (rv: DetalheRevisao) => [
    {
      chave: "aprovar",
      rotulo: "Aprovar",
      conteudo: (
        <FormJustificativa
          titulo="Aprovar o diagnóstico"
          nota="Aprovado, o diagnóstico libera a geração do plano de ação."
          rotuloBotao="Aprovar"
          dica="Diga o que você conferiu."
          enviar={(justificativa) => api.aprovar(rv.diag.id, { justificativa, numero_base: rv.numero_base })}
          aoConcluir={concluir}
          aoRecarregar={recarregar}
          textoConflito="O diagnóstico mudou desde que você o abriu. Recarregue antes de decidir."
          rotuloRecarregar="Recarregar o diagnóstico"
        />
      ),
    },
    {
      chave: "ajustar",
      rotulo: "Ajustar",
      conteudo: <FormAjustarRevisao revisao={rv} aoConcluir={concluir} aoRecarregar={recarregar} />,
    },
    {
      chave: "descartar",
      rotulo: "Descartar",
      conteudo: (
        <FormJustificativa
          titulo="Descartar o diagnóstico"
          nota="O descarte fica registrado; o item continua nas novidades."
          rotuloBotao="Descartar"
          dica="Diga por que o diagnóstico não se aplica."
          enviar={(justificativa) => api.descartar(rv.diag.id, { justificativa, numero_base: rv.numero_base })}
          aoConcluir={concluir}
          aoRecarregar={recarregar}
          textoConflito="O diagnóstico mudou desde que você o abriu. Recarregue antes de decidir."
          rotuloRecarregar="Recarregar o diagnóstico"
        />
      ),
    },
  ];

  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to="/revisao">Voltar à revisão fiscal</Link>
      </p>
      <div className="abertura">
        {r ? (
          <p className="cartao__topo">
            {r.diag.relevancia === "alta" || r.diag.relevancia === "media" || r.diag.relevancia === "baixa" ? (
              <SeloRelevancia valor={r.diag.relevancia} />
            ) : null}
            <Pilula
              nivel={NIVEL_ESTADO_REVISAO[r.diag.estado_revisao] ?? "nao_se_aplica"}
              prefixo="Estado"
              rotulo={ROTULO_ESTADO_REVISAO[r.diag.estado_revisao] ?? r.diag.estado_revisao}
            />
            {r.diag.versao.demo ? <span className="etiqueta">Demonstração</span> : null}
          </p>
        ) : null}
        <h1 className="titulo-pagina abertura__titulo" id={idTitulo} tabIndex={-1}>
          {r ? <span className="trecho-fonte">{r.diag.item_titulo}</span> : "Diagnóstico"}
        </h1>
        {r ? (
          <p className="nota">
            Versão {r.diag.versao.numero} · {dataHora(r.diag.versao.criado_em)} ·{" "}
            <LinkPainel href={`/itens/${r.diag.item_id}`}>Ver o item</LinkPainel>
          </p>
        ) : null}
      </div>

      <div aria-live="polite">{mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}</div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando o diagnóstico…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {r ? (
        <>
          {r.aguardando_juridico ? (
            <p className="mensagem mensagem--aviso">
              Aguardando o jurídico: a decisão sobre este diagnóstico depende do parecer do jurídico.
            </p>
          ) : null}
          <article className="cartao cartao--detalhe" aria-labelledby={idTitulo}>
            {r.razoes.length ? (
              <div className="bloco bloco--porque">
                <p className="bloco__rotulo">Por que revisar</p>
                <p className="razao-principal">{r.razoes[0]}</p>
                {r.razoes.length > 1 ? (
                  <ul className="razoes">
                    {r.razoes.slice(1).map((x, i) => (
                      <li key={i}>{x}</li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}
            {r.destaques.length ? (
              <ul className="contagens" aria-label="Destaques">
                {r.destaques.map((x) => (
                  <li key={x.codigo} className={`etiqueta etiqueta--${x.codigo}`}>
                    {x.texto}
                  </li>
                ))}
              </ul>
            ) : null}
            <Conteudo d={r.diag} />
            {r.decisao ? (
              <div className="bloco">
                <p className="bloco__rotulo">Decisão</p>
                <p>
                  <strong>{ROTULO_DECISAO[r.decisao.decisao] ?? r.decisao.decisao}</strong> por {r.decisao.ator} em{" "}
                  {dataHora(r.decisao.decidido_em)}.
                </p>
                <p className="nota">{r.decisao.justificativa}</p>
              </div>
            ) : null}
            {r.pode_decidir ? <Alternador opcoes={decisoes(r)} descritoPor={idTitulo} rotulo="Sua decisão" nivelRotulo={2} /> : null}
            {r.pode_gerar ? (
              <div className="bloco o-que-fazer">
                <p className="bloco__rotulo">Próximo passo</p>
                <div className="o-que-fazer__acoes">
                  <Link to={`/revisao/${encodeURIComponent(r.diag.id)}/gerar-acoes`} className="botao botao--primario">
                    Gerar o plano de ação
                  </Link>
                </div>
              </div>
            ) : null}
          </article>
          <div className="secao pilha-cartoes">
            <Versoes versoes={r.versoes} titulo="Versões do diagnóstico" />
          </div>
        </>
      ) : null}
    </div>
  );
}

/** Link do original de um fundamento: só site externo http(s); outro valor não vira link. */
function LinkOriginal({ url }: { url: string | null | undefined }) {
  const href = urlExterna(url, true);
  if (!href) return null;
  if (urlFicticia(href)) return <span className="nota">{` · ${NOTA_FICTICIA}`}</span>;
  return (
    <>
      {" · "}
      <a href={href} rel="noopener noreferrer" className="link-externo">
        Abrir o original<span className="sr-only"> (site da fonte)</span>
      </a>
    </>
  );
}
