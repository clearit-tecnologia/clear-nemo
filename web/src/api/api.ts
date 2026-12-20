// Cliente da API do painel: fetch same-origin, X-CSRF-Token nos POST, 401 leva à tela de entrada
// e todo erro vira `ErroApi` com o corpo `Erro` do contrato.
import type {
  AjustarRevisao,
  DecidirRevisao,
  DetalheAcao,
  DetalheAlerta,
  DetalheRevisao,
  EncerrarAcao,
  GerarAcoes,
  EscopoHistoricoChat,
  HistoricoChat,
  ListaAcoes,
  ListaAlertas,
  ListaRevisao,
  MarcarLidos,
  MudarStatus,
  PropostaAcoes,
  ResultadoAcao,
  ResultadoGeracao,
  ResultadoMarcacao,
  ResultadoPergunta,
  ResultadoRevisao,
  EstadoChat,
  EventosFluxo,
  PerguntaGravada,
  PerguntaCancelada,
  ConfirmarDescarte,
  CorpoErro,
  Dashboard,
  NovidadesTema,
  PaginaPrioridades,
  PaginaPendencia,
  PaginaVigencias,
  PaginaZonaFranca,
  Descartados,
  DetalheItem,
  TextoItem,
  Estado,
  Feed,
  Aba,
  Efeito,
  NivelFiltro,
  Reclassificar,
  ResultadoDecisao,
  ResumoDia,
  Sessao,
  Entrada,
  Entrar,
  ResultadoEntrada,
  ResultadoSaida,
  PaginaPerfil,
  VersaoPerfilDetalhe,
  EditarSecaoPerfil,
  ResultadoPerfil,
  PaginaMapa,
  DetalheBeneficio,
  MudarStatusBeneficio,
  DecidirSugestao,
  ResultadoBeneficio,
  ResultadoMapa,
  PainelReferencias,
  DetalheCargaReferencia,
  ResultadoCargaReferencia,
  DecidirCarga,
  PendenciasReferencia,
  RegistrosReferencia,
} from "./modelos";
import { caminhoInterno } from "../util/url";

/** Filtros do feed (spec 008 D008-13): o efeito vale só no Governo. */
export type FiltrosFeed = {
  aba: Aba;
  tema?: string | null;
  fonte?: string | null;
  relevancia?: NivelFiltro | null;
  efeito?: Efeito | null;
};

export class ErroApi extends Error {
  readonly status: number;
  readonly corpo: CorpoErro;

  constructor(status: number, corpo: CorpoErro) {
    super(corpo.mensagem);
    this.name = "ErroApi";
    this.status = status;
    this.corpo = corpo;
  }

  get codigo(): string {
    return this.corpo.erro;
  }

  get campos(): Record<string, string> {
    return this.corpo.campos ?? {};
  }
}

/** Ponto único de navegação de página inteira (substituível nos testes). */
export const navegador = {
  ir(url: string): void {
    window.location.assign(url);
  },
};

let tokenCsrf = "";

export function definirCsrf(token: string): void {
  tokenCsrf = token;
}

/** Só aceita caminho interno do próprio site (regra única em util/url.ts). */
export const caminhoSeguro = caminhoInterno;

/** Tela de entrada da SPA, com o destino de volta (só caminho interno). */
export const ENTRAR = "/app/entrar";

function destinoEntrar(corpo: CorpoErro): string {
  const atual = window.location.pathname + window.location.search;
  return caminhoSeguro(corpo.entrar) ?? `${ENTRAR}?destino=${encodeURIComponent(atual)}`;
}

type Opcoes = {
  sinal?: AbortSignal;
  /** CSRF específico (o de pré-sessão, na entrada); senão vale o da sessão. */
  csrf?: string;
  /** Na entrada, o 401 é "usuário ou senha inválidos": mostra o erro e não redireciona. */
  semRedirecionar?: boolean;
};

