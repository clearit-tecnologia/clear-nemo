// Os href da API apontam para as rotas do servidor (/itens/…, /revisao/…, /acoes/…, /alertas).
// O que já tem tela React vira rota da SPA (basename /app); o resto abre a tela Jinja por link comum.

export type Destino = { tipo: "spa"; para: string } | { tipo: "pagina"; href: string } | { tipo: "externo"; href: string };

export function destino(href: string): Destino {
  if (!href.startsWith("/") || href.startsWith("//")) return { tipo: "externo", href };
  const url = new URL(href, "http://painel.local");
  const item = /^\/itens\/([^/]+)\/?$/.exec(url.pathname);
  if (item) return { tipo: "spa", para: `/itens/${item[1]}` };
  if (url.pathname === "/feed") return { tipo: "spa", para: `/feed${url.search}${url.hash}` };
  if (url.pathname === "/relevancia/descartados") return { tipo: "spa", para: `/descartados${url.search}` };
  if (url.pathname === "/" && !url.search) return { tipo: "spa", para: "/painel" };
  if (url.pathname === "/app" || url.pathname.startsWith("/app/")) {
    return { tipo: "spa", para: url.pathname.slice(4) + url.search || "/" };
  }
  return { tipo: "pagina", href };
}

/** Telas Jinja ainda não migradas (abrem por link comum, fora da SPA). */
export const TELAS_ANTIGAS: ReadonlyArray<{ rotulo: string; href: string; permissao?: string }> = [
  { rotulo: "Diagnósticos", href: "/revisao" },
  { rotulo: "Plano de ação", href: "/acoes" },
  { rotulo: "Alertas", href: "/alertas" },
  { rotulo: "Chatbot", href: "/chat", permissao: "usar_chatbot" },
];
