// Os href da API apontam para as rotas do servidor (/itens/…, /revisao/…, /acoes/…, /alertas…, /perfil…,
// /mapa…, /referencias…). O href com tela React vira rota da SPA (basename /app). O que não tem tela continua
// link comum do servidor: só os downloads (/itens/{id}/versoes/{v}/original, /acoes/{id}/evidencias/{id}).

import { caminhoInterno, urlExterna } from "./url";

export type Destino = { tipo: "spa"; para: string } | { tipo: "pagina"; href: string } | { tipo: "externo"; href: string };

const ROTAS_SPA: ReadonlyArray<[RegExp, (m: RegExpExecArray) => string]> = [
  [/^\/itens\/([^/]+)\/?$/, (m) => `/itens/${m[1]}`],
  // Visualizador do texto extraído; a query (?extracao= | ?versao=) e a âncora (#p3) seguem junto
  [/^\/itens\/([^/]+)\/texto\/?$/, (m) => `/itens/${m[1]}/texto`],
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
  // Perfil Fiscal, Mapa de Benefícios e Referências (003); Auditoria (010, ainda em construção)
  [/^\/perfil\/?$/, () => "/perfil"],
  [/^\/perfil\/versoes\/([^/]+)\/?$/, (m) => `/perfil/versoes/${m[1]}`],
  [/^\/perfil\/editar\/([^/]+)\/?$/, (m) => `/perfil/editar/${m[1]}`],
  [/^\/mapa\/?$/, () => "/mapa"],
  [/^\/mapa\/beneficios\/([^/]+)\/?$/, (m) => `/mapa/beneficios/${m[1]}`],
  [/^\/referencias\/?$/, () => "/referencias"],
  [/^\/referencias\/cargas\/?$/, () => "/referencias/enviar"],
  [/^\/referencias\/cargas\/([^/]+)\/?$/, (m) => `/referencias/cargas/${m[1]}`],
  [/^\/referencias\/pendencias\/?$/, () => "/referencias/pendencias"],
  [/^\/referencias\/tabelas\/([^/]+)\/?$/, (m) => `/referencias/tabelas/${m[1]}`],
  [/^\/auditoria\/?$/, () => "/auditoria"],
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
