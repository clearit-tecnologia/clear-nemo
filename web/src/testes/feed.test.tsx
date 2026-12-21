import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Feed } from "../api/modelos";
import { fixture, instalarApi, renderApp, semViolacoes } from "./apoio";

async function cartoesPrincipais() {
  const lista = await screen.findByRole("list", { name: "Itens de relevância alta e média" });
  return within(lista).getAllByRole("article");
}

describe("Feed", () => {
  it("cada cartão mostra relevância, prazo, título, razões (a principal em destaque) e a fonte", async () => {
    instalarApi();
    renderApp("/feed");
    const [primeiro] = await cartoesPrincipais();
    const c = within(primeiro!);
    expect(c.getByText("Alta")).toBeTruthy();
    expect(c.getByText("Vigência em 30/11/2026 · prazo vencido")).toBeTruthy();
    expect(
      c.getByRole("heading", {
        name: "CGIBS cria apuração assistida do IBS; ajuste vai até o dia 20 do mês seguinte. Documento oficial: Resolução CGIBS nº 38/2026 — apuração assistida do IBS",
      }),
    ).toBeTruthy();
    expect(c.getByText("Por que você precisa ver")).toBeTruthy();
    const principal = c.getByText("Prazo vencido em 30/11; rebaixar exige revisão");
    expect(principal.classList.contains("razao-principal")).toBe(true);
    expect(c.getByText("Trata de IBS")).toBeTruthy();
    expect(c.getByText(/CGIBS — Resoluções/)).toBeTruthy();
    expect(c.getByText("Esta Resolução entra em vigor em 30/11/2026.").classList.contains("trecho-fonte")).toBe(true);
  });

  it("com manchete da IA: manchete em destaque, título oficial secundário, impacto e selo de IA", async () => {
    instalarApi();
    renderApp("/feed");
    const [primeiro] = await cartoesPrincipais();
    const c = within(primeiro!);
    const titulo = primeiro!.querySelector("h2")!;
    const manchete = c.getByText("CGIBS cria apuração assistida do IBS; ajuste vai até o dia 20 do mês seguinte");
    expect(manchete.classList.contains("titulo-item__manchete")).toBe(true);
    const oficial = c.getByText("Resolução CGIBS nº 38/2026 — apuração assistida do IBS");
    expect(oficial.classList.contains("titulo-item__oficial")).toBe(true);
    expect(oficial.classList.contains("trecho-fonte")).toBe(true);
    // A manchete vem antes do título oficial, os dois dentro do mesmo link do item.
    expect(manchete.compareDocumentPosition(oficial) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const link = within(titulo).getByRole("link", {
      name: "CGIBS cria apuração assistida do IBS; ajuste vai até o dia 20 do mês seguinte. Documento oficial: Resolução CGIBS nº 38/2026 — apuração assistida do IBS",
    });
    expect(link.getAttribute("href")).toBe("/app/itens/ceacefe1-0d20-516c-adfd-ad386e85a6f2");
    expect(link.getAttribute("aria-describedby")).toBe(c.getByText("Resumo gerado pela IA").id);
    expect(c.getByText("Impacto para a ClearIT")).toBeTruthy();
    expect(c.getByText(/^Muda a rotina de apuração da ClearIT/)).toBeTruthy();
    // O cartão não mostrava presumido: uma referência ao presumido da manchete.
    expect(primeiro!.querySelectorAll('[data-presumido="fis-d004-manchete-ia"]').length).toBe(1);
    // Relevância e razões continuam.
    expect(c.getByText("Alta")).toBeTruthy();
    expect(c.getByText("Prazo vencido em 30/11; rebaixar exige revisão")).toBeTruthy();
  });

  it("sem manchete o cartão fica como antes (título oficial em destaque, sem selo de IA)", async () => {
    instalarApi();
    renderApp("/feed");
    const [, segundo] = await cartoesPrincipais();
    const c = within(segundo!);
    const f = fixture<Feed>("feed_governo");
    expect(c.getByRole("heading", { name: f.principais[1]!.titulo })).toBeTruthy();
    expect(c.queryByText("Resumo gerado pela IA")).toBeNull();
    expect(c.queryByText("Impacto para a ClearIT")).toBeNull();
    expect(segundo!.querySelector(".titulo-item__manchete")).toBeNull();
  });

  it("impacto sem manchete: título oficial em destaque e impacto rotulado; presumido não duplica", async () => {
    const f = fixture<Feed>("feed_governo");
    const b = f.principais[1]!;
    f.principais[1] = {
      ...b,
      manchete: null,
      impacto: "Contratos de locação passam a exigir recolhimento segregado.",
      manchete_origem: "IA",
      presumidos: ["fis-outro"],
    };
    instalarApi({ "GET /api/feed": { corpo: f } });
    renderApp("/feed");
    const [, segundo] = await cartoesPrincipais();
    const c = within(segundo!);
    expect(c.getByRole("heading", { name: b.titulo })).toBeTruthy();
    expect(c.getByText("Resumo gerado pela IA")).toBeTruthy();
    expect(c.getByText("Contratos de locação passam a exigir recolhimento segregado.")).toBeTruthy();
    expect(segundo!.querySelectorAll(".etiqueta--presumido").length).toBe(1);
    expect(segundo!.querySelector('[data-presumido="fis-d004-manchete-ia"]')).toBeNull();
  });

  it("'O que fazer' segue o estado do diagnóstico", async () => {
    instalarApi();
    renderApp("/feed");
    const cartoes = await cartoesPrincipais();
    expect(within(cartoes[0]!).getByRole("link", { name: "Revisar diagnóstico" }).getAttribute("href")).toBe(
      "/app/revisao/5a0487e4-5ffb-4e54-9893-2f07089cff99",
    );
    expect(within(cartoes[1]!).getByRole("link", { name: "Abrir" }).getAttribute("href")).toBe(
      "/app/itens/e643200d-f4c0-57cb-912c-c5658f8b7780",
    );
    expect(within(cartoes[2]!).getByRole("link", { name: "Ver ações" }).getAttribute("href")).toBe("/app/acoes");
  });

  it("a Sugestão da IA é discreta (recolhida) e não muda a ordem da API", async () => {
    const f = fixture<Feed>("feed_governo");
    instalarApi();
    renderApp("/feed");
    const cartoes = await cartoesPrincipais();
    expect(cartoes.map((a) => a.querySelector("h2 .trecho-fonte")?.textContent)).toEqual(f.principais.map((i) => i.titulo));
    const sug = cartoes[0]!.querySelector("details.sugestao-ia") as HTMLDetailsElement;
    expect(sug.open).toBe(false);
    expect(within(sug).getByText("Sugestão da IA")).toBeTruthy();
  });

  it("o bloco de relevância baixa vem recolhido", async () => {
    instalarApi();
    renderApp("/feed");
    const resumo = await screen.findByText((_, el) => el?.tagName === "SUMMARY" && el.textContent === "Relevância baixa (3)");
    const bloco = resumo.closest("details") as HTMLDetailsElement;
    expect(bloco.open).toBe(false);
    expect(within(bloco).getAllByRole("article").every((a) => a.classList.contains("cartao--compacta"))).toBe(true);
  });

  it("abas Governo/Mercado e filtro de tema mudam a consulta", async () => {
    const { chamadas } = instalarApi();
    renderApp("/feed");
    await cartoesPrincipais();
    const abas = screen.getByRole("navigation", { name: "Origem das fontes" });
    expect(within(abas).getByRole("link", { name: /Governo/ }).getAttribute("aria-current")).toBe("page");

    await userEvent.selectOptions(screen.getByLabelText("Tema"), "locacao");
    await userEvent.click(screen.getByRole("button", { name: "Aplicar" }));
    await waitFor(() => expect(chamadas.some((c) => c.url === "/api/feed?aba=governo&tema=locacao")).toBe(true));

    await userEvent.click(within(abas).getByRole("link", { name: /Mercado/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url === "/api/feed?aba=mercado&tema=locacao")).toBe(true));
  });

  it("filtros por fonte, relevância e efeito (CA008-22, CA008-14); efeito só no Governo", async () => {
    const { chamadas } = instalarApi();
    renderApp("/feed");
    await cartoesPrincipais();
    await userEvent.selectOptions(screen.getByLabelText("Fonte"), "cgibs-resolucoes");
    await userEvent.selectOptions(screen.getByLabelText("Relevância"), "alta");
    await userEvent.selectOptions(screen.getByLabelText("Efeito (diagnóstico aprovado)"), "a_avaliar");
    await userEvent.click(screen.getByRole("button", { name: "Aplicar" }));
    const esperado = "/api/feed?aba=governo&fonte=cgibs-resolucoes&relevancia=alta&efeito=a_avaliar";
    await waitFor(() => expect(chamadas.some((c) => c.url === esperado)).toBe(true));

    await userEvent.click(within(screen.getByRole("navigation", { name: "Origem das fontes" })).getByRole("link", { name: /Mercado/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url === "/api/feed?aba=mercado&relevancia=alta")).toBe(true));
    expect(screen.queryByLabelText("Efeito (diagnóstico aprovado)")).toBeNull();
  });

  it("efeito do aprovado com pendências, proposição do Congresso e ato oficial do complementar", async () => {
    const f = fixture<Feed>("feed_governo");
    const [a, b, c] = f.principais;
    f.principais = [
      { ...a!, efeito: "a_avaliar", pendencias_efeito: ["Confirmar a base de cálculo"] },
      {
        ...b!,
        papel: "complementar",
        natureza: "proposicao",
        ato_oficial: "buscando",
        congresso: { situacao: "Aguardando sanção", evento: "Aprovado em plenário", evento_em: "2026-12-10T15:00:00Z" },
      },
      { ...c!, papel: "complementar", natureza: "manchete", ato_oficial: "encontrado", ato_oficial_item_id: "abc" },
    ];
    instalarApi({ "GET /api/feed": { corpo: f } });
    renderApp("/feed");
    const [efeito, proposicao, noticia] = await cartoesPrincipais();
    const e = within(efeito!);
    expect(e.getByText("Efeito (diagnóstico aprovado):").parentElement?.textContent).toContain("A avaliar");
    expect(e.getByText("Confirmar a base de cálculo")).toBeTruthy();
    const p = within(proposicao!);
    expect(p.getByText("Congresso — ainda não é norma")).toBeTruthy();
    expect(p.getByText("Aguardando sanção").classList.contains("trecho-fonte")).toBe(true);
    expect(p.getByText("Aprovado em plenário")).toBeTruthy();
    expect(p.getByText(/Fonte complementar — não fundamenta diagnóstico/).textContent).toContain("Buscando o ato oficial");
    expect(within(noticia!).getByRole("link", { name: "Ato oficial encontrado" }).getAttribute("href")).toBe("/app/itens/abc");
  });

  it("contagens por relevância em chips e abas como controle segmentado", async () => {
    instalarApi();
    renderApp("/feed");
    const contagens = await screen.findByRole("list", { name: "Itens por relevância" });
    expect(within(contagens).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["6 alta", "3 média", "3 baixa", "1 sinalização de prazo"]);
    expect(screen.getByRole("navigation", { name: "Origem das fontes" }).classList.contains("segmentado")).toBe(true);
  });

  it("paginação com links de página", async () => {
    const f = fixture<Feed>("feed_governo");
    f.paginacao = { ...f.paginacao, pagina: 2, paginas: 3, tem_anterior: true, tem_proxima: true, total: 50 };
    instalarApi({ "GET /api/feed": { corpo: f } });
    renderApp("/feed?pagina=2");
    const nav = await screen.findByRole("navigation", { name: "Páginas das novidades" });
    expect(within(nav).getByText("Página 2 de 3")).toBeTruthy();
    expect(within(nav).getByRole("link", { name: "Próxima página" }).getAttribute("href")).toBe("/app/feed?pagina=3");
    expect(within(nav).getByRole("link", { name: "Página anterior" }).getAttribute("href")).toBe("/app/feed");
  });

  it("filtros aplicados ficam visíveis acima da lista; cada um sai sozinho e “Limpar filtros” zera", async () => {
    const f = fixture<Feed>("feed_governo");
    const tema = f.temas[0]!;
    const { container } = (instalarApi(), renderApp(`/feed?tema=${tema.codigo}&relevancia=alta`));
    await cartoesPrincipais();
    const status = screen.getByText("Filtros aplicados:").closest(".filtros-ativos") as HTMLElement;
    const rel = within(status).getByRole("link", { name: "Remover o filtro Relevância: Alta" });
    expect(rel.getAttribute("href")).toBe(`/app/feed?tema=${tema.codigo}`);
    const t = within(status).getByRole("link", { name: `Remover o filtro Tema: ${tema.nome}` });
    expect(t.getAttribute("href")).toBe("/app/feed?relevancia=alta");
    const filtros = screen.getByRole("search", { name: "Filtrar as novidades" });
    expect(within(filtros).getByRole("link", { name: "Limpar filtros" }).getAttribute("href")).toBe("/app/feed");
    // Os filtros ficam agrupados numa coluna lateral, com o estado escolhido no select.
    expect((within(filtros).getByLabelText("Relevância") as HTMLSelectElement).value).toBe("alta");
    expect(filtros.closest("aside")).toBeTruthy();
    await semViolacoes(container);
  });

  it("sem filtro, não há barra de filtros aplicados nem “Limpar filtros”", async () => {
    instalarApi();
    renderApp("/feed");
    await cartoesPrincipais();
    expect(screen.queryByText("Filtros aplicados:")).toBeNull();
    expect(screen.queryByRole("link", { name: "Limpar filtros" })).toBeNull();
  });

  it("título e menu usam o nome de negócio “Novidades”", async () => {
    instalarApi();
    renderApp("/feed");
    expect(await screen.findByRole("heading", { level: 1, name: "Novidades" })).toBeTruthy();
    await waitFor(() => expect(document.title).toBe("Novidades · Nemo"));
  });

  it("axe sem violações (fechado e aberto)", async () => {
    instalarApi();
    const { container } = renderApp("/feed");
    await cartoesPrincipais();
    await screen.findByText("Ainda sem coleta concluída");
    await semViolacoes(container);
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    await semViolacoes(container);
  });
});
