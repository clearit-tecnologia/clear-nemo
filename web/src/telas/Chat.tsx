import { CabecalhoPagina } from "../componentes/CabecalhoPagina";
import { NOMES_TELA, ROTULOS_AUDITORIA } from "../util/rotulos";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ErroApi, type EventoFluxo, type EventoTerminal } from "../api/api";
import type {
  CitacaoChat,
  ErroChat,
  EscopoHistoricoChat,
  EstadoChat,
  EventoCancelada,
  EventoSubstituir,
  FonteHistoricoChat,
  FraseChat,
  LinhaHistoricoChat,
  MascarasPergunta,
  ResultadoPergunta,
} from "../api/modelos";
import { Citacao } from "../componentes/Citacao";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { dataHora, plural } from "../util/formato";
import { pode, usarSessao } from "../util/sessao";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { NOTA_FICTICIA, urlExterna, urlFicticia } from "../util/url";

const MAX = 1000;

/** Resultados de uma resposta nova (D007-02: fontes complementares fora; não existe mais "sem base oficial"). */
const ROTULO_RESULTADO: Record<string, string> = {
  respondida: "Respondida",
  sem_base_limiar: "Sem base suficiente",
  sem_base_modelo: "Sem base para responder",
  substituida_citacao: "Substituída: citação não conferida",
  substituida_calculo: "Substituída: pedido de cálculo",
  tabela_svrs: "Consulte a tabela do SVRS",
  erro: "Erro ao responder",
  cancelada: "Cancelada",
};

/** O histórico guarda 5 anos: inclui o resultado da demo de 01/12, que não é mais produzido. */
const ROTULO_RESULTADO_HISTORICO: Record<string, string> = {
  ...ROTULO_RESULTADO,
  sem_base_oficial: "Sem fonte oficial (registro antigo)",
  recusada_fila_cheia: "Recusada: fila cheia",
  recusada_em_andamento: "Recusada: já havia pergunta em andamento",
};

const MASCARAS: ReadonlyArray<[keyof MascarasPergunta, string, string]> = [
  ["cpf", "CPF", "CPFs"],
  ["cnpj", "CNPJ", "CNPJs"],
  ["cliente_publico", "nome de cliente do setor público", "nomes de clientes do setor público"],
  ["cliente_privado", "nome de cliente do setor privado", "nomes de clientes do setor privado"],
  ["fornecedor", "nome de fornecedor", "nomes de fornecedores"],
];

/** "1 CPF e 1 nome de cliente do setor público" (vazio quando nada foi mascarado). */
function textoMascaras(m: MascarasPergunta | null | undefined): string {
  if (!m) return "";
  const partes = MASCARAS.filter(([k]) => (m[k] ?? 0) > 0).map(([k, um, varios]) => plural(m[k], um, varios));
  if (partes.length <= 1) return partes[0] ?? "";
  return `${partes.slice(0, -1).join(", ")} e ${partes[partes.length - 1]}`;
}

type FonteComum = Pick<
  CitacaoChat,
  "origem" | "fonte_nome" | "titulo" | "item_href" | "versao_numero" | "versao_hash" | "versao_href" | "capturado_em" | "pagina" | "rotulo"
> & {
  vigente?: boolean;
  /** Visualizador do texto extraído (`/itens/{id}/texto?versao=…`). Opcional: o back ainda pode não mandar. */
  texto_href?: string | null;
};

/** Título e dados da fonte: versão, hash curto e original arquivado (norma) ou rótulo da aprovação (diagnóstico). */
function DadosFonte({ f, n }: { f: FonteComum; n: number }) {
  return (
    <>
      <p className="lista-citacoes__titulo">
        <span className="lista-citacoes__n">[{n}]</span>{" "}
        <LinkPainel href={f.item_href}>
          <span className="trecho-fonte">{f.titulo}</span>
        </LinkPainel>
      </p>
      {f.origem === "diagnostico" ? (
        <p className="nota">
          <span className="etiqueta etiqueta--destaque">{f.rotulo ?? "Diagnóstico aprovado"}</span> Diagnóstico da equipe, não é
          o texto da norma.
        </p>
      ) : (
        <p className="nota">
          {[
            f.fonte_nome,
            f.versao_numero != null ? `versão ${f.versao_numero}${f.vigente ? " (vigente)" : ""}` : null,
            f.pagina ? `página ${f.pagina}` : null,
            f.capturado_em ? `capturado em ${dataHora(f.capturado_em)}` : null,
          ]
            .filter(Boolean)
            .join(" · ")}
          {f.versao_href ? (
            <>
              {" · "}
              <LinkPainel href={f.versao_href}>
                Abrir o original arquivado <span className="sr-only">da fonte {n}</span>
              </LinkPainel>
            </>
          ) : null}
          {f.texto_href ? (
            <>
              {" · "}
              <LinkPainel href={f.texto_href}>
                Ler o texto <span className="sr-only">da fonte {n}</span>
              </LinkPainel>
            </>
          ) : null}
        </p>
      )}
      {f.versao_hash ? (
        <details className="divulgacao auditoria">
          <summary>
            {ROTULOS_AUDITORIA.titulo} <span className="sr-only">da fonte {n}</span>
          </summary>
          <p className="divulgacao__corpo">
            {ROTULOS_AUDITORIA.impressao}: <code>{f.versao_hash}</code>
          </p>
        </details>
      ) : null}
    </>
  );
}

type Frase = ResultadoPergunta["resposta"]["frases"][number];

