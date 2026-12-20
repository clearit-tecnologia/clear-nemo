import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ResumoDia } from "../api/modelos";
import { fixture, instalarApi, renderApp, semViolacoes } from "./apoio";

describe("Início = Resumo do dia", () => {
  it("mostra a saudação com o primeiro nome da sessão e a janela", async () => {
    instalarApi();
    renderApp("/");
    expect(await screen.findByRole("heading", { level: 1, name: "Boa tarde, Ana." })).toBeTruthy();
    expect(screen.getByText("Nas últimas 24 horas:")).toBeTruthy();
  });

  it("'Desde a sua última visita (…)' quando há visita anterior", async () => {
    const r = { ...fixture<ResumoDia>("resumo_do_dia"), desde_ultima_visita: true };
    instalarApi({ "GET /api/resumo-do-dia": { corpo: r } });
    renderApp("/");
    expect(await screen.findByText(/Desde a sua última visita \(/)).toBeTruthy();
    expect(screen.getByText("06/12/2026 às 16:00")).toBeTruthy();
  });

  it("lista as frases na ordem da API, com por que, ação e urgência em texto", async () => {
    const r = fixture<ResumoDia>("resumo_do_dia");
    instalarApi();
    renderApp("/");
    await screen.findByRole("list", { name: "O que você precisa ver" });
    // Destaque + "Também importante hoje", lidos em sequência, preservam a ordem da API.
    const itens = screen.getAllByRole("article");
    expect(itens.map((a) => a.querySelector(".frase__texto")?.textContent)).toEqual(r.frases.map((f) => f.texto));

    const segunda = itens[1]!;
    expect(within(segunda).getByText("Sem ação cadastrada: verificar se já foi ajustado")).toBeTruthy();
    expect(within(segunda).getByText("Urgente")).toBeTruthy();
    expect(within(segunda).getByRole("link", { name: "Ler e decidir" }).getAttribute("href")).toBe(
      "/app/itens/e643200d-f4c0-57cb-912c-c5658f8b7780",
    );
    // Os href da API (/acoes/…) viram rotas da SPA.
    expect(within(itens[0]!).getByRole("link", { name: "Abrir a ação" }).getAttribute("href")).toBe(
      "/app/acoes/3ed2be66-a007-4a99-b39c-96487b27391d",
    );
    expect(within(itens[0]!).getByRole("link", { name: "Ver o item" }).getAttribute("href")).toBe(
      "/app/itens/54fdfd26-4256-5895-8d6c-a42afde81748",
    );
  });

  it("mais de 3 urgentes: 3 em destaque e o resto em 'Também importante hoje', com cartões compactos", async () => {
    instalarApi();
    renderApp("/");
    const destaque = await screen.findByRole("list", { name: "O que você precisa ver" });
    expect(within(destaque).getAllByRole("article")).toHaveLength(3);
    const tambem = screen.getByRole("region", { name: "Também importante hoje" });
    const compactos = within(tambem).getAllByRole("article");
    expect(compactos).toHaveLength(4);
    expect(compactos.every((a) => a.classList.contains("frase--compacta"))).toBe(true);
  });

  it("até 3 urgentes: tudo numa lista só, sem o grupo extra", async () => {
    const r = fixture<ResumoDia>("resumo_do_dia");
    r.frases = r.frases.slice(0, 3);
    instalarApi({ "GET /api/resumo-do-dia": { corpo: r } });
    renderApp("/");
    await screen.findByRole("list", { name: "O que você precisa ver" });
    expect(screen.queryByRole("region", { name: "Também importante hoje" })).toBeNull();
  });

  it("a abertura resume em números a partir de `contagens`, com chips que levam às telas", async () => {
    instalarApi();
    renderApp("/");
    const numeros = await screen.findByRole("list", { name: "Resumo em números" });
    expect(within(numeros).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "8 assuntos",
      "1 ação atrasada",
      "2 revisões pendentes",
      "6 normas novas de relevância alta",
      "12 alertas não lidos",
    ]);
    expect(within(numeros).getByRole("link", { name: "12 alertas não lidos" }).getAttribute("href")).toBe("/app/alertas?estado=nao_lidos");
    expect(within(numeros).getByRole("link", { name: "2 revisões pendentes" }).getAttribute("href")).toBe(
      "/app/revisao?estado=aguardando_revisao",
    );
  });

  it("fonte e trechos ficam num disclosure, com a citação literal marcada", async () => {
    instalarApi();
    renderApp("/");
    const lista = await screen.findByRole("list", { name: "O que você precisa ver" });
    const segunda = within(lista).getAllByRole("article")[1]!;
    const detalhes = segunda.querySelector("details")!;
    expect(detalhes.open).toBe(false);
    await userEvent.click(within(segunda).getByText("Fonte e trechos"));
    expect(detalhes.open).toBe(true);
    expect(within(segunda).getByText("CGIBS — Resoluções")).toBeTruthy();
    // Endereço fictício da demonstração (.invalid): sem link externo, só a nota.
    expect(within(segunda).queryByRole("link", { name: /Abrir a página da fonte/ })).toBeNull();
    expect(segunda.querySelector('a[href*=".invalid"]')).toBeNull();
    expect(within(segunda).getByText("Documento fictício da demonstração: não existe no site oficial.")).toBeTruthy();
    const trecho = within(segunda).getByText("Esta Resolução entra em vigor em 10/12/2026.");
    expect(trecho.classList.contains("trecho-fonte")).toBe(true);
  });

  it("'Ver tudo' quando há mais; sem presumidos, sem rodapé (janela do DSH-12 definida em 15/12/2026)", async () => {
    instalarApi();
    renderApp("/");
    expect(await screen.findByText(/Mostrando 7 de 8 assuntos/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ver tudo" }).getAttribute("href")).toBe("/app?todas=1");
    expect(screen.queryByRole("complementary", { name: "Valores presumidos" })).toBeNull();
  });

  it("presumido devolvido pela API aparece no rodapé", async () => {
    const r = { ...fixture<ResumoDia>("resumo_do_dia"), presumidos: [{ id: "exemplo-x", descricao: "Valor de exemplo" }] };
    instalarApi({ "GET /api/resumo-do-dia": { corpo: r } });
    renderApp("/");
    const pres = await screen.findByRole("complementary", { name: "Valores presumidos" });
    expect(within(pres).getByText("Presumido · aguardando validação fiscal")).toBeTruthy();
  });

  it("'Ver tudo' pede ?todas=1 e oferece voltar aos principais", async () => {
    const { chamadas } = instalarApi();
    renderApp("/");
    await userEvent.click(await screen.findByRole("link", { name: "Ver tudo" }));
    expect(await screen.findByRole("link", { name: "Mostrar só os principais" })).toBeTruthy();
    expect(chamadas.some((c) => c.url === "/api/resumo-do-dia?todas=1")).toBe(true);
    expect(screen.queryByRole("link", { name: "Ver tudo" })).toBeNull();
  });

  it("sem frases mostra o vazio_texto", async () => {
    const r = { ...fixture<ResumoDia>("resumo_do_dia"), frases: [], ha_mais: false, total_frases: 0, vazio_texto: "Nada novo desde ontem." };
    instalarApi({ "GET /api/resumo-do-dia": { corpo: r } });
    renderApp("/");
    expect(await screen.findByText("Nada novo desde ontem.")).toBeTruthy();
  });

  it("erro do servidor aparece em região de alerta, com tentar de novo", async () => {
    instalarApi({ "GET /api/resumo-do-dia": { status: 500, corpo: { erro: "interno", mensagem: "Falha interna." } } });
    renderApp("/");
    const alerta = await screen.findByRole("alert");
    expect(within(alerta).getByText("Falha interna.")).toBeTruthy();
    expect(within(alerta).getByRole("button", { name: "Tentar de novo" })).toBeTruthy();
  });

  it("axe sem violações (resumo fechado e com disclosures abertos)", async () => {
    instalarApi();
    const { container } = renderApp("/");
    await screen.findByRole("list", { name: "O que você precisa ver" });
    await screen.findByText("Ainda sem coleta concluída");
    await semViolacoes(container);
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    await semViolacoes(container);
  });
});
