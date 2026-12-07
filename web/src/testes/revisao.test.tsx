import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { DetalheRevisao } from "../api/modelos";
import { fixture, instalarApi, renderApp, semViolacoes, textoDoSistema } from "./apoio";

const ID = "705d8dad-084e-4f2f-89c7-3d1d857958c0";

describe("Diagnósticos: fila", () => {
  it("lista os diagnósticos com estado, razões e destaques, e filtra por estado e relevância", async () => {
    const { chamadas } = instalarApi();
    const { container } = renderApp("/revisao");
    const lista = await screen.findByRole("list", { name: "Diagnósticos" });
    const cartoes = within(lista).getAllByRole("article");
    expect(cartoes).toHaveLength(6);
    const c = within(cartoes[0]!);
    expect(c.getByText("Aguardando revisão")).toBeTruthy();
    expect(c.getByText("Prazo vencido em 30/11; rebaixar exige revisão").classList.contains("razao-principal")).toBe(true);
    expect(c.getByText("Contorno com contrato ou licitação")).toBeTruthy();
    expect(c.getByRole("link", { name: /Resolução CGIBS nº 38/ }).getAttribute("href")).toBe(`/app/revisao/${ID}`);

    await userEvent.selectOptions(screen.getByLabelText("Estado"), "aprovado");
    await userEvent.selectOptions(screen.getByLabelText("Relevância"), "alta");
    await userEvent.click(screen.getByRole("button", { name: "Aplicar" }));
    await waitFor(() => expect(chamadas.some((x) => x.url === "/api/revisao?estado=aprovado&relevancia=alta")).toBe(true));
    await screen.findByRole("list", { name: "Diagnósticos" });
    await semViolacoes(container);
  });
});