function Frases({ frases, ancora }: { frases: ReadonlyArray<Frase | FraseChat>; ancora: (n: number) => string }) {
  if (!frases.length) return null;
  return (
    <div className="resposta-chat__texto">
      {frases.map((f, i) => (
        <p key={i}>
          {f.texto}
          {f.citacoes.map((c) => (
            <a key={c} href={`#${ancora(c)}`} className="ref-citacao" aria-label={`Fonte ${c}`}>
              [{c}]
            </a>
          ))}
        </p>
      ))}
    </div>
  );
}

function LinkSvrs({ href }: { href: string | null }) {
  const url = urlExterna(href);
  if (!url) return null;
  if (urlFicticia(url)) return <p className="nota">{NOTA_FICTICIA}</p>;
  return (
    <p>
      <a href={url} rel="noopener noreferrer" className="link-externo">
        Abrir a tabela do SVRS<span className="sr-only"> (site externo)</span>
      </a>
    </p>
  );
}

function Resposta({ r, n, base }: { r: ResultadoPergunta; n: number; base?: string }) {
  const b = base ?? `resposta-${n}`;
  const resp = r.resposta;
  const mascarado = textoMascaras(r.mascaras);
  return (
    <article className="cartao cartao--detalhe resposta-chat" aria-labelledby={`${b}-pergunta`} id={b} tabIndex={-1}>
      <p className="bloco__rotulo">Você perguntou</p>
      <p className="resposta-chat__pergunta" id={`${b}-pergunta`}>
        <span className="trecho-fonte">{r.pergunta}</span>
      </p>
      {mascarado ? (
        <p className="nota">Mascarado na sua pergunta antes da busca e do registro: {mascarado}. O valor original não foi guardado.</p>
      ) : null}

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
        <Frases frases={resp.frases} ancora={(c) => `${b}-citacao-${c}`} />
        <LinkSvrs href={resp.link_svrs} />
        <p className="nota">
          Resposta gerada pela IA só com a versão vigente das normas oficiais coletadas e com diagnósticos aprovados: confira
          sempre o trecho e a fonte. {r.aviso_independente}
        </p>
      </div>

      {resp.citacoes.length ? (
        <div className="bloco">
          <p className="bloco__rotulo">Fontes citadas</p>
          <ol className="lista-citacoes">
            {resp.citacoes.map((c) => (
              <li key={c.n} id={`${b}-citacao-${c.n}`} tabIndex={-1}>
                <DadosFonte f={c} n={c.n} />
                <Citacao texto={c.trecho} />
              </li>
            ))}
          </ol>
        </div>
      ) : null}
    </article>
  );
}

function FontesHistorico({ fontes, base }: { fontes: FonteHistoricoChat[]; base: string }) {
  if (!fontes.length) return <p className="nota">Nenhum documento consultado.</p>;
  return (
    <>
      <p className="bloco__rotulo">Documentos consultados</p>
      <ol className="lista-citacoes">
        {fontes.map((f) => (
          <li key={f.n} id={`${base}-fonte-${f.n}`} tabIndex={-1}>
            <DadosFonte f={f} n={f.n} />
            <p className="nota">
              <span className="etiqueta">{f.citado ? "Citado na resposta" : "Consultado, não citado"}</span>
            </p>
          </li>
        ))}
      </ol>
    </>
  );
}

function LinhaHistorico({ l, global }: { l: LinhaHistoricoChat; global: boolean }) {
  const base = `historico-${l.id}`;
  const versoes = [
    l.modelo ? `modelo ${l.modelo}` : null,
    l.prompt_versao != null ? `instruções v${l.prompt_versao}` : null,
    `${ROTULOS_AUDITORIA.configuracao.toLowerCase()} ${l.config_sha256.slice(0, 12)}`,
  ].filter(Boolean);
  return (
    <li className="cartao cartao--detalhe">
      <article aria-labelledby={`${base}-pergunta`}>
        <p className="nota">
          <time dateTime={l.criado_em}>{dataHora(l.criado_em)}</time>
          {global ? ` · ${l.ator_nome ?? "—"}${l.perfil ? ` (${l.perfil})` : ""}` : null}
          {` · ${ROTULO_RESULTADO_HISTORICO[l.resultado] ?? l.resultado} · ${plural(l.n_citacoes, "fonte citada", "fontes citadas")}`}
        </p>
        <p className="resposta-chat__pergunta" id={`${base}-pergunta`}>
          <span className="trecho-fonte">{l.pergunta}</span>
        </p>
        <details className="divulgacao">
          <summary>
            Resposta e fontes <span className="divulgacao__conta">({l.fontes.length})</span>
          </summary>
          <div className="divulgacao__corpo">
            {l.mensagens_fixas.map((m, i) => (
              <p key={i} className="mensagem mensagem--aviso">
                {m}
              </p>
            ))}
            <Frases frases={l.frases} ancora={(c) => `${base}-fonte-${c}`} />
            <LinkSvrs href={l.link_svrs} />
            <FontesHistorico fontes={l.fontes} base={base} />
            <details className="divulgacao auditoria">
              <summary>{ROTULOS_AUDITORIA.titulo}</summary>
              <p className="divulgacao__corpo">Versões usadas: {versoes.join(" · ")}</p>
            </details>
          </div>
        </details>
      </article>
    </li>
  );
}

