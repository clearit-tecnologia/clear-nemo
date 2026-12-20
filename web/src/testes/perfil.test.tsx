import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { instalarApi, renderApp, semViolacoes } from "./apoio";
import { perfil, rotas003, sessaoLeitura } from "./fixtures003";

async function carregado(container: HTMLElement) {
  await screen.findAllByRole("heading", { level: 1 });
  await waitFor(() => expect(container.querySelector(".estado--carregando")).toBeNull());
}

describe("Perfil Fiscal", () => {
  it("mostra a versão vigente, as seções, os selos PRESUMIDO, o histórico e os links de edição (axe)", async () => {
    instalarApi(rotas003());
    const { container } = renderApp("/perfil");
    expect(await screen.findByRole("heading", { level: 1, name: "Perfil Fiscal" })).toBeTruthy();
    await carregado(container);
    expect(screen.getByText(/palavras-chave aguardando aprovação do fiscal/i)).toBeTruthy();
    expect(screen.getByText("Versão vigente", { exact: false }).textContent).toContain("3");
    for (const s of ["Empresa", "Operações", "Temas", "Lista de exclusão", "Trilha Zona Franca"]) {
      expect(screen.getByRole("heading", { level: 2, name: new RegExp(`^${s}`) })).toBeTruthy();
    }
    expect(screen.getByText("Lucro Real")).toBeTruthy();
    expect(screen.getByText("NF-e")).toBeTruthy();
    expect(within(screen.getByRole("list", { name: "Palavras-chave de Locação" })).getByText("aluguel")).toBeTruthy();
    expect(screen.getByText("Desativado")).toBeTruthy();
    expect(container.querySelectorAll('[data-presumido="003-d010-perfil"]').length).toBeGreaterThan(0);
    expect(container.querySelector('[data-presumido="003-d004-exclusoes"]')).toBeTruthy();
    expect(screen.getByRole("link", { name: "Editar temas" }).getAttribute("href")).toBe("/app/perfil/editar/temas");
    expect(screen.getByRole("link", { name: "Editar lista de exclusão" }).getAttribute("href")).toBe("/app/perfil/editar/exclusoes");
    expect(screen.queryByRole("link", { name: /Editar empresa/ })).toBeNull();
    expect(screen.getByText("Histórico de versões")).toBeTruthy();
    const versoes = screen.getByRole("navigation", { name: "Abrir uma versão do perfil" });
    expect(within(versoes).getByRole("link", { name: "Versão 2" }).getAttribute("href")).toBe("/app/perfil/versoes/2");
    await semViolacoes(container);
  });

  it("perfil leitura não vê os links de edição", async () => {
    instalarApi({ ...rotas003(), "GET /api/sessao": { corpo: sessaoLeitura() }, "GET /api/perfil": { corpo: perfil({ pode_editar: false }) } });
    const { container } = renderApp("/perfil");
    await carregado(container);
    expect(screen.queryByRole("link", { name: /^Editar/ })).toBeNull();
    expect(screen.getByText(/pode consultar o Perfil Fiscal, mas não editá-lo/)).toBeTruthy();
  });

  it("versão histórica: só leitura, com as seções alteradas marcadas (axe)", async () => {
    instalarApi(rotas003());
    const { container } = renderApp("/perfil/versoes/2");
    expect(await screen.findByRole("heading", { level: 1, name: "Perfil Fiscal · versão 2" })).toBeTruthy();
    await carregado(container);
    expect(screen.getByText("Alterada nesta versão")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Temas" }).getAttribute("href")).toBe("#perfil-temas");
    expect(screen.queryByRole("link", { name: /^Editar/ })).toBeNull();
    await semViolacoes(container);
  });

  it("edita os temas: POST com CSRF, numero_base e listas por linha; volta ao perfil com a mensagem (axe)", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      "POST /api/perfil/secoes/temas": { corpo: { mensagem: "Nova versão do Perfil Fiscal salva.", perfil: perfil() } },
    });
    const { container } = renderApp("/perfil/editar/temas");
    expect(await screen.findByRole("heading", { level: 1, name: "Editar temas" })).toBeTruthy();
    await carregado(container);
    await semViolacoes(container);
    const icms = screen.getByRole("group", { name: /ICMS/ });
    await userEvent.click(within(icms).getByRole("checkbox", { name: "Ativo" }));
    expect(within(icms).getByRole("checkbox", { name: "Ativo" })).not.toBeNull();
    const locacao = screen.getByRole("group", { name: /Locação/ });
    const palavras = within(locacao).getByLabelText("Palavras-chave");
    await userEvent.clear(palavras);
    await userEvent.type(palavras, "aluguel{Enter}{Enter}  leasing  ");
    await userEvent.type(screen.getByLabelText("Justificativa"), "Inclui leasing.");
    await userEvent.click(screen.getByRole("button", { name: "Salvar nova versão" }));
    expect(await screen.findByText("Nova versão do Perfil Fiscal salva.")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1, name: "Perfil Fiscal" })).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe("/api/perfil/secoes/temas");
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual({
      numero_base: 3,
      justificativa: "Inclui leasing.",
      temas: [
        { codigo: "locacao", ativo: true, palavras_chave: ["aluguel", "leasing"] },
        { codigo: "icms", ativo: true, palavras_chave: ["icms"] },
      ],
    });
  });

  it("validação local: sem justificativa não envia e marca o campo", async () => {
    const { chamadas } = instalarApi(rotas003());
    const { container } = renderApp("/perfil/editar/trilha_zona_franca");
    await carregado(container);
    await userEvent.click(screen.getByRole("button", { name: "Salvar nova versão" }));
    const campo = screen.getByLabelText("Justificativa");
    await waitFor(() => expect(campo.getAttribute("aria-invalid")).toBe("true"));
    expect(document.activeElement).toBe(campo);
    expect(screen.getByText("A justificativa é obrigatória.")).toBeTruthy();
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("justificativa com menos de 10 caracteres não envia (mesma regra do resto do app)", async () => {
    const { chamadas } = instalarApi(rotas003());
    const { container } = renderApp("/perfil/editar/trilha_zona_franca");
    await carregado(container);
    const campo = screen.getByLabelText("Justificativa");
    expect(screen.getByText(/Obrigatória, de 10 a 1\.000 caracteres\./)).toBeTruthy();
    await userEvent.type(campo, "Curta.");
    await userEvent.click(screen.getByRole("button", { name: "Salvar nova versão" }));
    await waitFor(() => expect(campo.getAttribute("aria-invalid")).toBe("true"));
    expect(document.activeElement).toBe(campo);
    expect(screen.getByText("A justificativa precisa de pelo menos 10 caracteres.")).toBeTruthy();
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("422: leva o erro de cada campo do corpo ao campo da tela e foca o primeiro", async () => {
    instalarApi({
      ...rotas003(),
      "POST /api/perfil/secoes/temas": {
        status: 422,
        corpo: { erro: "validacao", mensagem: "Há campos inválidos.", campos: { "temas.1.palavras_chave": "Palavra-chave repetida.", geral: "Revise o tema." } },
      },
    });
    const { container } = renderApp("/perfil/editar/temas");
    await carregado(container);
    await userEvent.type(screen.getByLabelText("Justificativa"), "Ajuste dos temas.");
    await userEvent.click(screen.getByRole("button", { name: "Salvar nova versão" }));
    const icms = within(screen.getByRole("group", { name: /ICMS/ })).getByLabelText("Palavras-chave");
    await waitFor(() => expect(icms.getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByText("Palavra-chave repetida.")).toBeTruthy();
    expect(icms.getAttribute("aria-describedby")).toContain("-erro");
    expect(document.activeElement).toBe(icms);
    expect(screen.getByRole("alert").textContent).toContain("Revise o tema.");
    await semViolacoes(container);
  });

  it("409: avisa que outra versão foi salva e recarrega a versão atual", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      "POST /api/perfil/secoes/trilha_zona_franca": {
        status: 409,
        corpo: { erro: "conflito", mensagem: "Outra versão do perfil foi salva (vigente: 4)." },
      },
    });
    const { container } = renderApp("/perfil/editar/trilha_zona_franca");
    await carregado(container);
    await userEvent.type(screen.getByLabelText("Justificativa"), "Novo termo.");
    await userEvent.click(screen.getByRole("button", { name: "Salvar nova versão" }));
    expect(await screen.findByText("Outra versão do perfil foi salva (vigente: 4).")).toBeTruthy();
    const antes = chamadas.filter((c) => c.url === "/api/perfil").length;
    await userEvent.click(screen.getByRole("button", { name: "Recarregar a versão atual" }));
    await waitFor(() => expect(chamadas.filter((c) => c.url === "/api/perfil").length).toBe(antes + 1));
    expect(await screen.findByRole("button", { name: "Salvar nova versão" })).toBeTruthy();
  });

  it("exclusões: remove uma, adiciona outra e leva o 422 do índice enviado à exclusão nova", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      "POST /api/perfil/secoes/exclusoes": {
        status: 422,
        corpo: { erro: "validacao", mensagem: "Há campos inválidos.", campos: { "exclusoes.0.codigo": "Código já usado por um tema." } },
      },
    });
    const { container } = renderApp("/perfil/editar/exclusoes");
    await carregado(container);
    await userEvent.click(screen.getByRole("checkbox", { name: "Remover esta exclusão" }));
    await userEvent.click(screen.getByRole("button", { name: "Adicionar exclusão" }));
    const nova = screen.getByRole("group", { name: /Nova exclusão/ });
    await userEvent.type(within(nova).getByLabelText("Código"), "seguros");
    await userEvent.type(within(nova).getByLabelText("Nome"), "Seguros");
    await userEvent.type(within(nova).getByLabelText("Palavras-chave"), "seguro{Enter}resseguro");
    await userEvent.type(screen.getByLabelText("Justificativa"), "Troca agro por seguros.");
    await userEvent.click(screen.getByRole("button", { name: "Salvar nova versão" }));
    const codigo = within(screen.getByRole("group", { name: /Nova exclusão/ })).getByLabelText("Código");
    await waitFor(() => expect(codigo.getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByText("Código já usado por um tema.")).toBeTruthy();
    expect(chamadas.find((c) => c.metodo === "POST")!.corpo).toEqual({
      numero_base: 3,
      justificativa: "Troca agro por seguros.",
      exclusoes: [{ codigo: "seguros", nome: "Seguros", palavras_chave: ["seguro", "resseguro"] }],
    });
  });

  it("exclusão nova com código inválido não é enviada", async () => {
    const { chamadas } = instalarApi(rotas003());
    const { container } = renderApp("/perfil/editar/exclusoes");
    await carregado(container);
    await userEvent.click(screen.getByRole("button", { name: "Adicionar exclusão" }));
    const nova = screen.getByRole("group", { name: /Nova exclusão/ });
    await userEvent.type(within(nova).getByLabelText("Código"), "Com Espaço");
    await userEvent.type(screen.getByLabelText("Justificativa"), "Teste de código.");
    await userEvent.click(screen.getByRole("button", { name: "Salvar nova versão" }));
    expect(await screen.findByText("Use só letras minúsculas, dígitos e _.")).toBeTruthy();
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("seção não editável e perfil sem permissão de edição", async () => {
    instalarApi(rotas003());
    const { container, unmount } = renderApp("/perfil/editar/empresa");
    await carregado(container);
    expect(screen.getByText("Seção não editável")).toBeTruthy();
    unmount();
    instalarApi({ ...rotas003(), "GET /api/sessao": { corpo: sessaoLeitura() }, "GET /api/perfil": { corpo: perfil({ pode_editar: false }) } });
    const r = renderApp("/perfil/editar/temas");
    await carregado(r.container);
    expect(screen.getByText("Sem permissão")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Salvar nova versão" })).toBeNull();
  });
});
