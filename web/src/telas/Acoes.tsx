import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ErroApi } from "../api/api";
import type { LadoSugestao, LinhaAcao, Relevancia, ResultadoAcao, SugestaoOrdem } from "../api/modelos";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { Filtros } from "../componentes/Filtros";
import { LinkPainel } from "../componentes/LinkPainel";
import { Pilula, SeloPresumido } from "../componentes/Selos";
import { ROTULO_ESFORCO, ROTULO_SITUACAO_PRAZO, ROTULO_STATUS_ACAO, dataCurta, dataHora, plural } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

export const NIVEL_STATUS_ACAO: Record<string, Relevancia> = {
  a_fazer: "nao_se_aplica",
  em_andamento: "media",
  concluida: "baixa",
  cancelada: "nao_se_aplica",
};

const NIVEL_SITUACAO: Record<string, Relevancia> = { atrasada: "alta", escalar: "alta", vence_hoje: "alta", lembrete_d3: "media" };

/** Status, situação do prazo e marcas de uma ação (lista, sugestão e detalhe). */
export function TopoAcao({ a }: { a: LinhaAcao | LadoSugestao }) {
  const sit = a.situacao_prazo;
  return (
    <p className="cartao__topo">
      <Pilula nivel={NIVEL_STATUS_ACAO[a.status] ?? "nao_se_aplica"} prefixo="Status" rotulo={ROTULO_STATUS_ACAO[a.status] ?? a.status} />
      {sit && NIVEL_SITUACAO[sit] ? (
        <Pilula nivel={NIVEL_SITUACAO[sit]!} prefixo="Prazo" rotulo={ROTULO_SITUACAO_PRAZO[sit] ?? sit} />
      ) : null}
      <span className="prazo">Prazo {dataCurta(a.prazo)}</span>
      {a.comece_por_aqui ? <span className="etiqueta etiqueta--destaque">Comece por aqui</span> : null}
      {a.exige_anexo ? <span className="etiqueta">Exige evidência</span> : null}
      {a.destaque ? <span className="etiqueta etiqueta--alerta">{a.destaque}</span> : null}
    </p>
  );
}

function Meta({ a }: { a: LinhaAcao | LadoSugestao }) {
  return (
    <p className="nota">
      {a.executor} executa · acompanha {a.acompanhante} · esforço {(ROTULO_ESFORCO[a.esforco] ?? a.esforco).toLowerCase()} ·{" "}
      {a.origem_rotulo}
      {a.qtd_evidencias ? ` · ${plural(a.qtd_evidencias, "evidência", "evidências")}` : ""}
    </p>
  );
}

function CartaoAcao({ a }: { a: LinhaAcao }) {
  const id = `acao-${a.id}`;
  return (
    <article className={`cartao ${a.status === "concluida" || a.status === "cancelada" ? "cartao--compacta" : "cartao--lista"}`} aria-labelledby={id}>
      <div className="cartao-acao">
        {a.posicao ? (
          <span className="posicao" aria-label={`${a.posicao}ª na ordem da regra`}>
            {a.posicao}º
          </span>
        ) : null}
        <div className="cartao-acao__corpo">
          <TopoAcao a={a} />
          <h3 className="cartao__titulo" id={id}>
            <Link to={`/acoes/${encodeURIComponent(a.id)}`}>{a.descricao}</Link>
          </h3>
          {a.motivo ? <p className="razao-principal">{a.motivo}</p> : null}
          <Meta a={a} />
          <p className="cartao__rodape">
            <LinkPainel href={a.item_href} className="link-discreto" aria-describedby={id}>
              Ver o item
            </LinkPainel>
            <LinkPainel href={a.diagnostico_href} className="link-discreto" aria-describedby={id}>
              Ver o diagnóstico
            </LinkPainel>
          </p>
        </div>
      </div>
    </article>
  );
}

function Lado({
  titulo,
  a,
  escolha,
  podeGerir,
  aoComecar,
}: {
  titulo: string;
  a: LadoSugestao;
  escolha: "regra" | "ia";
  podeGerir: boolean;
  aoComecar: (a: LadoSugestao, escolha: "regra" | "ia") => void;
}) {
  const id = `lado-${escolha}`;
  return (
    <article className={`cartao cartao--compacta lado lado--${escolha}`} aria-labelledby={id}>
      <p className="bloco__rotulo">{titulo}</p>
      <TopoAcao a={a} />
      <h3 className="cartao__titulo" id={id}>
        <Link to={`/acoes/${encodeURIComponent(a.id)}`}>{a.descricao}</Link>
      </h3>
      {a.motivo ? <p className="nota">{a.motivo}</p> : null}
      <Meta a={a} />
      {podeGerir && a.status === "a_fazer" ? (
        <button type="button" className="botao botao--secundario" aria-describedby={id} onClick={() => aoComecar(a, escolha)}>
          Começar por esta
        </button>
      ) : null}
    </article>
  );
}

