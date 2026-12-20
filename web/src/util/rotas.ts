// Os href da API apontam para as rotas do servidor (/itens/…, /revisao/…, /acoes/…, /alertas…).
// O href com tela React vira rota da SPA (basename /app). O que não tem tela continua link comum do
// servidor: downloads (/itens/{id}/versoes/{v}/original, /acoes/{id}/evidencias/{id}) e o Mapa de
// Benefícios (/mapa, /mapa/beneficios/{codigo}), que ainda não tem versão React.

import { caminhoInterno, urlExterna } from "./url";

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
  [/^\/temas\/([^/]+)\/?$/, (m) => `/temas/${m[1]}`],
  [/^\/prioridades\/?$/, () => "/prioridades"],
  [/^\/vigencias\/?$/, () => "/vigencias"],
  [/^\/zona-franca\/?$/, () => "/zona-franca"],
  [/^\/pendencias\/([^/]+)\/?$/, (m) => `/pendencias/${m[1]}`],
];

export function destino(href: string): Destino {
  if (!caminhoInterno(href)) return { tipo: "externo", href };
  const url = new URL(href, "http://painel.local");
  if (url.pathname === "/app" || url.pathname.startsWith("/app/")) {
    return { tipo: "spa", para: url.pathname.slice(4) + url.search || "/" };
  }
  if (url.pathname === "/" && !url.search) return { tipo: "spa", para: "/painel" + url.hash };
  for (const [re, para] of ROTAS_SPA) {
    const m = re.exec(url.pathname);
    if (m) return { tipo: "spa", para: para(m) + url.search + url.hash };
  }
  return { tipo: "pagina", href };
}

/** Link vindo de conteúdo (blocos de alerta): só caminho do painel (`/...`) ou `https://`. */
export function hrefSeguro(href: string | null | undefined): string | null {
  return caminhoInterno(href) ?? urlExterna(href);
}