function Historico({
  podeGlobal,
  atualizacao,
  escopoInicial = "proprio",
  paginaInicial = 1,
  abrir = false,
}: {
  podeGlobal: boolean;
  atualizacao: number;
  escopoInicial?: EscopoHistoricoChat;
  paginaInicial?: number;
  /** `?historico=1`: leva o foco (e a rolagem) ao histórico ao abrir a tela. */
  abrir?: boolean;
}) {
  const idGrupo = useId();
  const [escopo, setEscopo] = useState<EscopoHistoricoChat>(escopoInicial);
  const [pagina, setPagina] = useState(paginaInicial);
  const titulo = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    setEscopo(escopoInicial);
    setPagina(paginaInicial);
  }, [escopoInicial, paginaInicial]);

  useEffect(() => {
    if (!abrir) return;
    titulo.current?.scrollIntoView?.({ block: "start" });
    titulo.current?.focus();
  }, [abrir]);
  const global = podeGlobal && escopo === "global";
  const { recurso, recarregar } = usarRecurso(
    (s) => api.historicoChat(pagina, global ? "global" : "proprio", s),
    `chat-historico-${global ? "global" : "proprio"}-${pagina}-${atualizacao}`,
  );

  function trocar(e: EscopoHistoricoChat) {
    setEscopo(e);
    setPagina(1);
  }

  return (
    <section className="secao secao--cartao" aria-labelledby="historico-chat-titulo">
      <h2 id="historico-chat-titulo" ref={titulo} tabIndex={-1}>
        Histórico de perguntas
      </h2>
      <p className="nota">
        Cada pessoa vê as próprias perguntas
        {podeGlobal ? "; como administradora, você também pode ver o histórico global, para auditoria" : ""}. As perguntas
        ficam guardadas por 5 anos, já mascaradas.
      </p>
      {podeGlobal ? (
        <div className="grupo-botoes" role="group" aria-labelledby={idGrupo}>
          <span id={idGrupo} className="sr-only">
            Qual histórico mostrar
          </span>
          <button type="button" className="botao botao--secundario" aria-pressed={!global} onClick={() => trocar("proprio")}>
            Meu histórico
          </button>
          <button type="button" className="botao botao--secundario" aria-pressed={global} onClick={() => trocar("global")}>
            Histórico global
          </button>
        </div>
      ) : null}
      {recurso.estado === "carregando" ? <Carregando texto="Carregando o histórico…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {recurso.estado === "ok" ? (
        recurso.dados.linhas.length ? (
          <>
            <ol className="pilha-cartoes" aria-label={global ? "Perguntas de todas as pessoas" : "Minhas perguntas"}>
              {recurso.dados.linhas.map((l) => (
                <LinhaHistorico key={l.id} l={l} global={recurso.dados.escopo === "global"} />
              ))}
            </ol>
            {pagina > 1 || recurso.dados.tem_proxima ? (
              <nav className="paginacao" aria-label="Páginas do histórico">
                {pagina > 1 ? (
                  <button type="button" className="botao botao--secundario" onClick={() => setPagina((p) => Math.max(1, p - 1))}>
                    Página anterior
                  </button>
                ) : (
                  <span className="paginacao__vazio" aria-hidden="true" />
                )}
                <span className="paginacao__atual">Página {recurso.dados.pagina}</span>
                {recurso.dados.tem_proxima ? (
                  <button type="button" className="botao botao--secundario" onClick={() => setPagina((p) => p + 1)}>
                    Próxima página
                  </button>
                ) : (
                  <span className="paginacao__vazio" aria-hidden="true" />
                )}
              </nav>
            ) : null}
          </>
        ) : (
          <EstadoVazio>
            <p>{global ? "Nenhuma pergunta registrada." : "Você ainda não fez perguntas."}</p>
          </EstadoVazio>
        )
      ) : null}
    </section>
  );
}

const INDISPONIVEL = "As perguntas ao Nemo estão indisponíveis no momento. Nada foi gravado; tente novamente em instantes.";
/** Acompanhar a pergunta em andamento (aberta em outra aba ou recusada por `pergunta_em_andamento`). */
const INTERVALO_ACOMPANHAR_MS = 3000;

/** Fases da pergunta atual. Ativas: enviando → recebida → fila → buscando → gerando (→ cancelando). */
type Fase = "enviando" | "recebida" | "fila" | "buscando" | "gerando" | "cancelando" | "cancelada" | "erro";
const ATIVAS: ReadonlySet<Fase> = new Set(["enviando", "recebida", "fila", "buscando", "gerando", "cancelando"]);

type Andamento = {
  chave: number;
  perguntaId: string | null;
  pergunta: string | null; // já mascarada (evento `recebida`)
  mascaras: MascarasPergunta | null;
  modoDemo: boolean;
  avisoIndependente: string;
  fase: Fase;
  posicao: number | null;
  documentos: CitacaoChat[] | null;
  frases: FraseChat[];
  substituir: EventoSubstituir | null;
  demorando: boolean;
  cancelada: EventoCancelada | null;
  erro: { codigo: string; mensagem: string } | null;
};

type EmAndamento = {
  id: string;
  mensagem: string;
  acompanhando: boolean;
  posicao: number | null; // null = ainda não consultada
  terminou: boolean;
};

/** "ocupada" (gateway com limite de taxa) entra antes de o tipo gerado trazê-lo; valor desconhecido = sem selo. */
type Ia = EstadoChat["ia"] | "ocupada" | null;

/** Estado final (erro ou cancelada): as frases parciais não passaram pela validação final e saem da tela. */
function semParciais(a: Andamento): Andamento {
  return { ...a, frases: [], substituir: null, documentos: null, demorando: false };
}

/** "1ª", "2ª"… (a pergunta é feminina). */
function ordinal(n: number): string {
  return `${n.toLocaleString("pt-BR")}ª`;
}

function textoPosicao(posicao: number): string {
  return posicao === 1 ? "Você é a 1ª da fila: a próxima a ser respondida." : `Você é a ${ordinal(posicao)} da fila.`;
}

function textoFase(a: Andamento): string {
  switch (a.fase) {
    case "enviando":
      return "Enviando a pergunta…";
    case "recebida":
      return "Pergunta recebida. Aguardando a vez…";
    case "fila":
      return `Pergunta recebida. ${textoPosicao(a.posicao ?? 1)}`;
    case "buscando":
      return "Buscando documentos…";
    case "gerando":
      return "Gerando a resposta…";
    case "cancelando":
      return "Cancelando a pergunta…";
    case "cancelada":
      return "Pergunta cancelada";
    case "erro":
      return "Não foi possível responder";
  }
}

