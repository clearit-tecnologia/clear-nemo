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
  perguntar: (pergunta: string) => requisitar<ResultadoPergunta>("POST", "/api/chat/perguntas", { pergunta }),
  historicoChat: (pagina = 1, s?: AbortSignal) =>
    requisitar<HistoricoChat>("GET", `/api/chat/historico${pagina > 1 ? `?pagina=${pagina}` : ""}`, undefined, s),
};

/** Monta a query string só com os valores preenchidos. */
function consulta(p: Record<string, string | number | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) if (v !== null && v !== undefined && v !== "") q.set(k, String(v));
  const t = q.toString();
  return t ? `?${t}` : "";
}
