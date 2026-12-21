import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { instalarApi, renderApp, semViolacoes } from "./apoio";
import { beneficio, ID_ITEM_OFICIAL, ID_SUGESTAO, mapa, rotas003, sessaoLeitura } from "./fixtures003";

async function carregado(container: HTMLElement) {
  await screen.findAllByRole("heading", { level: 1 });
  await waitFor(() => expect(container.querySelector(".estado--carregando")).toBeNull());
}

const URL_DECISAO = `/api/mapa/sugestoes/${ID_SUGESTAO}/decisao`;

describe("Mapa de Benefícios", () => {
  it("lista os benefícios com status, região, evidência sem extração, sugestões e PRESUMIDO (axe)", async () => {
    instalarApi(rotas003());
    const { container } = renderApp("/mapa");
    expect(await screen.findByRole("heading", { level: 1, name: "Mapa de Benefícios" })).toBeTruthy();
    await carregado(container);
    expect(within(screen.getByRole("main")).getByText("Revisão", { exact: false }).textContent).toContain("7");
    const tabela = screen.getByRole("table");
    expect(within(tabela).getByRole("link", { name: "Isenção de IPI na ZFM" }).getAttribute("href")).toBe("/app/mapa/beneficios/zfm_ipi");
    expect(within(tabela).getByText("AM, RR")).toBeTruthy();
    expect(within(tabela).getByText("Sem extração de texto")).toBeTruthy();
    expect(within(tabela).getByText("Mantido").className).toContain("etiqueta--ok");
    expect(screen.getByRole("heading", { level: 2, name: "Sugestões da IA aguardando decisão (1)" })).toBeTruthy();
    const sugestao = screen.getByRole("article");
    expect(within(sugestao).getByRole("link", { name: "LC 214/2025, art. 444" }).getAttribute("href")).toBe(`/app/itens/${ID_ITEM_OFICIAL}`);
    expect(within(sugestao).getByText(/Fica substituída a isenção/)).toBeTruthy();
    expect(container.querySelector('[data-presumido="003-d006-beneficios"]')).toBeTruthy();
    await semViolacoes(container);
  });

  it("aceitar sugestão de substituição exige o substituto e envia a evidência da sugestão", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      [`POST ${URL_DECISAO}`]: { corpo: { mensagem: "Sugestão aceita; o Mapa foi atualizado.", mapa: mapa({ sugestoes: [], revisao: 8 }) } },
    });
    const { container } = renderApp("/mapa");
    await carregado(container);
    await userEvent.type(screen.getByLabelText("Justificativa"), "Confirmado na LC.");
    await userEvent.click(screen.getByRole("button", { name: "Aceitar a sugestão para zfm_ipi" }));
    const substituto = screen.getByLabelText("Substituído por (ao aceitar)");
    await waitFor(() => expect(substituto.getAttribute("aria-invalid")).toBe("true"));
    expect(document.activeElement).toBe(substituto);
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);

    await userEvent.selectOptions(substituto, "zfm_pis");
    await userEvent.click(screen.getByRole("button", { name: "Aceitar a sugestão para zfm_ipi" }));
    expect(await screen.findByText("Sugestão aceita; o Mapa foi atualizado.")).toBeTruthy();
    expect(screen.getByText("Nenhuma sugestão pendente.")).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe(URL_DECISAO);
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual({
      decisao: "aceitar",
      justificativa: "Confirmado na LC.",
      evidencia_item_id: ID_ITEM_OFICIAL,
      evidencia_trecho: "Fica substituída a isenção do IPI pelo crédito presumido.",
      substituido_por: "zfm_pis",
    });
  });

  it("recusar não exige substituto; 422 da justificativa vai ao campo", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      [`POST ${URL_DECISAO}`]: {
        status: 422,
        corpo: { erro: "validacao", mensagem: "Há campos inválidos.", campos: { justificativa: "Texto livre recusado: contém CNPJ." } },
      },
    });
    const { container } = renderApp("/mapa");
    await carregado(container);
    await userEvent.type(screen.getByLabelText("Justificativa"), "Não se aplica.");
    await userEvent.click(screen.getByRole("button", { name: "Recusar a sugestão para zfm_ipi" }));
    const campo = screen.getByLabelText("Justificativa");
    await waitFor(() => expect(campo.getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByText("Texto livre recusado: contém CNPJ.")).toBeTruthy();
    expect(chamadas.find((c) => c.metodo === "POST")!.corpo).toMatchObject({ decisao: "recusar", substituido_por: null });
    await semViolacoes(container);
  });

  it("sugestão: justificativa com menos de 10 caracteres não envia", async () => {
    const { chamadas } = instalarApi(rotas003());
    const { container } = renderApp("/mapa");
    await carregado(container);
    const campo = screen.getByLabelText("Justificativa");
    await userEvent.type(campo, "Não vale.");
    await userEvent.click(screen.getByRole("button", { name: "Recusar a sugestão para zfm_ipi" }));
    await waitFor(() => expect(campo.getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByText("A justificativa precisa de pelo menos 10 caracteres.")).toBeTruthy();
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("409: sugestão já decidida pede para recarregar o Mapa", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      [`POST ${URL_DECISAO}`]: { status: 409, corpo: { erro: "conflito", mensagem: "A sugestão já foi decidida." } },
    });
    const { container } = renderApp("/mapa");
    await carregado(container);
    await userEvent.type(screen.getByLabelText("Justificativa"), "Não se aplica.");
    await userEvent.click(screen.getByRole("button", { name: "Recusar a sugestão para zfm_ipi" }));
    expect(await screen.findByText(/A sugestão já foi decidida\. Recarregue o Mapa/)).toBeTruthy();
    const antes = chamadas.filter((c) => c.url === "/api/mapa").length;
    await userEvent.click(screen.getByRole("button", { name: "Recarregar o Mapa" }));
    await waitFor(() => expect(chamadas.filter((c) => c.url === "/api/mapa").length).toBe(antes + 1));
  });

  it("perfil leitura vê o Mapa e as sugestões, sem formulários de decisão", async () => {
    instalarApi({ ...rotas003(), "GET /api/sessao": { corpo: sessaoLeitura() }, "GET /api/mapa": { corpo: mapa({ pode_alterar: false }) } });
    const { container } = renderApp("/mapa");
    await carregado(container);
    expect(screen.getByRole("article")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Aceitar/ })).toBeNull();
    expect(screen.getByText(/Só administradoras decidem/)).toBeTruthy();
  });
});

