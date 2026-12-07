// Cliente da API do painel: fetch same-origin, X-CSRF-Token nos POST, 401 leva à tela de entrada
// e todo erro vira `ErroApi` com o corpo `Erro` do contrato.
import type {
  ConfirmarDescarte,
  CorpoErro,
  Dashboard,
  Descartados,
  DetalheItem,
  Estado,
  Feed,
  Aba,
  Reclassificar,
  ResultadoDecisao,
  ResumoDia,
  Sessao,
} from "./modelos";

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

/** Só aceita caminho relativo do próprio site ("/entrar..."), nunca "//outro" ou "https://outro". */
export function caminhoSeguro(url: string | null | undefined): string | null {
  if (!url || !url.startsWith("/") || url.startsWith("//") || url.startsWith("/\\")) return null;
  return url;
}

function destinoEntrar(corpo: CorpoErro): string {
  const atual = window.location.pathname + window.location.search;
  return caminhoSeguro(corpo.entrar) ?? `/entrar?destino=${encodeURIComponent(atual)}`;
}

const MENSAGENS_PADRAO: Record<number, string> = {
  401: "Entre no painel para continuar.",
  403: "O seu perfil não tem permissão para esta ação.",
  404: "Não encontramos o que você procurava.",
  409: "O registro mudou desde que você o abriu; recarregue e tente de novo.",
  422: "Há campos inválidos.",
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

async function requisitar<T>(metodo: "GET" | "POST", caminho: string, corpo?: unknown, sinal?: AbortSignal): Promise<T> {
  const cabecalhos: Record<string, string> = { Accept: "application/json" };
  if (corpo !== undefined) cabecalhos["Content-Type"] = "application/json";
  if (metodo !== "GET") cabecalhos["X-CSRF-Token"] = tokenCsrf;

  let resposta: Response;
  try {
    resposta = await fetch(caminho, {
      method: metodo,
      credentials: "same-origin",
      headers: cabecalhos,
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
      signal: sinal,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ErroApi(0, { erro: "rede", mensagem: "Sem conexão com o painel. Verifique a rede e tente de novo." });
  }

  if (resposta.ok) return (await resposta.json()) as T;

  const erro = await lerErro(resposta);
  if (resposta.status === 401) navegador.ir(destinoEntrar(erro));
  throw new ErroApi(resposta.status, erro);
}

export const api = {
  sessao: (s?: AbortSignal) => requisitar<Sessao>("GET", "/api/sessao", undefined, s),
  estado: (s?: AbortSignal) => requisitar<Estado>("GET", "/api/estado", undefined, s),
  resumoDoDia: (s?: AbortSignal) => requisitar<ResumoDia>("GET", "/api/resumo-do-dia", undefined, s),
  feed: (p: { aba: Aba; tema?: string | null; pagina?: number }, s?: AbortSignal) => {
    const q = new URLSearchParams({ aba: p.aba });
    if (p.tema) q.set("tema", p.tema);
    if (p.pagina && p.pagina > 1) q.set("pagina", String(p.pagina));
    return requisitar<Feed>("GET", `/api/feed?${q.toString()}`, undefined, s);
  },
  dashboard: (s?: AbortSignal) => requisitar<Dashboard>("GET", "/api/dashboard", undefined, s),
  descartados: (pagina = 1, s?: AbortSignal) =>
    requisitar<Descartados>("GET", `/api/relevancia/descartados${pagina > 1 ? `?pagina=${pagina}` : ""}`, undefined, s),
  item: (id: string, s?: AbortSignal) =>
    requisitar<DetalheItem>("GET", `/api/itens/${encodeURIComponent(id)}`, undefined, s),
  reclassificar: (id: string, corpo: Reclassificar) =>
    requisitar<ResultadoDecisao>("POST", `/api/itens/${encodeURIComponent(id)}/reclassificar`, corpo),
  confirmarDescarte: (id: string, corpo: ConfirmarDescarte) =>
    requisitar<ResultadoDecisao>("POST", `/api/itens/${encodeURIComponent(id)}/confirmar-descarte`, corpo),
};
