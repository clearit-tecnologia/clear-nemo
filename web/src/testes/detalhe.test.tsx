import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { DetalheItem } from "../api/modelos";
import { fixture, instalarApi, renderApp, semViolacoes } from "./apoio";

const ID = "ceacefe1-0d20-516c-adfd-ad386e85a6f2";
const POST = `POST /api/itens/${ID}/reclassificar`;
const NOTA = "Documento fictício da demonstração: não existe no site oficial.";

/** A fixture usa endereços fictícios da demonstração (.invalid); aqui, endereços reais. */
function comUrlsReais(): DetalheItem {
  const d = fixture<DetalheItem>("item");
  return {
    ...d,
    url_documento: "https://www.gov.br/cgibs/resolucoes/15-apuracao-assistida",
    item: { ...d.item, url_fonte: "https://www.gov.br/cgibs/noticias/15-apuracao-assistida" },
  };
}

describe("Detalhe do item", () => {
  it("cartão grande no topo, motivos, classificação e histórico recolhidos", async () => {
    instalarApi();
    renderApp(`/itens/${ID}`);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Resolução CGIBS nº 38/2026 — apuração assistida do IBS" }),
    ).toBeTruthy();
    expect(screen.getByText("Prazo vencido em 30/11; rebaixar exige revisão")).toBeTruthy();
    expect(screen.getByText(/CGIBS — Resoluções/)).toBeTruthy();
    for (const t of ["Motivos da relevância (2)", "Classificação do documento", "Histórico de avaliações (1)"]) {
      expect((screen.getByText(t).closest("details") as HTMLDetailsElement).open).toBe(false);
    }
    expect(screen.getByText("vigencia_proxima/RN22@relevancia-1")).toBeTruthy();
  });

  it("a abertura traz título, relevância, prazo e fonte; o cartão grande traz por que, o que fazer e trechos", async () => {
    instalarApi();
    const { container } = renderApp(`/itens/${ID}`);
    const h1 = await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS nº 38/ });
    const abertura = h1.closest(".abertura") as HTMLElement;
    expect(within(abertura).getByText("Alta")).toBeTruthy();
    expect(within(abertura).getByText("Vigência em 30/11/2026 · prazo vencido")).toBeTruthy();
    expect(within(abertura).getByRole("link", { name: "Ver o documento no painel" })).toBeTruthy();
    const cartao = screen.getByRole("article", { name: /Resolução CGIBS nº 38/ });
    expect(within(cartao).getByText("Por que você precisa ver")).toBeTruthy();
    expect(within(cartao).getByRole("link", { name: "Revisar diagnóstico" })).toBeTruthy();
    expect(within(cartao).getByText("Esta Resolução entra em vigor em 30/11/2026.")).toBeTruthy();
    expect(container.querySelectorAll(".divulgacao--cartao")).toHaveLength(3);
  });

  it("CA008-08: versões arquivadas com hash, captura e original; HTML baixa, PDF abre; diagnóstico com link", async () => {
    instalarApi();
    renderApp(`/itens/${ID}`);
    const secao = (await screen.findByRole("heading", { name: "Documento guardado e diagnóstico" })).closest("section")!;
    const lista = within(secao).getByRole("list", { name: "Versões arquivadas do documento" });
    const itens = within(lista).getAllByRole("listitem");
    expect(itens).toHaveLength(2);
    expect(within(itens[0]!).getByText("Versão 2")).toBeTruthy();
    const d = fixture<DetalheItem>("item");
    expect(within(itens[0]!).getByText(d.origem.versoes[0]!.sha256)).toBeTruthy();
    const baixar = within(itens[0]!).getByRole("link", { name: "Baixar o original arquivado (versão 2)" });
    expect(baixar.getAttribute("href")).toBe(`/itens/${ID}/versoes/12/original`); // rota do servidor, fora da SPA
    expect(within(itens[1]!).getByRole("link", { name: "Abrir o original arquivado (versão 1)" })).toBeTruthy();
    expect(within(secao).getByText(/Aguardando revisão/)).toBeTruthy();
    const diag = within(secao).getByRole("link", { name: "Abrir o diagnóstico" });
    expect(diag.getAttribute("href")).toBe(`/app/revisao/${d.origem.diagnostico!.diagnostico_id}`);
  });

  it("linguagem de negócio: impressão digital e código da regra só em texto secundário/recolhido", async () => {
    instalarApi();
    const { container } = renderApp(`/itens/${ID}`);
    await screen.findByRole("heading", { name: "Documento guardado e diagnóstico" });
    const d = fixture<DetalheItem>("item");
    const hash = screen.getByText(d.origem.versoes[0]!.sha256);
    expect((hash.closest("details") as HTMLDetailsElement).open).toBe(false);
    expect(hash.closest("details")!.querySelector("summary")!.textContent).toContain("Dados para auditoria");
    // Fora dos blocos recolhidos, nada de "Hash", "SHA", "camada" ou "IA (camada".
    const visivel = Array.from(container.querySelectorAll("main"))
      .map((m) => {
        const c = m.cloneNode(true) as HTMLElement;
        c.querySelectorAll("details > :not(summary)").forEach((n) => n.remove());
        return c.textContent ?? "";
      })
      .join(" ");
    expect(visivel).not.toMatch(/Hash|SHA-256|camada/);
    expect(screen.getByRole("link", { name: "Voltar às novidades" }).getAttribute("href")).toBe("/app/feed");
  });

  it("D008-15: o link principal é o documento; url_fonte vira 'Página da fonte'; 'Ler o texto arquivado' abre o visualizador", async () => {
    const d = comUrlsReais();
    instalarApi({ "GET /api/itens/:id": { corpo: d } });
    renderApp(`/itens/${ID}`);
    const h1 = await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS nº 38/ });
    const abertura = h1.closest(".abertura") as HTMLElement;
    expect(within(abertura).queryByText(NOTA)).toBeNull();
    expect(within(abertura).queryByRole("link", { name: "Ver o documento no painel" })).toBeNull();
    const doc = within(abertura).getByRole("link", { name: /Abrir o documento na fonte/ });
    expect(doc.getAttribute("href")).toBe(d.url_documento);
    expect(within(abertura).getByText("Página da fonte")).toBeTruthy();
    const pagina = within(abertura).getByRole("link", { name: /Abrir a página da fonte/ });
    expect(pagina.getAttribute("href")).toBe(d.item.url_fonte);
    // O documento vem antes da página da fonte.
    expect(doc.compareDocumentPosition(pagina) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(abertura).queryByText(/Abrir o texto original/)).toBeNull();
    const ler = within(abertura).getByRole("link", { name: "Ler o texto arquivado" });
    expect(ler.getAttribute("href")).toBe(`/app/itens/${ID}/texto`);
    await userEvent.click(ler);
    expect(await screen.findByRole("note", { name: "Sobre este texto" })).toBeTruthy();
  });

  it("sem url_documento nem texto: só 'Página da fonte', sem 'Ler o texto arquivado'", async () => {
    const d = comUrlsReais();
    instalarApi({ "GET /api/itens/:id": { corpo: { ...d, url_documento: null, texto_href: null } } });
    renderApp(`/itens/${ID}`);
    const h1 = await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS nº 38/ });
    const abertura = h1.closest(".abertura") as HTMLElement;
    expect(within(abertura).queryByRole("link", { name: /Abrir o documento na fonte/ })).toBeNull();
    expect(within(abertura).getByRole("link", { name: /Abrir a página da fonte/ }).getAttribute("href")).toBe(d.item.url_fonte);
    expect(screen.queryByRole("link", { name: "Ler o texto arquivado" })).toBeNull();
  });

  it("endereço fictício (.invalid): 'Ver o documento no painel' leva ao visualizador, sem link externo", async () => {
    const d = fixture<DetalheItem>("item");
    expect(d.item.url_fonte).toMatch(/^https:\/\/demo\.invalid\//);
    // Caso relatado na demo: sem documento nem versões, só a página da fonte fictícia e o texto arquivado.
    instalarApi({ "GET /api/itens/:id": { corpo: { ...d, url_documento: null } } });
    const { container } = renderApp(`/itens/${ID}`);
    const h1 = await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS nº 38/ });
    const abertura = h1.closest(".abertura") as HTMLElement;
    const ver = within(abertura).getByRole("link", { name: "Ver o documento no painel" });
    expect(ver.getAttribute("href")).toBe(`/app/itens/${ID}/texto`);
    expect(within(abertura).getByText(NOTA)).toBeTruthy();
    expect(within(abertura).getByText("Página da fonte")).toBeTruthy();
    expect(within(abertura).queryByRole("link", { name: /Abrir a página da fonte|Abrir o documento na fonte/ })).toBeNull();
    expect(container.querySelector('a[href*="demo.invalid"]')).toBeNull();
    await screen.findByText("Ainda sem coleta concluída");
    await semViolacoes(container);
    await userEvent.click(ver);
    expect(await screen.findByRole("note", { name: "Sobre este texto" })).toBeTruthy();
  });

  it("endereço fictício sem texto arquivado: só a nota, sem link", async () => {
    const d = fixture<DetalheItem>("item");
    instalarApi({ "GET /api/itens/:id": { corpo: { ...d, texto_href: null } } });
    const { container } = renderApp(`/itens/${ID}`);
    const h1 = await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS nº 38/ });
    const abertura = h1.closest(".abertura") as HTMLElement;
    expect(within(abertura).getByText("Documento")).toBeTruthy();
    expect(within(abertura).getByText(NOTA)).toBeTruthy();
    expect(within(abertura).queryByRole("link", { name: "Ver o documento no painel" })).toBeNull();
    expect(container.querySelector('a[href*=".invalid"]')).toBeNull();
  });

  it("Origem: 'Ler o texto' por versão quando há texto_href", async () => {
    instalarApi();
    renderApp(`/itens/${ID}`);
    const lista = await screen.findByRole("list", { name: "Versões arquivadas do documento" });
    const itens = within(lista).getAllByRole("listitem");
    const ler = within(itens[0]!).getByRole("link", { name: "Ler o texto (versão 2)" });
    expect(ler.getAttribute("href")).toBe(`/app/itens/${ID}/texto?versao=12`);
    expect(within(itens[1]!).queryByRole("link", { name: /Ler o texto/ })).toBeNull();
    expect(within(itens[1]!).getByRole("link", { name: "Abrir o original arquivado (versão 1)" })).toBeTruthy();
  });

  it("sem documento arquivado nem diagnóstico, a seção explica", async () => {
    const d = fixture<DetalheItem>("item");
    instalarApi({ "GET /api/itens/:id": { corpo: { ...d, origem: { versoes: [], diagnostico: null } } } });
    renderApp(`/itens/${ID}`);
    expect(await screen.findByText(/Sem documento arquivado/)).toBeTruthy();
    expect(screen.getByText(/ainda não há diagnóstico para este item/)).toBeTruthy();
  });

  it("o formulário exige relevância e justificativa antes de enviar", async () => {
    const { chamadas } = instalarApi();
    renderApp(`/itens/${ID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Reclassificar" }));
    expect(screen.getByText("Escolha a nova relevância.")).toBeTruthy();
    expect(screen.getByText("A justificativa é obrigatória.")).toBeTruthy();
    expect(screen.getByLabelText("Justificativa").getAttribute("aria-invalid")).toBe("true");
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("envia o CSRF e o numero_base, e mostra a mensagem de sucesso", async () => {
    const novo = fixture<DetalheItem>("item");
    novo.avaliacao = { ...novo.avaliacao, numero: 2, relevancia_final: "media" };
    novo.item = { ...novo.item, relevancia: "media" };
    const { chamadas } = instalarApi({ [POST]: { corpo: { mensagem: "Relevância alterada para média.", item: novo } } });
    renderApp(`/itens/${ID}`);
    await userEvent.click(await screen.findByLabelText(/^Média/));
    await userEvent.type(screen.getByLabelText("Justificativa"), "Tema já tratado no contrato vigente.");
    await userEvent.click(screen.getByRole("button", { name: "Reclassificar" }));

    expect(await screen.findByText("Relevância alterada para média.")).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe(`/api/itens/${ID}/reclassificar`);
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual(fixture("corpo_reclassificar"));
    await waitFor(() => expect(screen.getAllByText(/avaliação nº 2/).length).toBeGreaterThan(0));
  });

  it("409 diz que o item mudou e oferece recarregar", async () => {
    const { chamadas } = instalarApi({ [POST]: { status: 409, corpo: fixture("erro_conflito") } });
    renderApp(`/itens/${ID}`);
    await userEvent.click(await screen.findByLabelText(/^Baixa/));
    await userEvent.type(screen.getByLabelText("Justificativa"), "Justificativa suficiente.");
    await userEvent.click(screen.getByRole("button", { name: "Reclassificar" }));
    const alerta = await screen.findByRole("alert");
    expect(within(alerta).getByText(/O item mudou desde que você o abriu/)).toBeTruthy();
    const antes = chamadas.filter((c) => c.url === `/api/itens/${ID}`).length;
    await userEvent.click(within(alerta).getByRole("button", { name: "Recarregar o item" }));
    await waitFor(() => expect(chamadas.filter((c) => c.url === `/api/itens/${ID}`).length).toBe(antes + 1));
  });

  it("422 mostra o erro do campo vindo do servidor", async () => {
    instalarApi({ [POST]: { status: 422, corpo: fixture("erro_validacao") } });
    renderApp(`/itens/${ID}`);
    await userEvent.click(await screen.findByLabelText(/^Baixa/));
    await userEvent.type(screen.getByLabelText("Justificativa"), "1234567890");
    await userEvent.click(screen.getByRole("button", { name: "Reclassificar" }));
    expect(await screen.findByText("A justificativa precisa de pelo menos 10 caracteres.")).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Justificativa")));
  });

  it("sem a permissão, não há formulário", async () => {
    const s = { ...fixture<Record<string, unknown>>("sessao"), perfil: "leitura", permissoes: ["ver"] };
    instalarApi({ "GET /api/sessao": { corpo: s } });
    renderApp(`/itens/${ID}`);
    await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS nº 38/ });
    expect(screen.queryByRole("button", { name: "Reclassificar" })).toBeNull();
  });

  it("com manchete da IA: a abertura destaca a manchete, o título oficial fica abaixo e o impacto é rotulado", async () => {
    const d = fixture<DetalheItem>("item");
    d.item = {
      ...d.item,
      manchete: "CGIBS cria apuração assistida do IBS; ajuste vai até o dia 20",
      impacto: "Muda a rotina de apuração da ClearIT.",
      manchete_origem: "IA",
    };
    instalarApi({ "GET /api/itens/:id": { corpo: d } });
    const { container } = renderApp(`/itens/${ID}`);
    const h1 = await screen.findByRole("heading", {
      level: 1,
      name: "CGIBS cria apuração assistida do IBS; ajuste vai até o dia 20. Documento oficial: Resolução CGIBS nº 38/2026 — apuração assistida do IBS",
    });
    const abertura = h1.closest(".abertura") as HTMLElement;
    const selo = within(abertura).getByText("Resumo gerado pela IA");
    expect(h1.getAttribute("aria-describedby")).toBe(selo.id);
    expect(within(abertura).getByText("Impacto para a ClearIT")).toBeTruthy();
    expect(within(abertura).getByText("Muda a rotina de apuração da ClearIT.")).toBeTruthy();
    expect(within(abertura).getByText("Alta")).toBeTruthy();
    expect(document.title).toContain("Resolução CGIBS nº 38/2026");
    await screen.findByText("Ainda sem coleta concluída");
    await semViolacoes(container);
  });

  it("404 mostra 'Não encontrado'", async () => {
    instalarApi({ "GET /api/itens/:id": { status: 404, corpo: { erro: "nao_encontrado", mensagem: "Item não encontrado." } } });
    renderApp("/itens/inexistente");
    expect(await screen.findByText("Item não encontrado.")).toBeTruthy();
  });

  it("axe sem violações (fechado, aberto e com erros no formulário)", async () => {
    instalarApi();
    const { container } = renderApp(`/itens/${ID}`);
    await screen.findByRole("button", { name: "Reclassificar" });
    await screen.findByText("Ainda sem coleta concluída");
    await semViolacoes(container);
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    await userEvent.click(screen.getByRole("button", { name: "Reclassificar" }));
    await semViolacoes(container);
  });
});
