// Varredura: nenhum <a> das telas principais leva a uma página antiga do servidor (Jinja2) por engano.
// Link interno precisa passar pelo roteador (href "/app…"). Ficam fora da SPA só os downloads de
// arquivo e as páginas que ainda não têm tela React (lista explícita abaixo, para não crescer sem aviso).
import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fixture, instalarApi, renderApp } from "./apoio";
import { rotas003 } from "./fixtures003";

/** Downloads servidos pelo servidor: continuam link comum. */
const DOWNLOADS = [/^\/itens\/[^/]+\/versoes\/[^/]+\/original$/, /^\/acoes\/[^/]+\/evidencias\/[^/]+$/];

/** Páginas do servidor ainda sem tela React (ver util/rotas.ts). Vazia: Perfil, Mapa e Referências já são React. */
const SEM_TELA_REACT: RegExp[] = [];

function permitido(href: string): boolean {
  if (href.startsWith("#")) return true;
  if (/^https?:\/\//i.test(href)) return true;
  if (href === "/app" || /^\/app[/?#]/.test(href)) return true;
  const caminho = href.split(/[?#]/)[0] ?? href;
  return DOWNLOADS.some((re) => re.test(caminho)) || SEM_TELA_REACT.some((re) => re.test(caminho));
}

const TELAS = [
  "/",
  "/painel",
  "/feed",
  "/descartados",
  "/prioridades",
  "/vigencias",
  "/zona-franca",
  "/pendencias/vigencia_nao_identificada",
  "/temas/locacao",
  "/itens/fb92a4f2-1130-4341-8dd4-1ac506c2b06b",
  "/itens/fb92a4f2-1130-4341-8dd4-1ac506c2b06b/texto",
  "/itens/fb92a4f2-1130-4341-8dd4-1ac506c2b06b/texto?versao=12",
  "/revisao",
  "/revisao/705d8dad-084e-4f2f-89c7-3d1d857958c0",
  "/acoes",
  "/acoes/7583f3a2-6783-4b6e-a71b-a51030312fdf",
  "/alertas",
  "/alertas/3092e960-861e-4a1d-b14d-4a2cffbee8d1",
  "/chat",
  "/perfil",
  "/perfil/versoes/2",
  "/perfil/editar/temas",
  "/perfil/editar/exclusoes",
  "/mapa",
  "/mapa/beneficios/zfm_ipi",
  "/referencias",
  "/referencias/enviar",
  "/referencias/cargas/12",
  "/referencias/pendencias",
  "/referencias/tabelas/fornecedores",
  "/auditoria",
];

describe("links internos passam pelo roteador", () => {
  it.each(TELAS)("%s: todo <a href> é rota da SPA, âncora, externo, download ou página listada", async (tela) => {
    instalarApi({ ...rotas003(), "GET /api/temas/locacao": { corpo: fixture("tema_novidades") } });
    const { container } = renderApp(tela);
    await screen.findAllByRole("heading", { level: 1 });
    await waitFor(() => expect(container.querySelector(".estado--carregando")).toBeNull());
    const links = Array.from(container.querySelectorAll("a[href]")).map((a) => a.getAttribute("href") ?? "");
    expect(links.length).toBeGreaterThan(0);
    expect(links.filter((h) => !permitido(h))).toEqual([]);
  });
});
