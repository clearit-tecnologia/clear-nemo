// Apoio aos testes: fixtures da API (tests/fixtures/api/*.json), fetch simulado, render com roteador e axe.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi, expect } from "vitest";
import { axe } from "vitest-axe";
import { App } from "../App";

// No jsdom, import.meta.url não é file:; os testes rodam a partir de web/ (raiz do Vite).
const PASTA = resolve(process.cwd(), "../tests/fixtures/api") + "/";

export function fixture<T = unknown>(nome: string): T {
  return JSON.parse(readFileSync(`${PASTA}${nome}.json`, "utf8")) as T;
}

export type Resposta = { status?: number; corpo: unknown };
export type Chamada = { metodo: string; url: string; cabecalhos: Record<string, string>; corpo: unknown };
type Rota = Resposta | ((c: Chamada) => Resposta);

/** Respostas padrão: as fixtures de sucesso. Sobrescreva por "METODO /caminho" (sem query). */
export function rotasPadrao(): Record<string, Rota> {
  return {
    "GET /api/sessao": { corpo: fixture("sessao") },
    "GET /api/estado": { corpo: fixture("estado") },
    "GET /api/resumo-do-dia": { corpo: fixture("resumo_do_dia") },
    "GET /api/feed": { corpo: fixture("feed_governo") },
    "GET /api/itens/:id": { corpo: fixture("item") },
    "GET /api/dashboard": { corpo: fixture("dashboard_leitura") },
    "GET /api/prioridades": { corpo: fixture("pagina_prioridades") },
    "GET /api/vigencias": { corpo: fixture("vigencias") },
    "GET /api/zona-franca": { corpo: fixture("zona_franca") },
    "GET /api/pendencias/:id": { corpo: fixture("pendencia") },
    "GET /api/relevancia/descartados": { corpo: fixture("descartados") },
    "GET /api/revisao": { corpo: fixture("revisao_fila") },
    "GET /api/revisao/:id": { corpo: fixture("revisao_detalhe") },
    "GET /api/revisao/:id/gerar-acoes": { corpo: fixture("revisao_proposta_acoes") },
    "GET /api/acoes": { corpo: fixture("acoes") },
    "GET /api/acoes/:id": { corpo: fixture("acao") },
    "GET /api/alertas": { corpo: fixture("alertas") },
    "GET /api/alertas/:id": { corpo: fixture("alerta") },
    "GET /api/chat/historico": { corpo: fixture("chat_historico") },
    "GET /api/sessao/entrada": { corpo: fixture("entrada") },
  };
}

export function instalarApi(extra: Record<string, Rota> = {}) {
  const rotas = { ...rotasPadrao(), ...extra };
  const chamadas: Chamada[] = [];
  const fetchFalso = vi.fn(async (entrada: RequestInfo | URL, init?: RequestInit) => {
    const url = String(entrada);
    const metodo = (init?.method ?? "GET").toUpperCase();
    const cabecalhos = { ...((init?.headers as Record<string, string>) ?? {}) };
    const corpo =
      typeof init?.body === "string"
        ? JSON.parse(init.body)
        : init?.body instanceof FormData
          ? Object.fromEntries(init.body.entries())
          : undefined;
    const c: Chamada = { metodo, url, cabecalhos, corpo };
    chamadas.push(c);
    const caminho = url.split("?")[0] ?? url;
    const chave = `${metodo} ${caminho}`;
    const generica = `${metodo} ${caminho.replace(/^\/api\/(itens|revisao|acoes|alertas|pendencias)\/[^/]+/, "/api/$1/:id")}`;
    const rota = rotas[chave] ?? rotas[generica];
    if (!rota) return new Response(JSON.stringify({ erro: "nao_encontrado", mensagem: "Sem mock." }), { status: 404 });
    const r = typeof rota === "function" ? rota(c) : rota;
    return new Response(JSON.stringify(r.corpo), {
      status: r.status ?? 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchFalso);
  return { chamadas, fetchFalso };
}

/** Renderiza o app inteiro (sessão + casca + rota) em `caminho` relativo a /app. */
export function renderApp(caminho = "/") {
  return render(
    <MemoryRouter basename="/app" initialEntries={[`/app${caminho === "/" ? "" : caminho}`]}>
      <App />
    </MemoryRouter>,
  );
}

/** axe sem violações (color-contrast não roda no jsdom; o contraste é conferido em contraste.test.ts). */
export async function semViolacoes(elemento: Element) {
  const r = await axe(elemento, { rules: { "color-contrast": { enabled: false } } });
  const resumo = r.violations.map((v) => `${v.id}: ${v.help} → ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
  expect(resumo).toEqual([]);
}

/** Texto visível fora de `.trecho-fonte` (o que o sistema escreve). */
export function textoDoSistema(elemento: Element): string {
  const copia = elemento.cloneNode(true) as Element;
  copia.querySelectorAll(".trecho-fonte").forEach((n) => n.remove());
  return copia.textContent ?? "";
}