describe("Diagnósticos: detalhe", () => {
  it("mostra o diagnóstico (como afeta, prioridade, fundamentos em citação) e as versões", async () => {
    instalarApi();
    renderApp(`/revisao/${ID}`);
    expect(await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS nº 38/ })).toBeTruthy();
    expect(screen.getByText(/A apuração mensal do IBS passa a partir/).classList.contains("razao-principal")).toBe(true);
    expect(screen.getByText("O contribuinte deve confirmar ou ajustar a apuração até o dia 20 do mês seguinte.").classList.contains("trecho-fonte")).toBe(true);
    expect(screen.getByText("Versões do diagnóstico")).toBeTruthy();
    expect(screen.queryByText(/Aguardando o jurídico/)).toBeNull();
  });

  it("aprovar envia justificativa, numero_base e CSRF e mostra a decisão", async () => {
    const { chamadas } = instalarApi({ [`POST /api/revisao/${ID}/aprovar`]: { corpo: fixture("revisao_resultado") } });
    renderApp(`/revisao/${ID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Aprovar" }));
    const form = screen.getByRole("region", { name: "Aprovar o diagnóstico" });
    await userEvent.type(within(form).getByLabelText("Justificativa"), "Conferido com o texto oficial da norma.");
    await userEvent.click(within(form).getByRole("button", { name: "Aprovar" }));
    expect(await screen.findByText("Diagnóstico aprovado. Agora gere o plano de ação.")).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual(fixture("corpo_decidir_revisao"));
    expect(await screen.findByText(/por ana em/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Aprovar" })).toBeNull();
  });

  it("ajustar envia como afeta, contornos e justificativa", async () => {
    const { chamadas } = instalarApi({ [`POST /api/revisao/${ID}/ajustar`]: { corpo: fixture("revisao_resultado") } });
    renderApp(`/revisao/${ID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Ajustar" }));
    const form = screen.getByRole("region", { name: "Ajustar o diagnóstico" });
    const afeta = within(form).getByLabelText("Como afeta");
    await userEvent.clear(afeta);
    await userEvent.type(afeta, "A rotina mensal de apuração muda.");
    const contornos = within(form).getByLabelText("Como contornar");
    await userEvent.clear(contornos);
    await userEvent.type(contornos, "Ajustar o cadastro de produtos");
    await userEvent.type(within(form).getByLabelText("Justificativa"), "Texto mais claro para o time.");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar ajuste" }));
    await screen.findByText("Diagnóstico aprovado. Agora gere o plano de ação.");
    expect(chamadas.find((c) => c.metodo === "POST")?.corpo).toEqual(fixture("corpo_ajustar_revisao"));
  });

  it("409 ao descartar pede para recarregar", async () => {
    instalarApi({ [`POST /api/revisao/${ID}/descartar`]: { status: 409, corpo: fixture("erro_conflito") } });
    renderApp(`/revisao/${ID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Descartar" }));
    const form = screen.getByRole("region", { name: "Descartar o diagnóstico" });
    await userEvent.type(within(form).getByLabelText("Justificativa"), "Não se aplica à ClearIT.");
    await userEvent.click(within(form).getByRole("button", { name: "Descartar" }));
    expect(await within(form).findByText(/O diagnóstico mudou desde que você o abriu/)).toBeTruthy();
    expect(within(form).getByRole("button", { name: "Recarregar o diagnóstico" })).toBeTruthy();
  });

  it("aguardando_juridico aparece como aviso", async () => {
    const d = { ...fixture<DetalheRevisao>("revisao_detalhe"), aguardando_juridico: true };
    instalarApi({ "GET /api/revisao/:id": { corpo: d } });
    renderApp(`/revisao/${ID}`);
    expect(await screen.findByText(/Aguardando o jurídico/)).toBeTruthy();
  });

  it("leitura (pode_decidir e pode_gerar falsos) não vê decisões nem a geração", async () => {
    instalarApi({ "GET /api/revisao/:id": { corpo: fixture("revisao_detalhe_leitura") } });
    renderApp(`/revisao/${ID}`);
    await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS nº 38/ });
    for (const n of ["Aprovar", "Ajustar", "Descartar"]) expect(screen.queryByRole("button", { name: n })).toBeNull();
    expect(screen.queryByRole("link", { name: "Gerar o plano de ação" })).toBeNull();
  });

  it("axe sem violações com os formulários abertos e com erro", async () => {
    instalarApi();
    const { container } = renderApp(`/revisao/${ID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Ajustar" }));
    await userEvent.click(screen.getByRole("button", { name: "Salvar ajuste" }));
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    await screen.findByText("Ainda sem coleta concluída");
    await semViolacoes(container);
    expect(textoDoSistema(container)).not.toContain("R$");
  });
});

describe("Diagnósticos: gerar ações", () => {
  it("só com pode_gerar: link para a proposta, que envia as linhas e a justificativa", async () => {
    const { chamadas } = instalarApi({ [`POST /api/revisao/${ID}/acoes`]: { corpo: fixture("revisao_resultado_geracao") } });
    const { container } = renderApp(`/revisao/${ID}`);
    const link = await screen.findByRole("link", { name: "Gerar o plano de ação" });
    expect(link.getAttribute("href")).toBe(`/app/revisao/${ID}/gerar-acoes`);
    await userEvent.click(link);
    await screen.findByRole("heading", { level: 1, name: "Gerar o plano de ação" });
    await screen.findByText("Ações propostas");
    await semViolacoes(container);

    await userEvent.selectOptions(screen.getByLabelText("Acompanhante fiscal"), "ana");
    await userEvent.type(screen.getByLabelText("Justificativa"), "Plano conforme o diagnóstico aprovado.");
    await userEvent.click(screen.getByRole("button", { name: "Criar o plano de ação" }));
    expect(await screen.findByText(/Plano de ação criado\. 1 ação criada\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Abrir o plano de ação" }).getAttribute("href")).toBe("/app/acoes");
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual(fixture("corpo_gerar_acoes"));
  });
});
