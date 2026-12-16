import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { DetalheAlerta } from "../api/modelos";
import { fixture, instalarApi, renderApp, semViolacoes } from "./apoio";

const ID = "3092e960-861e-4a1d-b14d-4a2cffbee8d1";

describe("Alertas: lista", () => {
  it("mostra a falha de canal aberta", async () => {
    const aviso = "Falha no envio pelo Teams em 16/12/2026 10:00";
    instalarApi({ "GET /api/alertas": { corpo: { ...fixture<object>("alertas"), falhas_envio: [aviso] } } });
    renderApp("/alertas");
    expect(await screen.findByText(aviso)).toBeTruthy();
  });

  it("mostra não lidos e marca os selecionados como lidos (CSRF e ids)", async () => {
    const { chamadas } = instalarApi({ "POST /api/alertas/marcar-lidos": { corpo: fixture("alertas_marcacao") } });
    const { container } = renderApp("/alertas");
    const lista = await screen.findByRole("region", { name: /alertas/i });
    expect(within(lista).getAllByText("Não lido").length).toBeGreaterThan(1);
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    await semViolacoes(container);

    const caixas = within(lista).getAllByRole("checkbox", { name: /Selecionar/ });
    await userEvent.click(caixas[0]!);
    await userEvent.click(caixas[1]!);
    await userEvent.click(screen.getByRole("button", { name: "Marcar selecionados como lidos (2)" }));
    expect(await screen.findByText(/Alertas marcados como lidos\..*Restam 10 não lidos\./)).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe("/api/alertas/marcar-lidos");
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual(fixture("corpo_marcar_lidos"));
  });

  it("“Marcar todos como lidos” envia ids nulos", async () => {
    const { chamadas } = instalarApi({ "POST /api/alertas/marcar-lidos": { corpo: fixture("alertas_marcacao") } });
    renderApp("/alertas");
    await userEvent.click(await screen.findByRole("button", { name: "Marcar todos como lidos" }));
    await waitFor(() => expect(chamadas.find((c) => c.metodo === "POST")?.corpo).toEqual({ ids: null, filtros: null }));
  });
});

describe("Alertas: detalhe", () => {
  it("renderiza só a partir de corpo_blocos, nunca de corpo_html", async () => {
    const d = fixture<DetalheAlerta>("alerta");
    const injetado = {
      ...d,
      corpo_html: '<p id="injetado">HTML-DO-SERVIDOR</p><img src="x" onerror="alert(1)">',
    };
    instalarApi({ "GET /api/alertas/:id": { corpo: injetado } });
    const { container } = renderApp(`/alertas/${ID}`);
    const corpo = await screen.findByRole("article", { name: "Conteúdo do alerta" });
    expect(within(corpo).getByRole("heading", { level: 2, name: d.corpo_blocos!.titulo })).toBeTruthy();
    expect(within(corpo).getByRole("link", { name: "Abrir o feed" }).getAttribute("href")).toBe("/app/feed");
    expect(within(corpo).getByRole("link", { name: /Ato Conjunto RFB\/CGIBS nº 7\/2026/ }).getAttribute("href")).toBe(
      "/app/itens/f62b1df4-e647-5230-9593-bfdaa7d2dbfb",
    );
    expect(container.textContent).not.toContain("HTML-DO-SERVIDOR");
    expect(container.querySelector("#injetado, img, .alerta-email")).toBeNull();
    await semViolacoes(container);
  });

  it("links dos blocos: só /... ou https://; o resto vira texto", async () => {
    const d = fixture<DetalheAlerta>("alerta");
    const blocos = {
      ...d.corpo_blocos!,
      link: { rotulo: "Clique aqui", href: "javascript:alert(1)" },
      secoes: [
        {
          titulo: "Links",
          paragrafos: [],
          itens: [
            { texto: "Portal oficial", href: "https://www.gov.br/receitafederal", detalhe: null },
            { texto: "Protocolo relativo", href: "//exemplo.invalid/x", detalhe: null },
            { texto: "Dados embutidos", href: "data:text/html,oi", detalhe: null },
          ],
        },
      ],
    };
    instalarApi({ "GET /api/alertas/:id": { corpo: { ...d, corpo_blocos: blocos } } });
    renderApp(`/alertas/${ID}`);
    const corpo = await screen.findByRole("article", { name: "Conteúdo do alerta" });
    expect(within(corpo).getByRole("link", { name: /Portal oficial/ }).getAttribute("href")).toBe("https://www.gov.br/receitafederal");
    for (const t of ["Clique aqui", "Protocolo relativo", "Dados embutidos"]) {
      expect(within(corpo).queryByRole("link", { name: new RegExp(t) })).toBeNull();
      expect(within(corpo).getByText(new RegExp(t))).toBeTruthy();
    }
    expect(corpo.querySelector('[href^="javascript"], [href^="data:"], [href^="//"]')).toBeNull();
  });

  it("sem corpo_blocos mostra o resumo em texto (e ainda ignora corpo_html)", async () => {
    const d = fixture<DetalheAlerta>("alerta");
    instalarApi({ "GET /api/alertas/:id": { corpo: { ...d, corpo_blocos: null, corpo_html: "<b>HTML-DO-SERVIDOR</b>" } } });
    const { container } = renderApp(`/alertas/${ID}`);
    expect(await screen.findByText(d.alerta.resumo!)).toBeTruthy();
    expect(container.textContent).not.toContain("HTML-DO-SERVIDOR");
  });

  it("“Marcar como não lido” envia o POST com CSRF", async () => {
    const { chamadas } = instalarApi({ "POST /api/alertas/:id/nao-lido": { corpo: { mensagem: "Alerta marcado como não lido.", marcados: 1, nao_lidos: 13 } } });
    renderApp(`/alertas/${ID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Marcar como não lido" }));
    await waitFor(() => expect(chamadas.find((c) => c.metodo === "POST")?.url).toBe(`/api/alertas/${ID}/nao-lido`));
    expect(chamadas.find((c) => c.metodo === "POST")!.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
  });

  it("o código-fonte não usa dangerouslySetInnerHTML nem corpo_html", () => {
    const raiz = resolve(process.cwd(), "src");
    const arquivos: string[] = [];
    const andar = (dir: string) => {
      for (const n of readdirSync(dir)) {
        const p = join(dir, n);
        if (statSync(p).isDirectory()) {
          if (n !== "testes" && n !== "tipos") andar(p);
        } else if (/\.tsx?$/.test(n) && n !== "tipos.ts") arquivos.push(p); // tipos.ts é gerado do contrato
      }
    };
    andar(raiz);
    expect(arquivos.length).toBeGreaterThan(10);
    for (const a of arquivos) {
      const s = readFileSync(a, "utf8");
      expect(s, a).not.toMatch(/dangerouslySetInnerHTML|innerHTML|\.corpo_html|\["corpo_html"\]/);
    }
  });
});