const MENSAGENS_PADRAO: Record<number, string> = {
  401: "Entre no painel para continuar.",
  403: "O seu perfil não tem permissão para esta ação.",
  404: "Não encontramos o que você procurava.",
  409: "O registro mudou desde que você o abriu; recarregue e tente de novo.",
  411: "O envio chegou sem o tamanho declarado; tente de novo.",
  413: "O arquivo passa do limite permitido.",
  422: "Há campos inválidos.",
  503: "O serviço está indisponível no momento; tente mais tarde.",
};

async function lerErro(resposta: Response): Promise<CorpoErro> {
  try {
    const corpo = (await resposta.json()) as Partial<CorpoErro>;
    if (corpo && typeof corpo.erro === "string") {
      return { ...corpo, erro: corpo.erro, mensagem: corpo.mensagem ?? MENSAGENS_PADRAO[resposta.status] ?? "" };
    }
  } catch {
    /* corpo não é JSON */
  }
  return {
    erro: resposta.status >= 500 ? "servidor" : "desconhecido",
    mensagem: MENSAGENS_PADRAO[resposta.status] ?? `O painel não respondeu como esperado (código ${resposta.status}).`,
  };
}

async function requisitar<T>(metodo: "GET" | "POST", caminho: string, corpo?: unknown, sinalOuOpcoes?: AbortSignal | Opcoes): Promise<T> {
  const op: Opcoes = sinalOuOpcoes instanceof AbortSignal ? { sinal: sinalOuOpcoes } : (sinalOuOpcoes ?? {});
  const sinal = op.sinal;
  const multipart = corpo instanceof FormData;
  const cabecalhos: Record<string, string> = { Accept: "application/json" };
  // Multipart: o navegador define o Content-Type com o boundary. O CSRF vai sempre no cabeçalho, nunca no corpo.
  if (corpo !== undefined && !multipart) cabecalhos["Content-Type"] = "application/json";
  if (metodo !== "GET") cabecalhos["X-CSRF-Token"] = op.csrf ?? tokenCsrf;

  let resposta: Response;
  try {
    resposta = await fetch(caminho, {
      method: metodo,
      credentials: "same-origin",
      headers: cabecalhos,
      body: corpo === undefined ? undefined : multipart ? corpo : JSON.stringify(corpo),
      signal: sinal,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ErroApi(0, { erro: "rede", mensagem: "Sem conexão com o painel. Verifique a rede e tente de novo." });
  }

  if (resposta.ok) return (await resposta.json()) as T;

  const erro = await lerErro(resposta);
  if (resposta.status === 401 && !op.semRedirecionar) navegador.ir(destinoEntrar(erro));
  throw new ErroApi(resposta.status, erro);
}

export const api = {
  sessao: (s?: AbortSignal) => requisitar<Sessao>("GET", "/api/sessao", undefined, s),
  // ---- Entrada e saída (a entrada é pública: o 401 dela não redireciona) ----
  entrada: (destino: string | null, s?: AbortSignal) =>
    requisitar<Entrada>("GET", `/api/sessao/entrada${destino ? `?${new URLSearchParams({ destino }).toString()}` : ""}`, undefined, {
      sinal: s,
      semRedirecionar: true,
    }),
  entrar: (corpo: Entrar, csrf: string) =>
    requisitar<ResultadoEntrada>("POST", "/api/sessao", corpo, { csrf, semRedirecionar: true }),
  sair: () => requisitar<ResultadoSaida>("POST", "/api/sessao/sair"),
  estado: (s?: AbortSignal) => requisitar<Estado>("GET", "/api/estado", undefined, s),
  resumoDoDia: (s?: AbortSignal, todas = false) =>
    requisitar<ResumoDia>("GET", `/api/resumo-do-dia${todas ? "?todas=1" : ""}`, undefined, s),
  feed: (p: FiltrosFeed & { pagina?: number }, s?: AbortSignal) => {
    const q = new URLSearchParams({ aba: p.aba });
    if (p.tema) q.set("tema", p.tema);
    if (p.fonte) q.set("fonte", p.fonte);
    if (p.relevancia) q.set("relevancia", p.relevancia);
    if (p.efeito && p.aba === "governo") q.set("efeito", p.efeito);
    if (p.pagina && p.pagina > 1) q.set("pagina", String(p.pagina));
    return requisitar<Feed>("GET", `/api/feed?${q.toString()}`, undefined, s);
  },
  dashboard: (s?: AbortSignal) => requisitar<Dashboard>("GET", "/api/dashboard", undefined, s),
  prioridades: (s?: AbortSignal) => requisitar<PaginaPrioridades>("GET", "/api/prioridades", undefined, s),
  vigencias: (s?: AbortSignal) => requisitar<PaginaVigencias>("GET", "/api/vigencias", undefined, s),
  pendencia: (tipo: string, s?: AbortSignal) =>
    requisitar<PaginaPendencia>("GET", `/api/pendencias/${encodeURIComponent(tipo)}`, undefined, s),
  zonaFranca: (s?: AbortSignal) => requisitar<PaginaZonaFranca>("GET", "/api/zona-franca", undefined, s),
  tema: (codigo: string, s?: AbortSignal) =>
    requisitar<NovidadesTema>("GET", `/api/temas/${encodeURIComponent(codigo)}`, undefined, s),
  descartados: (pagina = 1, s?: AbortSignal) =>
    requisitar<Descartados>("GET", `/api/relevancia/descartados${pagina > 1 ? `?pagina=${pagina}` : ""}`, undefined, s),
  item: (id: string, s?: AbortSignal) =>
    requisitar<DetalheItem>("GET", `/api/itens/${encodeURIComponent(id)}`, undefined, s),
  /** Texto extraído do item (PRESUMIDO fis-d008-visualizador-texto); `extracao`/`versao` só com dígitos. */
  textoItem: (id: string, p: { extracao?: string | null; versao?: string | null } = {}, s?: AbortSignal) => {
    const q = new URLSearchParams();
    if (p.extracao && /^\d+$/.test(p.extracao)) q.set("extracao", p.extracao);
    else if (p.versao && /^\d+$/.test(p.versao)) q.set("versao", p.versao);
    const busca = q.toString();
    return requisitar<TextoItem>("GET", `/api/itens/${encodeURIComponent(id)}/texto${busca ? `?${busca}` : ""}`, undefined, s);
  },
  reclassificar: (id: string, corpo: Reclassificar) =>
    requisitar<ResultadoDecisao>("POST", `/api/itens/${encodeURIComponent(id)}/reclassificar`, corpo),
  confirmarDescarte: (id: string, corpo: ConfirmarDescarte) =>
    requisitar<ResultadoDecisao>("POST", `/api/itens/${encodeURIComponent(id)}/confirmar-descarte`, corpo),

  // ---- Diagnósticos (revisão) ----
  revisao: (p: { estado?: string | null; relevancia?: string | null }, s?: AbortSignal) =>
    requisitar<ListaRevisao>("GET", `/api/revisao${consulta(p)}`, undefined, s),
  revisaoDetalhe: (id: string, s?: AbortSignal) =>
    requisitar<DetalheRevisao>("GET", `/api/revisao/${encodeURIComponent(id)}`, undefined, s),
  aprovar: (id: string, corpo: DecidirRevisao) =>
    requisitar<ResultadoRevisao>("POST", `/api/revisao/${encodeURIComponent(id)}/aprovar`, corpo),
  descartar: (id: string, corpo: DecidirRevisao) =>
    requisitar<ResultadoRevisao>("POST", `/api/revisao/${encodeURIComponent(id)}/descartar`, corpo),
  ajustar: (id: string, corpo: AjustarRevisao) =>
    requisitar<ResultadoRevisao>("POST", `/api/revisao/${encodeURIComponent(id)}/ajustar`, corpo),
  propostaAcoes: (id: string, s?: AbortSignal) =>
    requisitar<PropostaAcoes>("GET", `/api/revisao/${encodeURIComponent(id)}/gerar-acoes`, undefined, s),
  gerarAcoes: (id: string, corpo: GerarAcoes) =>
    requisitar<ResultadoGeracao>("POST", `/api/revisao/${encodeURIComponent(id)}/acoes`, corpo),

  // ---- Plano de ação ----
  acoes: (p: { estado?: string | null; acompanhante?: string | null }, s?: AbortSignal) =>
    requisitar<ListaAcoes>("GET", `/api/acoes${consulta(p)}`, undefined, s),
  acao: (id: string, s?: AbortSignal) => requisitar<DetalheAcao>("GET", `/api/acoes/${encodeURIComponent(id)}`, undefined, s),
  mudarStatus: (id: string, corpo: MudarStatus) =>
    requisitar<ResultadoAcao>("POST", `/api/acoes/${encodeURIComponent(id)}/status`, corpo),
  concluir: (id: string, corpo: EncerrarAcao) =>
    requisitar<ResultadoAcao>("POST", `/api/acoes/${encodeURIComponent(id)}/concluir`, corpo),
  cancelar: (id: string, corpo: EncerrarAcao) =>
    requisitar<ResultadoAcao>("POST", `/api/acoes/${encodeURIComponent(id)}/cancelar`, corpo),
  /** multipart/form-data: tipo, descricao, arquivo | url. CSRF no cabeçalho. */
  anexarEvidencia: (id: string, corpo: FormData) =>
    requisitar<ResultadoAcao>("POST", `/api/acoes/${encodeURIComponent(id)}/evidencias`, corpo),

  // ---- Alertas ----
  alertas: (p: { estado?: string | null; tipo?: string | null; pagina?: number }, s?: AbortSignal) =>
    requisitar<ListaAlertas>("GET", `/api/alertas${consulta({ ...p, pagina: p.pagina && p.pagina > 1 ? String(p.pagina) : null })}`, undefined, s),
  alerta: (id: string, s?: AbortSignal) =>
    requisitar<DetalheAlerta>("GET", `/api/alertas/${encodeURIComponent(id)}`, undefined, s),
  marcarLidos: (corpo: MarcarLidos) => requisitar<ResultadoMarcacao>("POST", "/api/alertas/marcar-lidos", corpo),
  marcarNaoLido: (id: string) =>
    requisitar<ResultadoMarcacao>("POST", `/api/alertas/${encodeURIComponent(id)}/nao-lido`),

  // ---- Chatbot ----
  /** Síncrona (compatível): espera a resposta inteira, sem streaming nem cancelamento. */
  perguntar: (pergunta: string) => requisitar<ResultadoPergunta>("POST", "/api/chat/perguntas", { pergunta }),
  /** Streaming (SSE sobre fetch); ver `perguntarFluxo`. */
  perguntarFluxo: (pergunta: string, aoEvento: (e: EventoFluxo) => void, sinal?: AbortSignal) =>
    perguntarFluxo(pergunta, aoEvento, sinal),
  /** 200 {estado:"cancelada"} | 404 | 409 `ja_terminou` (com `estado` = resultado já decidido). */
  cancelarPergunta: (id: string) => requisitar<PerguntaCancelada>("POST", `/api/chat/perguntas/${encodeURIComponent(id)}/cancelar`),
  /** Pergunta gravada (só a dona; 404 para as demais, inexistente ou id inválido). */
  perguntaGravada: (id: string, s?: AbortSignal) =>
    requisitar<PerguntaGravada>("GET", `/api/chat/perguntas/${encodeURIComponent(id)}`, undefined, s),
  /** Situação da IA (ok | indisponivel | demo), da fila e da pergunta da própria pessoa. */
  estadoChat: (s?: AbortSignal) => requisitar<EstadoChat>("GET", "/api/chat/estado", undefined, s),
  /** Histórico do chatbot: `proprio` (cada pessoa) ou `global` (só com ver_auditoria; senão 403). */
  historicoChat: (pagina = 1, escopo: EscopoHistoricoChat = "proprio", s?: AbortSignal) => {
    const q = new URLSearchParams();
    if (pagina > 1) q.set("pagina", String(pagina));
    if (escopo === "global") q.set("escopo", "global");
    const qs = q.toString();
    return requisitar<HistoricoChat>("GET", `/api/chat/historico${qs ? `?${qs}` : ""}`, undefined, s);
  },

  // ---- Perfil Fiscal (003) ----
  perfil: (s?: AbortSignal) => requisitar<PaginaPerfil>("GET", "/api/perfil", undefined, s),
  perfilVersao: (numero: string, s?: AbortSignal) =>
    requisitar<VersaoPerfilDetalhe>("GET", `/api/perfil/versoes/${encodeURIComponent(numero)}`, undefined, s),
  /** Grava a versão N+1 com a seção (`temas` | `exclusoes` | `trilha_zona_franca`); 409 se `numero_base` ficou velho. */
  editarPerfil: (secao: string, corpo: EditarSecaoPerfil) =>
    requisitar<ResultadoPerfil>("POST", `/api/perfil/secoes/${encodeURIComponent(secao)}`, corpo),

  // ---- Mapa de Benefícios (003) ----
  mapa: (s?: AbortSignal) => requisitar<PaginaMapa>("GET", "/api/mapa", undefined, s),
  beneficio: (codigo: string, s?: AbortSignal) =>
    requisitar<DetalheBeneficio>("GET", `/api/mapa/beneficios/${encodeURIComponent(codigo)}`, undefined, s),
  mudarStatusBeneficio: (codigo: string, corpo: MudarStatusBeneficio) =>
    requisitar<ResultadoBeneficio>("POST", `/api/mapa/beneficios/${encodeURIComponent(codigo)}/status`, corpo),
  /** 409 quando a sugestão já foi decidida por outra pessoa. */
  decidirSugestao: (id: string, corpo: DecidirSugestao) =>
    requisitar<ResultadoMapa>("POST", `/api/mapa/sugestoes/${encodeURIComponent(id)}/decisao`, corpo),

  // ---- Tabelas de referência (003) ----
  referencias: (s?: AbortSignal) => requisitar<PainelReferencias>("GET", "/api/referencias", undefined, s),
  carga: (id: string, s?: AbortSignal) =>
    requisitar<DetalheCargaReferencia>("GET", `/api/referencias/cargas/${encodeURIComponent(id)}`, undefined, s),
  /** multipart/form-data: tabela, arquivo (CSV até 5 MB) e justificativa opcional. CSRF no cabeçalho. 201 também na rejeitada. */
  enviarCarga: (corpo: FormData) => requisitar<ResultadoCargaReferencia>("POST", "/api/referencias/cargas", corpo),
  /** Queda acima do limite ou remoção sem `confirmar_queda` → 422 em `campos.confirmar_queda`. */
  decidirCarga: (id: string, corpo: DecidirCarga) =>
    requisitar<ResultadoCargaReferencia>("POST", `/api/referencias/cargas/${encodeURIComponent(id)}/decisao`, corpo),
  /** Só com ver_referencia_individual; 503 se a fonte das tabelas estiver indisponível. */
  pendenciasReferencia: (s?: AbortSignal) =>
    requisitar<PendenciasReferencia>("GET", "/api/referencias/pendencias", undefined, s),
  /** CNPJ e razão social (dado individualizado): só com ver_referencia_individual; 503 se a fonte cair. */
  registrosReferencia: (tabela: string, soPendentes: boolean, s?: AbortSignal) =>
    requisitar<RegistrosReferencia>(
      "GET",
      `/api/referencias/tabelas/${encodeURIComponent(tabela)}${soPendentes ? "?so_pendentes=1" : ""}`,
      undefined,
      s,
    ),
};

/** Monta a query string só com os valores preenchidos. */
function consulta(p: Record<string, string | number | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) if (v !== null && v !== undefined && v !== "") q.set(k, String(v));
  const t = q.toString();
  return t ? `?${t}` : "";
}

// ---------------------------------------------------------------------------------------------------------------
// Server-Sent Events sobre fetch + ReadableStream (o EventSource não faz POST nem manda o CSRF, e reconecta sozinho).

/** Evento SSE bruto: `event:` (padrão "message"), `data:` (linhas unidas por \n) e o último `id:`. */
export type EventoSse = { evento: string; dados: string; id: string | null };

/**
 * Parser incremental de `text/event-stream` (WHATWG HTML §9.2): aceita eventos partidos em qualquer ponto entre
 * chunks (inclusive no meio de um `\r\n`), várias linhas `data:`, comentários (`: ping`) e campos desconhecidos.
 * Evento sem `data:` não é despachado; o que sobra sem linha em branco no fim do stream é descartado.
 */
export class LeitorSse {
  private resto = "";
  private evento = "";
  private dados: string[] = [];
  private temDados = false;
  private ultimoId: string | null = null;

  /** Recebe um pedaço de texto já decodificado e devolve os eventos completos. */
  alimentar(texto: string): EventoSse[] {
    this.resto += texto;
    const saida: EventoSse[] = [];
    let inicio = 0;
    for (let i = 0; i < this.resto.length; i++) {
      const c = this.resto[i];
      if (c !== "\n" && c !== "\r") continue;
      if (c === "\r") {
        // "\r" no fim do buffer pode ser metade de um "\r\n": espera o próximo chunk.
        if (i + 1 === this.resto.length) break;
        if (this.resto[i + 1] === "\n") {
          this.linha(this.resto.slice(inicio, i), saida);
          i++;
          inicio = i + 1;
          continue;
        }
      }
      this.linha(this.resto.slice(inicio, i), saida);
      inicio = i + 1;
    }
    this.resto = this.resto.slice(inicio);
    return saida;
  }

  private linha(l: string, saida: EventoSse[]): void {
    if (l === "") {
      if (this.temDados) saida.push({ evento: this.evento || "message", dados: this.dados.join("\n"), id: this.ultimoId });
      this.evento = "";
      this.dados = [];
      this.temDados = false;
      return;
    }
    if (l.startsWith(":")) return; // comentário (": ping" = batimento)
    const p = l.indexOf(":");
    const campo = p < 0 ? l : l.slice(0, p);
    let valor = p < 0 ? "" : l.slice(p + 1);
    if (valor.startsWith(" ")) valor = valor.slice(1);
    if (campo === "event") this.evento = valor;
    else if (campo === "data") {
      this.dados.push(valor);
      this.temDados = true;
    } else if (campo === "id" && !valor.includes("\0")) this.ultimoId = valor;
    // "retry" e campos desconhecidos: ignorados (não há reconexão automática).
  }
}

/** Eventos do `POST /api/chat/perguntas/fluxo` (contrato: `EventosFluxoChat`). */
export type EventoFluxo = {
  [K in keyof EventosFluxo]-?: { tipo: K; dados: NonNullable<EventosFluxo[K]> };
}[keyof EventosFluxo];
export type EventoTerminal = Extract<EventoFluxo, { tipo: "fim" | "cancelada" | "erro" }>;

const TIPOS_FLUXO: ReadonlySet<string> = new Set([
  "recebida",
  "fila",
  "documentos",
  "gerando",
  "frase",
  "substituir",
  "fim",
  "cancelada",
  "erro",
]);
const TERMINAIS: ReadonlySet<string> = new Set(["fim", "cancelada", "erro"]);

export const ERRO_CONEXAO_FLUXO =
  "A conexão com o painel caiu antes do fim da resposta. Confira no histórico se a pergunta foi registrada e tente de novo.";

function erroAbortado(): DOMException {
  return new DOMException("A leitura foi cancelada.", "AbortError");
}

/**
 * Envia a pergunta e lê a resposta em streaming. Chama `aoEvento` para cada evento conhecido (o JSON já
 * interpretado) e resolve com o evento terminal (`fim`, `cancelada` ou `erro`).
 * - Recusa antes do stream (403, 422, 429, 503…) → `ErroApi` com o corpo (`em_andamento_id` vem no 429).
 * - Stream que termina sem evento terminal, ou cai no meio → `ErroApi(0, {erro: "conexao"})`.
 * - `sinal` abortado → rejeita com `AbortError` (o servidor trata a desconexão como cancelamento).
 */
export async function perguntarFluxo(
  pergunta: string,
  aoEvento: (e: EventoFluxo) => void,
  sinal?: AbortSignal,
): Promise<EventoTerminal> {
  let resposta: Response;
  try {
    resposta = await fetch("/api/chat/perguntas/fluxo", {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "text/event-stream", "Content-Type": "application/json", "X-CSRF-Token": tokenCsrf },
      body: JSON.stringify({ pergunta }),
      signal: sinal,
      cache: "no-store",
    });
  } catch (e) {
    if ((e instanceof DOMException && e.name === "AbortError") || sinal?.aborted) throw erroAbortado();
    throw new ErroApi(0, { erro: "rede", mensagem: "Sem conexão com o painel. Verifique a rede e tente de novo." });
  }
  if (!resposta.ok) {
    const erro = await lerErro(resposta);
    if (resposta.status === 401) navegador.ir(destinoEntrar(erro));
    throw new ErroApi(resposta.status, erro);
  }
  const corpo = resposta.body;
  if (!corpo) throw new ErroApi(0, { erro: "conexao", mensagem: ERRO_CONEXAO_FLUXO });

  const leitor = corpo.getReader();
  const decodificador = new TextDecoder("utf-8");
  const sse = new LeitorSse();
  const aoAbortar = () => {
    void leitor.cancel().catch(() => undefined);
  };
  sinal?.addEventListener("abort", aoAbortar, { once: true });
  try {
    for (;;) {
      if (sinal?.aborted) throw erroAbortado();
      let parte: ReadableStreamReadResult<Uint8Array>;
      try {
        parte = await leitor.read();
      } catch (e) {
        if ((e instanceof DOMException && e.name === "AbortError") || sinal?.aborted) throw erroAbortado();
        throw new ErroApi(0, { erro: "conexao", mensagem: ERRO_CONEXAO_FLUXO });
      }
      if (sinal?.aborted) throw erroAbortado();
      const texto = parte.done ? decodificador.decode() : decodificador.decode(parte.value, { stream: true });
      for (const bruto of sse.alimentar(parte.done ? `${texto}` : texto)) {
        if (!TIPOS_FLUXO.has(bruto.evento)) continue;
        let dados: unknown;
        try {
          dados = JSON.parse(bruto.dados);
        } catch {
          continue; // evento malformado: ignora (sem terminal, vira erro de conexão no fim)
        }
        const evento = { tipo: bruto.evento, dados } as EventoFluxo;
        aoEvento(evento);
        if (TERMINAIS.has(evento.tipo)) {
          void leitor.cancel().catch(() => undefined);
          return evento as EventoTerminal;
        }
      }
      if (parte.done) throw new ErroApi(0, { erro: "conexao", mensagem: ERRO_CONEXAO_FLUXO });
    }
  } finally {
    sinal?.removeEventListener("abort", aoAbortar);
  }
}
