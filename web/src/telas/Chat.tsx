import { useId, useRef, useState, type FormEvent } from "react";
import { api, ErroApi } from "../api/api";
import type { ResultadoPergunta } from "../api/modelos";
import { Citacao } from "../componentes/Citacao";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { dataCurta, dataHora } from "../util/formato";
import { pode, usarSessao } from "../util/sessao";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { urlExterna } from "../util/url";

const MAX = 1000;

const ROTULO_RESULTADO: Record<string, string> = {
  respondida: "Respondida",
  sem_base_limiar: "Sem base suficiente",
  sem_base_oficial: "Sem fonte oficial",
  tabela_svrs: "Consulte a tabela do SVRS",
};

function Resposta({ r, n }: { r: ResultadoPergunta; n: number }) {
  const b = `resposta-${n}`;
  const resp = r.resposta;
  return (
    <article className="cartao cartao--detalhe resposta-chat" aria-labelledby={`${b}-pergunta`}>
      <p className="bloco__rotulo">Você perguntou</p>
      <p className="resposta-chat__pergunta" id={`${b}-pergunta`}>
        <span className="trecho-fonte">{r.pergunta}</span>
      </p>

      <div className="resposta-chat__ia">
        <p className="resposta-chat__rotulo">
          <span className="ponto-ia" aria-hidden="true" />
          Resposta da IA{r.modo_demo ? " (demonstração)" : ""}
          {resp.resultado !== "respondida" ? <span className="etiqueta">{ROTULO_RESULTADO[resp.resultado] ?? resp.resultado}</span> : null}
        </p>
        {resp.mensagens_fixas.map((m, i) => (
          <p key={i} className="mensagem mensagem--aviso">
            {m}
          </p>
        ))}
        {resp.frases.length ? (
          <div className="resposta-chat__texto">
            {resp.frases.map((f, i) => (
              <p key={i}>
                {f.texto}
                {f.citacoes.map((c) => (
                  <a key={c} href={`#${b}-citacao-${c}`} className="ref-citacao" aria-label={`Fonte ${c}`}>
                    [{c}]
                  </a>
                ))}
              </p>
            ))}
          </div>
        ) : null}
        {urlExterna(resp.link_svrs) ? (
          <p>
            <a href={urlExterna(resp.link_svrs) ?? undefined} rel="noopener noreferrer" className="link-externo">
              Abrir a tabela do SVRS<span className="sr-only"> (site externo)</span>
            </a>
          </p>
        ) : null}
        <p className="nota">
          Resposta gerada pela IA a partir das normas coletadas: confira sempre o trecho e a fonte. {r.aviso_independente}
        </p>
      </div>

      {resp.citacoes.length ? (
        <div className="bloco">
          <p className="bloco__rotulo">Fontes citadas</p>
          <ol className="lista-citacoes">
            {resp.citacoes.map((c) => (
              <li key={c.n} id={`${b}-citacao-${c.n}`} tabIndex={-1}>
                <p className="lista-citacoes__titulo">
                  <span className="lista-citacoes__n">[{c.n}]</span>{" "}
                  <LinkPainel href={c.item_href}>
                    <span className="trecho-fonte">{c.titulo}</span>
                  </LinkPainel>
                </p>
                <p className="nota">
                  {[c.fonte_nome, c.pagina ? `página ${c.pagina}` : null, c.capturado_em ? `capturado em ${dataHora(c.capturado_em)}` : null]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                <Citacao texto={c.trecho} />
              </li>
            ))}
          </ol>
        </div>
      ) : null}

      {resp.sinais.length ? (
        <details className="divulgacao">
          <summary>Sinais de mercado (não oficiais)</summary>
          <ul className="lista-simples divulgacao__corpo">
            {resp.sinais.map((s, i) => (
              <li key={i}>
                {urlExterna(s.url) ? (
                  <a href={urlExterna(s.url) ?? undefined} rel="noopener noreferrer" className="link-externo">
                    <span className="trecho-fonte">{s.titulo}</span>
                  </a>
                ) : (
                  <span className="trecho-fonte">{s.titulo}</span>
                )}
                <span className="nota">
                  {[s.fonte_nome, s.publicado_em ? dataCurta(s.publicado_em) : null].filter(Boolean).map((x) => ` · ${x}`)}
                </span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </article>
  );
}

function Historico() {
  const { recurso, recarregar } = usarRecurso((s) => api.historicoChat(1, s), "chat-historico");
  return (
    <section className="secao secao--cartao" aria-labelledby="historico-chat-titulo">
      <h2 id="historico-chat-titulo">Histórico de perguntas</h2>
      <p className="nota">Visível para quem audita o painel. CPF e CNPJ aparecem mascarados.</p>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando o histórico…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {recurso.estado === "ok" ? (
        recurso.dados.linhas.length ? (
          <div className="tabela-rolavel" tabIndex={0} role="region" aria-label="Tabela do histórico de perguntas">
            <table className="tabela">
              <caption className="sr-only">Perguntas feitas ao chatbot, da mais recente para a mais antiga</caption>
              <thead>
                <tr>
                  <th scope="col">Quando</th>
                  <th scope="col">Quem</th>
                  <th scope="col">Pergunta</th>
                  <th scope="col">Resultado</th>
                </tr>
              </thead>
              <tbody>
                {recurso.dados.linhas.map((l, i) => (
                  <tr key={i}>
                    <td>{dataHora(l.criado_em)}</td>
                    <td>
                      {l.ator_nome ?? "—"}
                      {l.perfil ? <span className="nota"> ({l.perfil})</span> : null}
                    </td>
                    <td>
                      <span className="trecho-fonte">{l.pergunta}</span>
                    </td>
                    <td>
                      {ROTULO_RESULTADO[l.resultado] ?? l.resultado}
                      <span className="nota"> · {l.n_citacoes === 1 ? "1 fonte" : `${l.n_citacoes} fontes`}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EstadoVazio>
            <p>Nenhuma pergunta registrada.</p>
          </EstadoVazio>
        )
      ) : null}
    </section>
  );
}

export function Chat() {
  usarTituloDocumento("Chatbot");
  const sessao = usarSessao();
  const b = useId();
  const [pergunta, setPergunta] = useState("");
  const [respostas, setRespostas] = useState<ResultadoPergunta[]>([]);
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);
  const podePerguntar = pode(sessao, "usar_chatbot");

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    const t = pergunta.trim();
    if (!t) {
      setErro("Escreva a pergunta.");
      ref.current?.focus();
      return;
    }
    setErro("");
    setEnviando(true);
    try {
      const r = await api.perguntar(t);
      setRespostas((rs) => [r, ...rs]);
      setPergunta("");
    } catch (x) {
      setErro(x instanceof ErroApi ? (x.campos.pergunta ?? x.message) : "Não foi possível perguntar agora.");
      ref.current?.focus();
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="pagina pagina--leitura">
      <div className="abertura">
        <h1 className="titulo-pagina abertura__titulo" tabIndex={-1}>
          Chatbot
        </h1>
        <p className="pagina__sub">
          Pergunte sobre as normas coletadas. A resposta é da IA e sempre traz os trechos e as fontes; não informe CPF nem
          CNPJ (eles são mascarados).
        </p>
      </div>

      {podePerguntar ? (
        <form className="formulario cartao cartao--detalhe" onSubmit={enviar} noValidate aria-label="Fazer uma pergunta">
          <div className="campo">
            <label htmlFor={`${b}-pergunta`}>Sua pergunta</label>
            <p className="campo__dica" id={`${b}-dica`}>
              Até 1.000 caracteres. Cada pergunta é respondida isoladamente.
            </p>
            <textarea
              id={`${b}-pergunta`}
              ref={ref}
              rows={3}
              maxLength={MAX}
              value={pergunta}
              onChange={(e) => setPergunta(e.target.value)}
              aria-invalid={erro ? true : undefined}
              aria-describedby={`${b}-dica${erro ? ` ${b}-erro` : ""}`}
            />
            {erro ? (
              <p className="campo__erro" id={`${b}-erro`}>
                {erro}
              </p>
            ) : null}
          </div>
          <button type="submit" className="botao botao--primario" disabled={enviando}>
            {enviando ? "Buscando nas normas…" : "Perguntar"}
          </button>
        </form>
      ) : (
        <p className="mensagem mensagem--aviso">O seu perfil não usa o chatbot.</p>
      )}

      <div aria-live="polite" className="sr-only">
        {enviando ? "Buscando nas normas…" : respostas.length ? "Resposta recebida." : ""}
      </div>

      {respostas.length ? (
        <section className="secao" aria-label="Respostas">
          <div className="pilha-cartoes">
            {respostas.map((r, i) => (
              <Resposta key={respostas.length - i} r={r} n={respostas.length - i} />
            ))}
          </div>
        </section>
      ) : null}

      {pode(sessao, "ver_auditoria") ? <Historico /> : null}
    </div>
  );
}