function textoCancelada(c: EventoCancelada | null): string {
  if (c?.por === "encerramento") return "O serviço de perguntas foi reiniciado e a pergunta foi cancelada. Envie a pergunta de novo.";
  if (c?.por === "desconexao") return "A conexão caiu e a pergunta foi cancelada. Envie a pergunta de novo.";
  if (c?.fase === "fila") return "A pergunta saiu da fila e ficou registrada no histórico como cancelada.";
  return "A geração foi interrompida e a pergunta ficou registrada no histórico como cancelada.";
}

const TITULO_ERRO: Record<string, string> = {
  ia_indisponivel: "A IA está indisponível",
  ia_timeout: "A IA demorou demais para responder",
  conexao: "A conexão caiu",
  rede: "Sem conexão",
};

/** Cancelar com confirmação leve, na própria linha (sem modal). Esc volta ao botão. */
function BotaoCancelar({ rotulo, aoConfirmar, desabilitado }: { rotulo: string; aoConfirmar: () => void; desabilitado?: boolean }) {
  const id = useId();
  const [confirmando, setConfirmando] = useState(false);
  const sim = useRef<HTMLButtonElement>(null);
  const abrir = useRef<HTMLButtonElement>(null);
  const voltarFoco = useRef(false);

  useEffect(() => {
    if (confirmando) sim.current?.focus();
    else if (voltarFoco.current) {
      voltarFoco.current = false;
      abrir.current?.focus();
    }
  }, [confirmando]);

  function desistir() {
    voltarFoco.current = true;
    setConfirmando(false);
  }

  function tecla(e: KeyboardEvent) {
    if (e.key === "Escape") {
      e.preventDefault();
      desistir();
    }
  }

  if (!confirmando) {
    return (
      <button ref={abrir} type="button" className="botao botao--secundario" onClick={() => setConfirmando(true)} disabled={desabilitado}>
        {rotulo}
      </button>
    );
  }
  return (
    <div className="grupo-botoes" role="group" aria-labelledby={id} onKeyDown={tecla}>
      <p id={id}>Cancelar a pergunta? Ela fica registrada no histórico como cancelada.</p>
      <button
        ref={sim}
        type="button"
        className="botao botao--primario"
        onClick={() => {
          setConfirmando(false);
          aoConfirmar();
        }}
      >
        Sim, cancelar
      </button>
      <button type="button" className="botao botao--secundario" onClick={desistir}>
        Continuar esperando
      </button>
    </div>
  );
}

function SeloIa({ ia }: { ia: Ia }) {
  if (ia === "indisponivel") {
    return (
      <p className="nota">
        <span className="etiqueta etiqueta--alerta">IA indisponível</span> A última verificação do servidor de IA falhou; a
        pergunta pode terminar com erro.
      </p>
    );
  }
  if (ia === "ocupada") {
    return (
      <p className="nota">
        <span className="etiqueta etiqueta--destaque">IA ocupada, aguarde</span> O servidor de IA está atendendo muitas
        perguntas; a sua pode demorar mais, mas pode ser enviada normalmente.
      </p>
    );
  }
  if (ia === "demo") {
    return (
      <p className="nota">
        <span className="etiqueta etiqueta--destaque">Modo demonstração</span> A resposta é montada a partir dos trechos,
        sem IA generativa.
      </p>
    );
  }
  return null;
}

/** Cartão da pergunta atual: recebida, posição na fila, documentos, frases em streaming e o estado final. */
function CartaoAndamento({
  a,
  aoCancelar,
  aoTentarDeNovo,
}: {
  a: Andamento;
  aoCancelar: () => void;
  aoTentarDeNovo: () => void;
}) {
  const b = `andamento-${a.chave}`;
  const ativa = ATIVAS.has(a.fase);
  const mascarado = textoMascaras(a.mascaras);
  return (
    <section className="cartao cartao--detalhe resposta-chat" aria-labelledby={`${b}-titulo`} aria-busy={ativa}>
      <h2 className="bloco__rotulo" id={`${b}-titulo`} tabIndex={-1}>
        {ativa ? "Pergunta em andamento" : textoFase(a)}
      </h2>
      {a.pergunta ? (
        <>
          <p className="resposta-chat__pergunta">
            <span className="trecho-fonte">{a.pergunta}</span>
          </p>
          {mascarado ? (
            <p className="nota">Mascarado na sua pergunta antes da busca e do registro: {mascarado}. O valor original não foi guardado.</p>
          ) : null}
        </>
      ) : null}

      {ativa ? (
        <p className="nota">
          <span className="ponto-ia" aria-hidden="true" /> {textoFase(a)}
        </p>
      ) : null}

      {ativa && a.demorando ? (
        <p className="mensagem mensagem--aviso">
          A resposta está demorando mais que o normal. Você pode continuar esperando ou cancelar a pergunta.
        </p>
      ) : null}

      {a.fase === "cancelada" ? <p className="mensagem mensagem--aviso">{textoCancelada(a.cancelada)}</p> : null}

      {a.fase === "erro" && a.erro ? (
        <div className="estado estado--erro" role="alert">
          <p className="estado__titulo">{TITULO_ERRO[a.erro.codigo] ?? "Erro ao responder"}</p>
          <p>{a.erro.mensagem}</p>
          <button type="button" className="botao botao--secundario" onClick={aoTentarDeNovo}>
            Tentar de novo
          </button>
        </div>
      ) : null}

      {a.documentos ? (
        <div className="bloco">
          <p className="bloco__rotulo">
            {a.documentos.length ? `Documentos encontrados (${a.documentos.length})` : "Nenhum documento encontrado"}
          </p>
          {a.documentos.length ? (
            <ol className="lista-citacoes">
              {a.documentos.map((c) => (
                <li key={c.n} id={`${b}-citacao-${c.n}`} tabIndex={-1}>
                  <DadosFonte f={c} n={c.n} />
                </li>
              ))}
            </ol>
          ) : null}
        </div>
      ) : null}

      {a.frases.length || a.substituir ? (
        <div className="resposta-chat__ia">
          <p className="resposta-chat__rotulo">
            <span className="ponto-ia" aria-hidden="true" />
            Resposta da IA{a.modoDemo ? " (demonstração)" : ""}
            {a.substituir ? <span className="etiqueta">{ROTULO_RESULTADO[a.substituir.resultado] ?? a.substituir.resultado}</span> : null}
          </p>
          {a.substituir?.mensagens_fixas.map((m, i) => (
            <p key={i} className="mensagem mensagem--aviso">
              {m}
            </p>
          ))}
          <Frases frases={a.frases} ancora={(c) => `${b}-citacao-${c}`} />
        </div>
      ) : null}

      {ativa && a.fase !== "cancelando" ? (
        <BotaoCancelar rotulo="Cancelar pergunta" aoConfirmar={aoCancelar} />
      ) : null}
    </section>
  );
}