describe("Benefício do Mapa", () => {
  const URL_STATUS = "/api/mapa/beneficios/zfm_ipi/status";

  it("mostra o detalhe, o histórico e o formulário de status (axe)", async () => {
    instalarApi(rotas003());
    const { container } = renderApp("/mapa/beneficios/zfm_ipi");
    expect(await screen.findByRole("heading", { level: 1, name: "Isenção de IPI na ZFM" })).toBeTruthy();
    await carregado(container);
    expect(screen.getByText("Evidência sem extração de texto")).toBeTruthy();
    expect(screen.getByText("DL 288/1967")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Voltar ao Mapa" }).getAttribute("href")).toBe("/app/mapa");
    expect(screen.getByRole("heading", { level: 2, name: "Mudar status" })).toBeTruthy();
    expect(screen.getByText("Histórico de versões")).toBeTruthy();
    expect(container.querySelector('[data-presumido="003-d011-trecho"]')).toBeTruthy();
    await semViolacoes(container);
  });

  it("valida evidência e substituto antes de enviar; envia o status com CSRF", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      [`POST ${URL_STATUS}`]: {
        corpo: {
          mensagem: "Status do benefício alterado.",
          beneficio: beneficio({ beneficio: { ...beneficio().beneficio, status: "mantido", status_rotulo: "Mantido" } }),
        },
      },
    });
    const { container } = renderApp("/mapa/beneficios/zfm_ipi");
    await carregado(container);
    await userEvent.selectOptions(screen.getByLabelText("Novo status"), "substituido");
    await userEvent.type(screen.getByLabelText("Justificativa"), "Mudou na LC.");
    await userEvent.click(screen.getByRole("button", { name: "Salvar status" }));
    expect(await screen.findByText("Escolha o benefício substituto.")).toBeTruthy();
    expect(screen.getByText("Escolha o item oficial da evidência.")).toBeTruthy();
    expect(screen.getByText("Copie o trecho literal do item.")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByLabelText("Substituído por"));
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);

    await userEvent.selectOptions(screen.getByLabelText("Novo status"), "mantido");
    await userEvent.selectOptions(screen.getByLabelText("Evidência: item oficial"), ID_ITEM_OFICIAL);
    await userEvent.type(screen.getByLabelText("Trecho literal do item"), "Fica mantida a isenção.");
    await userEvent.click(screen.getByRole("button", { name: "Salvar status" }));
    expect(await screen.findByText("Status do benefício alterado.")).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe(URL_STATUS);
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual({
      status: "mantido",
      justificativa: "Mudou na LC.",
      evidencia_item_id: ID_ITEM_OFICIAL,
      evidencia_trecho: "Fica mantida a isenção.",
      base_legal: "DL 288/1967",
      substituido_por: null,
    });
  });

  it("status: justificativa com menos de 10 caracteres não envia", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      "GET /api/mapa/beneficios/zfm_ipi": { corpo: beneficio({ beneficio: { ...beneficio().beneficio, status: "mantido", status_rotulo: "Mantido" } }) },
    });
    const { container } = renderApp("/mapa/beneficios/zfm_ipi");
    await carregado(container);
    await userEvent.selectOptions(screen.getByLabelText("Novo status"), "em_duvida");
    const campo = screen.getByLabelText("Justificativa");
    await userEvent.type(campo, "Reabrir.");
    await userEvent.click(screen.getByRole("button", { name: "Salvar status" }));
    await waitFor(() => expect(campo.getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByText("A justificativa precisa de pelo menos 10 caracteres.")).toBeTruthy();
    expect(document.activeElement).toBe(campo);
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("voltar a “Em dúvida” só exige justificativa; 422 do trecho vai ao campo", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      "GET /api/mapa/beneficios/zfm_ipi": { corpo: beneficio({ beneficio: { ...beneficio().beneficio, status: "mantido", status_rotulo: "Mantido" } }) },
      [`POST ${URL_STATUS}`]: {
        status: 422,
        corpo: { erro: "validacao", mensagem: "Há campos inválidos.", campos: { evidencia_trecho: "O trecho não aparece no texto do item." } },
      },
    });
    const { container } = renderApp("/mapa/beneficios/zfm_ipi");
    await carregado(container);
    await userEvent.selectOptions(screen.getByLabelText("Novo status"), "em_duvida");
    await userEvent.type(screen.getByLabelText("Justificativa"), "Reabrir análise.");
    await userEvent.click(screen.getByRole("button", { name: "Salvar status" }));
    const trecho = screen.getByLabelText("Trecho literal do item");
    await waitFor(() => expect(trecho.getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByText("O trecho não aparece no texto do item.")).toBeTruthy();
    expect(chamadas.find((c) => c.metodo === "POST")!.corpo).toMatchObject({ status: "em_duvida", evidencia_item_id: null });
  });

  it("perfil leitura não vê o formulário; benefício inexistente mostra 404", async () => {
    instalarApi({
      ...rotas003(),
      "GET /api/sessao": { corpo: sessaoLeitura() },
      "GET /api/mapa/beneficios/zfm_ipi": { corpo: beneficio({ pode_alterar: false }) },
    });
    const { container, unmount } = renderApp("/mapa/beneficios/zfm_ipi");
    await carregado(container);
    expect(screen.queryByRole("heading", { name: "Mudar status" })).toBeNull();
    unmount();
    instalarApi(rotas003());
    const r = renderApp("/mapa/beneficios/nao_existe");
    await carregado(r.container);
    expect(screen.getByText("Não encontrado")).toBeTruthy();
  });
});