function Sugestao({ s, podeGerir, aoComecar }: { s: SugestaoOrdem; podeGerir: boolean; aoComecar: (a: LadoSugestao, e: "regra" | "ia") => void }) {
  return (
    <section className="sugestao-ordem" aria-labelledby="sugestao-titulo">
      <h2 id="sugestao-titulo" className="sugestao-ordem__titulo">
        <span className="ponto-ia" aria-hidden="true" />
        Sugestão da IA sobre por onde começar
        {s.demo ? <span className="sugestao-ia__demo"> (demonstração)</span> : null}
      </h2>
      <p>{s.justificativa}</p>
      <p className="nota">É uma recomendação: a lista abaixo segue a ordem da regra e não muda. Quem decide é o time fiscal.</p>
      {s.diverge && s.por_prazo && s.por_esforco ? (
        <div className="lado-a-lado">
          <Lado titulo="Pela regra (prazo)" a={s.por_prazo} escolha="regra" podeGerir={podeGerir} aoComecar={aoComecar} />
          <Lado titulo="Pela IA (esforço e dependências)" a={s.por_esforco} escolha="ia" podeGerir={podeGerir} aoComecar={aoComecar} />
        </div>
      ) : null}
      {s.ordem_ia.length ? (
        <details className="divulgacao">
          <summary>Ordem completa sugerida pela IA</summary>
          <ol className="lista-simples divulgacao__corpo">
            {s.ordem_ia.map((o, i) => (
              <li key={i}>{o.descricao}</li>
            ))}
          </ol>
        </details>
      ) : null}
      <p className="nota">Gerada em {dataHora(s.gerada_em)}.</p>
    </section>
  );
}

export function Acoes() {
  usarTituloDocumento("Plano de ação");
  const [params, setParams] = useSearchParams();
  const estado = params.get("estado") ?? "";
  const acompanhante = params.get("acompanhante") ?? "";
  const { recurso, recarregar } = usarRecurso((s) => api.acoes({ estado, acompanhante }, s), `acoes|${estado}|${acompanhante}`);
  const [mensagem, setMensagem] = useState("");
  const [erro, setErro] = useState("");
  const l = recurso.estado === "ok" ? recurso.dados : null;

  async function comecar(a: LadoSugestao, escolha: "regra" | "ia") {
    setMensagem("");
    setErro("");
    try {
      const r: ResultadoAcao = await api.mudarStatus(a.id, { status: "em_andamento", escolha, justificativa: null, numero_base: a.numero_base });
      setMensagem(r.mensagem);
      recarregar();
    } catch (x) {
      setErro(
        x instanceof ErroApi && x.status === 409
          ? "A ação mudou desde que você abriu a lista. Recarregue e tente de novo."
          : x instanceof ErroApi
            ? x.message
            : "Não foi possível iniciar a ação agora.",
      );
    }
  }

  return (
    <div className="pagina pagina--leitura">
      <div className="abertura">
        <h1 className="titulo-pagina abertura__titulo" tabIndex={-1}>
          Plano de ação
        </h1>
        <p className="pagina__sub">As ações na ordem da regra: atrasadas primeiro, depois prazo e esforço.</p>
      </div>

      <div aria-live="polite">{mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}</div>
      {erro ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>{erro}</p>
          <button type="button" className="botao botao--secundario" onClick={recarregar}>
            Recarregar a lista
          </button>
        </div>
      ) : null}

      <Filtros
        rotulo="Filtrar as ações"
        campos={[
          { nome: "estado", rotulo: "Estado", opcoes: l?.estados ?? [], vazio: "Todas" },
          { nome: "acompanhante", rotulo: "Acompanhante", opcoes: (l?.acompanhantes ?? []).map((a) => ({ valor: a, rotulo: a })), vazio: "Todos" },
        ]}
        valores={{ estado, acompanhante }}
        aoAplicar={(v) => setParams(Object.fromEntries(Object.entries(v).filter(([, x]) => x)))}
        hrefLimpar="/acoes"
      />

      {recurso.estado === "carregando" ? <Carregando texto="Carregando o plano de ação…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {l ? (
        <>
          {l.sugestao_ia ? <Sugestao s={l.sugestao_ia} podeGerir={l.pode_gerir} aoComecar={comecar} /> : null}
          <section className="secao" aria-labelledby="lista-acoes-titulo">
            <h2 id="lista-acoes-titulo">Ações ({l.acoes.length})</h2>
            {l.acoes.length ? (
              <ol className="lista-cartoes">
                {l.acoes.map((a) => (
                  <li key={a.id}>
                    <CartaoAcao a={a} />
                  </li>
                ))}
              </ol>
            ) : (
              <EstadoVazio>
                <p>Nenhuma ação com esses filtros.</p>
              </EstadoVazio>
            )}
          </section>
          {l.presumidos.length ? (
            <aside className="presumidos" aria-label="Valores presumidos">
              <ul>
                {l.presumidos.map((x) => (
                  <li key={x.id}>
                    <SeloPresumido id={x.id} /> {x.descricao}
                  </li>
                ))}
              </ul>
            </aside>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