/** Pergunta da própria pessoa já em andamento (429 `pergunta_em_andamento` ou aberta em outra aba). */
function PainelEmAndamento({
  e,
  aoAcompanhar,
  aoCancelar,
  aoFechar,
}: {
  e: EmAndamento;
  aoAcompanhar: () => void;
  aoCancelar: () => void;
  aoFechar: () => void;
}) {
  const situacao = e.terminou
    ? "A pergunta anterior terminou. Você já pode enviar outra."
    : e.posicao === null
      ? null
      : e.posicao === 0
        ? "A pergunta anterior está sendo respondida agora."
        : `A pergunta anterior é a ${ordinal(e.posicao)} da fila.`;
  return (
    <section className="mensagem mensagem--aviso" aria-labelledby="em-andamento-titulo">
      <h2 className="bloco__rotulo" id="em-andamento-titulo" tabIndex={-1}>
        Você já tem uma pergunta em andamento
      </h2>
      <p>{e.mensagem}</p>
      {situacao ? <p>{situacao}</p> : null}
      {e.terminou ? (
        <div className="grupo-botoes">
          <Link className="botao botao--secundario" to={`/chat?pergunta=${encodeURIComponent(e.id)}`}>
            Ver a resposta da pergunta anterior
          </Link>
          <button type="button" className="botao botao--secundario" onClick={aoFechar}>
            Fechar aviso
          </button>
        </div>
      ) : (
        <div className="grupo-botoes">
          {!e.acompanhando ? (
            <button type="button" className="botao botao--secundario" onClick={aoAcompanhar}>
              Acompanhar a pergunta em andamento
            </button>
          ) : null}
          <BotaoCancelar rotulo="Cancelar a pergunta em andamento" aoConfirmar={aoCancelar} />
        </div>
      )}
    </section>
  );
}

/** `?pergunta=<id>`: resposta já gravada (só a dona), com o mesmo componente da resposta nova. */
function RespostaGravada({ id }: { id: string }) {
  const { recurso, recarregar } = usarRecurso((s) => api.perguntaGravada(id, s), `chat-pergunta-${id}`);
  return (
    <section className="secao" aria-label="Pergunta gravada">
      {recurso.estado === "carregando" ? <Carregando texto="Carregando a pergunta…" /> : null}
      {recurso.estado === "erro" ? (
        recurso.erro.status === 404 ? (
          <p className="mensagem mensagem--aviso" role="alert">
            Pergunta não encontrada ou de outra pessoa.
          </p>
        ) : (
          <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} />
        )
      ) : null}
      {recurso.estado === "ok" ? <Resposta r={recurso.dados} n={0} base="resposta-gravada" /> : null}
    </section>
  );
}

function novoAndamento(chave: number): Andamento {
  return {
    chave,
    perguntaId: null,
    pergunta: null,
    mascaras: null,
    modoDemo: false,
    avisoIndependente: "",
    fase: "enviando",
    posicao: null,
    documentos: null,
    frases: [],
    substituir: null,
    demorando: false,
    cancelada: null,
    erro: null,
  };
}

/** Aplica um evento não terminal do streaming. Durante "cancelando" só guarda dados, sem mudar a fase. */
function aplicarEvento(a: Andamento, e: EventoFluxo): Andamento {
  const fase = (f: Fase): Fase => (a.fase === "cancelando" ? a.fase : f);
  switch (e.tipo) {
    case "recebida":
      return {
        ...a,
        perguntaId: e.dados.pergunta_id,
        pergunta: e.dados.pergunta,
        mascaras: e.dados.mascaras,
        modoDemo: e.dados.modo_demo,
        avisoIndependente: e.dados.aviso_independente,
        fase: fase("recebida"),
      };
    case "fila":
      return { ...a, posicao: e.dados.posicao, fase: fase(e.dados.posicao > 0 ? "fila" : "buscando") };
    case "documentos":
      return { ...a, documentos: e.dados.citacoes };
    case "gerando":
      return { ...a, fase: fase("gerando") };
    case "frase":
      return { ...a, frases: [...a.frases, { texto: e.dados.texto, citacoes: e.dados.citacoes }] as FraseChat[] };
    case "substituir":
      return { ...a, frases: [], substituir: e.dados };
    default:
      return a;
  }
}

