// Os href da API apontam para as rotas do servidor (/itens/…, /revisao/…, /acoes/…, /alertas…).
// Todas as telas já têm versão React: o href vira rota da SPA (basename /app). O que não tem tela
// (download de evidência, por exemplo) continua como link comum do servidor.

export type Destino = { tipo: "spa"; para: string } | { tipo: "pagina"; href: string } | { tipo: "externo"; href: string };

const ROTAS_SPA: ReadonlyArray<[RegExp, (m: RegExpExecArray) => string]> = [
  [/^\/itens\/([^/]+)\/?$/, (m) => `/itens/${m[1]}`],
  [/^\/feed\/?$/, () => "/feed"],
  [/^\/relevancia\/descartados\/?$/, () => "/descartados"],
  [/^\/revisao\/?$/, () => "/revisao"],
  [/^\/revisao\/diagnosticos\/([^/]+)\/?$/, (m) => `/revisao/${m[1]}`],
  [/^\/revisao\/([^/]+)\/gerar-acoes\/?$/, (m) => `/revisao/${m[1]}/gerar-acoes`],
  [/^\/revisao\/([^/]+)\/?$/, (m) => `/revisao/${m[1]}`],
  [/^\/acoes\/?$/, () => "/acoes"],
  [/^\/acoes\/([^/]+)\/?$/, (m) => `/acoes/${m[1]}`],
  [/^\/alertas\/?$/, () => "/alertas"],
  [/^\/alertas\/([^/]+)\/?$/, (m) => `/alertas/${m[1]}`],
  [/^\/chat\/?$/, () => "/chat"],
];

export function destino(href: string): Destino {
  if (!href.startsWith("/") || href.startsWith("//") || href.startsWith("/\\")) return { tipo: "externo", href };
  const url = new URL(href, "http://painel.local");
  if (url.pathname === "/app" || url.pathname.startsWith("/app/")) {
    return { tipo: "spa", para: url.pathname.slice(4) + url.search || "/" };
  }
  if (url.pathname === "/" && !url.search) return { tipo: "spa", para: "/painel" };
  for (const [re, para] of ROTAS_SPA) {
    const m = re.exec(url.pathname);
    if (m) return { tipo: "spa", para: para(m) + url.search + url.hash };
  }
  return { tipo: "pagina", href };
}

/** Link vindo de conteúdo (blocos de alerta): só caminho do painel (`/...`) ou `https://`. */
export function hrefSeguro(href: string | null | undefined): string | null {
  if (!href) return null;
  if (href.startsWith("/") && !href.startsWith("//") && !href.startsWith("/\\")) return href;
  if (/^https:\/\/[^\s/]/i.test(href)) return href;
  return null;
}