function anuncioDoEvento(e: EventoFluxo): string | null {
  switch (e.tipo) {
    case "recebida":
      return "Pergunta recebida.";
    case "fila":
      return e.dados.posicao > 0 ? textoPosicao(e.dados.posicao) : "Sua vez: buscando documentos…";
    case "documentos":
      return e.dados.citacoes.length
        ? `${plural(e.dados.citacoes.length, "documento encontrado", "documentos encontrados")}.`
        : "Nenhum documento encontrado.";
    case "gerando":
      return "Gerando a resposta…";
    case "frase":
      return e.dados.texto; // uma frase inteira por vez, nunca token a token
    case "substituir":
      return `Resposta substituída: ${e.dados.mensagens_fixas.join(" ")}`;
    default:
      return null;
  }
}

/** Foco previsível: só move se o foco estava no cartão (ex.: no Cancelar, que some) ou perdido no body. */
function focarSePerdido(alvoId: string, origem: string) {
  window.requestAnimationFrame(() => {
    const ativo = document.activeElement;
    const perdido = !ativo || ativo === document.body || !ativo.isConnected || ativo.closest(`[data-foco="${origem}"]`) !== null;
    if (perdido) document.getElementById(alvoId)?.focus();
  });
}

export function Chat() {
  usarTituloDocumento(NOMES_TELA.chat);
  const sessao = usarSessao();
  const b = useId();
  const [params] = useSearchParams();
  const perguntaGravadaId = params.get("pergunta")?.trim() || null;
  const abrirHistorico = params.get("historico") === "1";
  const escopoInicial: EscopoHistoricoChat = params.get("escopo") === "global" ? "global" : "proprio";
  const paginaBruta = params.get("pagina") ?? "";
  const paginaInicial = /^\d{1,6}$/.test(paginaBruta) && Number(paginaBruta) >= 1 ? Number(paginaBruta) : 1;
  const [pergunta, setPergunta] = useState("");
  const [respostas, setRespostas] = useState<ResultadoPergunta[]>([]);
  const [erro, setErro] = useState("");
  const [indisponivel, setIndisponivel] = useState("");
  const [recusa, setRecusa] = useState("");
  const [andamento, setAndamento] = useState<Andamento | null>(null);
  const [emAndamento, setEmAndamento] = useState<EmAndamento | null>(null);
  const [anuncios, setAnuncios] = useState<string[]>([]);
  const [ia, setIa] = useState<Ia>(null);
  const [atualizacao, setAtualizacao] = useState(0);
  const ref = useRef<HTMLTextAreaElement>(null);
  const controleRef = useRef<AbortController | null>(null);
  const timerDemoraRef = useRef<number | null>(null);
  const andamentoRef = useRef<Andamento | null>(null);
  const ultimoTextoRef = useRef("");
  const chaveRef = useRef(0);
  const montadoRef = useRef(true);
  const podePerguntar = pode(sessao, "usar_chatbot");

  andamentoRef.current = andamento;
  const ativa = andamento !== null && ATIVAS.has(andamento.fase);
  const bloqueada = ativa || (emAndamento !== null && !emAndamento.terminou);

  const anunciar = useCallback((t: string) => setAnuncios((a) => [...a, t]), []);

  const pararDemora = useCallback(() => {
    if (timerDemoraRef.current !== null) window.clearTimeout(timerDemoraRef.current);
    timerDemoraRef.current = null;
  }, []);

  const atualizarEstado = useCallback((sinal?: AbortSignal) => {
    return api.estadoChat(sinal).then(
      (e) => {
        if (montadoRef.current) setIa(e.ia);
        return e;
      },
      () => null, // sem estado: sem selo (a pergunta ainda funciona)
    );
  }, []);

  // Ao abrir: selo da IA e pergunta já em andamento (outra aba). Ao sair: aborta o streaming (= cancelamento).
  useEffect(() => {
    montadoRef.current = true;
    const controle = new AbortController();
    if (podePerguntar) {
      void atualizarEstado(controle.signal).then((e) => {
        if (!e?.minha || controle.signal.aborted || andamentoRef.current) return;
        setEmAndamento({
          id: e.minha.pergunta_id,
          mensagem: "Há uma pergunta sua aguardando resposta, enviada de outra aba ou janela. Aguarde ou cancele-a para enviar outra.",
          acompanhando: true,
          posicao: e.minha.posicao,
          terminou: false,
        });
      });
    }
    return () => {
      montadoRef.current = false;
      controle.abort();
      controleRef.current?.abort();
      controleRef.current = null;
      if (timerDemoraRef.current !== null) window.clearTimeout(timerDemoraRef.current);
    };
  }, [podePerguntar, atualizarEstado]);

  // Acompanhar a pergunta em andamento: consulta /estado até ela sair da fila e da geração.
  const acompanhandoId = emAndamento && emAndamento.acompanhando && !emAndamento.terminou ? emAndamento.id : null;
  useEffect(() => {
    if (!acompanhandoId) return;
    const controle = new AbortController();
    let timer: number | null = null;
    const consultar = () => {
      void atualizarEstado(controle.signal).then((e) => {
        if (controle.signal.aborted) return;
        if (e) {
          const minha = e.minha && e.minha.pergunta_id === acompanhandoId ? e.minha : null;
          setEmAndamento((x) =>
            x && x.id === acompanhandoId ? { ...x, posicao: minha ? minha.posicao : x.posicao, terminou: minha === null } : x,
          );
          if (!minha) {
            anunciar("A pergunta anterior terminou. Você já pode enviar outra.");
            setAtualizacao((n) => n + 1);
            return;
          }
        }
        timer = window.setTimeout(consultar, INTERVALO_ACOMPANHAR_MS);
      });
    };
    consultar();
    return () => {
      controle.abort();
      if (timer !== null) window.clearTimeout(timer);
    };
  }, [acompanhandoId, atualizarEstado, anunciar]);

  function terminar(chave: number, t: EventoTerminal) {
    pararDemora();
    const a = andamentoRef.current;
    if (!a || a.chave !== chave) return;
    if (t.tipo === "fim") {
      const r: ResultadoPergunta = {
        pergunta: a.pergunta ?? "",
        mascaras: a.mascaras ?? ({} as MascarasPergunta),
        modo_demo: a.modoDemo,
        aviso_independente: a.avisoIndependente,
        resposta: t.dados.resposta,
      };
      setRespostas((rs) => [r, ...rs]);
      setAndamento(null);
      anunciar(`Resposta recebida: ${ROTULO_RESULTADO[t.dados.resposta.resultado] ?? t.dados.resposta.resultado}.`);
      focarSePerdido(`resposta-${respostas.length + 1}`, "andamento");
    } else if (t.tipo === "cancelada") {
      setAndamento({ ...semParciais(a), fase: "cancelada", cancelada: t.dados });
      anunciar(`Pergunta cancelada. ${textoCancelada(t.dados)}`);
      focarSePerdido(`andamento-${chave}-titulo`, "andamento");
    } else {
      if (t.dados.codigo === "ia_indisponivel") setIa("indisponivel");
      setAndamento({ ...semParciais(a), fase: "erro", erro: t.dados });
      focarSePerdido(`andamento-${chave}-titulo`, "andamento");
    }
    setAtualizacao((n) => n + 1);
    void atualizarEstado();
  }

  async function perguntarAgora(texto?: string) {
    const t = (texto ?? pergunta).trim();
    if (!t) {
      setErro("Escreva a pergunta.");
      ref.current?.focus();
      return;
    }
    if (bloqueada) return;
    setErro("");
    setIndisponivel("");
    setRecusa("");
    pararDemora();
    const chave = ++chaveRef.current;
    const controle = new AbortController();
    controleRef.current = controle;
    ultimoTextoRef.current = t;
    const inicial = novoAndamento(chave);
    andamentoRef.current = inicial;
    setAndamento(inicial);
    setAnuncios(["Enviando a pergunta…"]);

    const aoEvento = (e: EventoFluxo) => {
      if (controle.signal.aborted || !montadoRef.current) return;
      const atual = andamentoRef.current;
      if (!atual || atual.chave !== chave || !ATIVAS.has(atual.fase)) return;
      if (e.tipo === "recebida") {
        setPergunta((p) => (p.trim() === t ? "" : p));
        timerDemoraRef.current = window.setTimeout(() => {
          timerDemoraRef.current = null;
          const x = andamentoRef.current;
          if (!x || x.chave !== chave || !ATIVAS.has(x.fase)) return;
          setAndamento({ ...x, demorando: true });
          anunciar("A resposta está demorando mais que o normal. Você pode continuar esperando ou cancelar a pergunta.");
        }, Math.max(0, e.dados.aviso_apos_s) * 1000);
      }
      const proximo = aplicarEvento(atual, e);
      andamentoRef.current = proximo;
      setAndamento(proximo);
      const fala = atual.fase === "cancelando" ? null : anuncioDoEvento(e);
      if (fala) anunciar(fala);
    };

    try {
      const terminal = await api.perguntarFluxo(t, aoEvento, controle.signal);
      if (montadoRef.current) terminar(chave, terminal);
    } catch (x) {
      if (!montadoRef.current || (x instanceof DOMException && x.name === "AbortError")) return;
      pararDemora();
      const a = andamentoRef.current;
      if (x instanceof ErroApi && (x.status === 429 || x.status === 503 || x.status === 422 || x.status === 403)) {
        setAndamento(null);
        andamentoRef.current = null;
        setAnuncios([]);
        if (x.status === 429) {
          const corpo = x.corpo as ErroChat;
          if (x.codigo === "pergunta_em_andamento" && corpo.em_andamento_id) {
            setEmAndamento({ id: corpo.em_andamento_id, mensagem: x.message, acompanhando: false, posicao: null, terminou: false });
            focarSePerdido("em-andamento-titulo", "formulario");
          } else {
            setRecusa(x.message || "A fila de perguntas está cheia. Tente novamente em alguns minutos.");
          }
          setAtualizacao((n) => n + 1); // a recusa também fica no histórico
        } else if (x.status === 503) {
          // Nada foi gravado: a pergunta continua no campo para tentar de novo.
          setIndisponivel(x.message || INDISPONIVEL);
        } else {
          setErro(x.campos.pergunta ?? x.message);
          ref.current?.focus();
        }
        return;
      }
      if (a && a.chave === chave) {
        const e = x instanceof ErroApi ? { codigo: x.codigo, mensagem: x.message } : { codigo: "interno", mensagem: "Não foi possível perguntar agora." };
        const final: Andamento = { ...semParciais(a), fase: "erro", erro: e };
        andamentoRef.current = final;
        setAndamento(final);
        focarSePerdido(`andamento-${chave}-titulo`, "andamento");
      }
    } finally {
      if (controleRef.current === controle) controleRef.current = null;
    }
  }

  async function cancelarAtual() {
    const a = andamentoRef.current;
    if (!a || !ATIVAS.has(a.fase) || a.fase === "cancelando") return;
    const chave = a.chave;
    const controle = controleRef.current;
    const cancelando: Andamento = { ...a, fase: "cancelando" };
    andamentoRef.current = cancelando;
    setAndamento(cancelando);
    anunciar("Cancelando a pergunta…");
    if (a.perguntaId) {
      try {
        await api.cancelarPergunta(a.perguntaId);
      } catch (x) {
        if (x instanceof ErroApi && x.status === 409) {
          // A resposta já estava pronta: o streaming entrega o `fim`.
          const atual = andamentoRef.current;
          if (atual && atual.chave === chave && atual.fase === "cancelando") {
            const volta = { ...atual, fase: a.fase };
            andamentoRef.current = volta;
            setAndamento(volta);
          }
          anunciar("A resposta já estava pronta; nada foi cancelado.");
          return;
        }
        // 404 ou rede: fechar a conexão também cancela no servidor (desconexão).
      }
    }
    controle?.abort();
    if (!montadoRef.current) return;
    pararDemora();
    const atual = andamentoRef.current;
    if (!atual || atual.chave !== chave || !ATIVAS.has(atual.fase)) return; // o `cancelada` do servidor já chegou
    const fase: EventoCancelada["fase"] = (a.posicao ?? 0) > 0 || a.fase === "recebida" || a.fase === "enviando" ? "fila" : a.fase === "buscando" ? "busca" : "geracao";
    const dados: EventoCancelada = { por: "usuaria", fase };
    const final: Andamento = { ...semParciais(atual), fase: "cancelada", cancelada: dados };
    andamentoRef.current = final;
    setAndamento(final);
    anunciar(`Pergunta cancelada. ${textoCancelada(dados)}`);
    focarSePerdido(`andamento-${chave}-titulo`, "andamento");
    setAtualizacao((n) => n + 1);
    void atualizarEstado();
  }

  async function cancelarEmAndamento() {
    const e = emAndamento;
    if (!e) return;
    try {
      await api.cancelarPergunta(e.id);
      setEmAndamento(null);
      anunciar("A pergunta anterior foi cancelada. Você já pode enviar outra.");
    } catch (x) {
      if (x instanceof ErroApi && (x.status === 409 || x.status === 404)) {
        setEmAndamento({ ...e, terminou: true, acompanhando: false });
        anunciar("A pergunta anterior já tinha terminado; nada foi cancelado.");
      } else {
        anunciar(x instanceof ErroApi ? x.message : "Não foi possível cancelar agora.");
        return;
      }
    }
    setAtualizacao((n) => n + 1);
    window.requestAnimationFrame(() => ref.current?.focus());
  }

  function enviar(ev: FormEvent) {
    ev.preventDefault();
    void perguntarAgora();
  }

  return (
    <div className="pagina pagina--leitura">
      <CabecalhoPagina
        titulo={NOMES_TELA.chat}
        sub="Pergunte sobre as normas oficiais coletadas. A resposta é da IA e sempre traz os trechos e as fontes. CPF, CNPJ e nomes de clientes e fornecedores são mascarados antes da busca e do registro."
      >
        <SeloIa ia={ia} />
      </CabecalhoPagina>

      {podePerguntar ? (
        <form className="formulario cartao cartao--detalhe" onSubmit={enviar} noValidate aria-label="Fazer uma pergunta" data-foco="formulario">
          <div className="campo">
            <label htmlFor={`${b}-pergunta`}>Sua pergunta</label>
            <p className="campo__dica" id={`${b}-dica`}>
              Até 1.000 caracteres. Cada pergunta é respondida isoladamente.
              {bloqueada ? " Aguarde a resposta ou cancele a pergunta em andamento para enviar outra." : ""}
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
          <button type="submit" className="botao botao--primario" disabled={bloqueada}>
            {ativa ? "Aguardando a resposta…" : "Perguntar"}
          </button>
        </form>
      ) : (
        <p className="mensagem mensagem--aviso">O seu perfil não faz perguntas ao Nemo.</p>
      )}

      {indisponivel ? (
        <div className="estado estado--erro" role="alert">
          <p className="estado__titulo">Perguntas indisponíveis</p>
          <p>{indisponivel}</p>
          <button type="button" className="botao botao--secundario" onClick={() => void perguntarAgora()} disabled={bloqueada}>
            Tentar de novo
          </button>
        </div>
      ) : null}

      {recusa ? (
        <div className="estado estado--erro" role="alert">
          <p className="estado__titulo">Fila cheia</p>
          <p>{recusa}</p>
          <p>A sua pergunta continua no campo; ela não entrou na fila.</p>
          <button type="button" className="botao botao--secundario" onClick={() => void perguntarAgora()} disabled={bloqueada}>
            Tentar de novo
          </button>
        </div>
      ) : null}

      {emAndamento ? (
        <PainelEmAndamento
          e={emAndamento}
          aoAcompanhar={() => setEmAndamento((x) => (x ? { ...x, acompanhando: true } : x))}
          aoCancelar={() => void cancelarEmAndamento()}
          aoFechar={() => {
            setEmAndamento(null);
            ref.current?.focus();
          }}
        />
      ) : null}

      <div role="log" aria-live="polite" className="sr-only">
        {anuncios.map((t, i) => (
          <p key={i}>{t}</p>
        ))}
      </div>

      {podePerguntar && perguntaGravadaId ? <RespostaGravada key={perguntaGravadaId} id={perguntaGravadaId} /> : null}

      {andamento ? (
        <div data-foco="andamento">
          <CartaoAndamento
            a={andamento}
            aoCancelar={() => void cancelarAtual()}
            aoTentarDeNovo={() => void perguntarAgora(ultimoTextoRef.current)}
          />
        </div>
      ) : null}

      {respostas.length ? (
        <section className="secao" aria-label="Respostas">
          <div className="pilha-cartoes">
            {respostas.map((r, i) => (
              <Resposta key={respostas.length - i} r={r} n={respostas.length - i} />
            ))}
          </div>
        </section>
      ) : null}

      {podePerguntar ? (
        <Historico
          podeGlobal={pode(sessao, "ver_auditoria")}
          atualizacao={atualizacao}
          escopoInicial={escopoInicial}
          paginaInicial={paginaInicial}
          abrir={abrirHistorico}
        />
      ) : null}
    </div>
  );
}
