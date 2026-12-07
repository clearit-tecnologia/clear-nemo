import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { DetalheAcao, ListaAcoes } from "../api/modelos";
import { fixture, instalarApi, renderApp, semViolacoes, textoDoSistema } from "./apoio";

const ID = "7583f3a2-6783-4b6e-a71b-a51030312fdf";

function arquivo(nome: string, bytes: number, tipo = "application/pdf") {
  const f = new File(["x"], nome, { type: tipo });
  Object.defineProperty(f, "size", { value: bytes });
  return f;
}

describe("Plano de ação: lista", () => {
  it("segue a ordem da regra e mostra a sugestão da IA ao lado, marcada como da IA", async () => {
    instalarApi();
    const { container } = renderApp("/acoes");
    const lista = await screen.findByRole("region", { name: /Ações \(8\)/ });
    const titulos = within(lista).getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(titulos[0]).toMatch(/^Confirmar com o fornecedor/);
    expect(within(lista).getByText("Comece por aqui")).toBeTruthy();
    const sug = screen.getByRole("region", { name: /Sugestão da IA sobre por onde começar/ });
    expect(sug.querySelector(".ponto-ia")).not.toBeNull();
    expect(within(sug).getByText("Pela regra (prazo)")).toBeTruthy();
    expect(within(sug).getByText("Pela IA (esforço e dependências)")).toBeTruthy();
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    await semViolacoes(container);
    expect(textoDoSistema(container)).not.toContain("R$");
  });

  it("“Começar por esta” do lado da IA envia o status com a escolha e o CSRF", async () => {
    const { chamadas } = instalarApi({ "POST /api/acoes/:id/status": { corpo: { mensagem: "Ação iniciada." } } });
    renderApp("/acoes");
    const sug = await screen.findByRole("region", { name: /Sugestão da IA/ });
    const lado = within(sug).getByRole("article", { name: /Testar a emissão em homologação/ });
    await userEvent.click(within(lado).getByRole("button", { name: "Começar por esta" }));
    expect(await screen.findByText("Ação iniciada.")).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toMatch(/^\/api\/acoes\/7396ca1d-[^/]+\/status$/);
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual(fixture("corpo_mudar_status"));
  });

  it("leitura (pode_gerir falso) vê a lista e a sugestão, sem botões de ação", async () => {
    const l = { ...fixture<ListaAcoes>("acoes"), pode_gerir: false };
    instalarApi({ "GET /api/acoes": { corpo: l } });
    renderApp("/acoes");
    await screen.findByRole("region", { name: /Ações \(8\)/ });
    expect(screen.queryByRole("button", { name: "Começar por esta" })).toBeNull();
  });

  it("filtra por estado", async () => {
    const { chamadas } = instalarApi();
    renderApp("/acoes");
    await screen.findByRole("region", { name: /Ações \(8\)/ });
    const sel = screen.getByLabelText("Estado") as HTMLSelectElement;
    const valor = [...sel.options].map((o) => o.value).find((v) => v)!;
    await userEvent.selectOptions(sel, valor);
    await userEvent.click(screen.getByRole("button", { name: "Aplicar" }));
    await waitFor(() => expect(chamadas.some((c) => c.url === `/api/acoes?estado=${valor}`)).toBe(true));
  });
});

describe("Plano de ação: detalhe", () => {
  it("mostra a ação, a evidência e as versões; concluir envia a justificativa", async () => {
    const d = fixture<DetalheAcao>("acao");
    const { chamadas } = instalarApi({
      "GET /api/acoes/:id": { corpo: { ...d, acao: { ...d.acao, numero_base: 2 } } },
      "POST /api/acoes/:id/cancelar": { corpo: { mensagem: "Ação cancelada." } },
    });
    const { container } = renderApp(`/acoes/${ID}`);
    expect(await screen.findByRole("heading", { level: 1, name: /Submeter ao jurídico/ })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: /Evidências \(1\)/ })).toBeTruthy();
    expect(screen.getByText("Versões da ação")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    const form = screen.getByRole("region", { name: /Cancelar a ação/ });
    await semViolacoes(container);
    await userEvent.type(within(form).getByLabelText("Justificativa"), "Fica a cargo do fornecedor.");
    await userEvent.click(within(form).getByRole("button", { name: /Cancelar/ }));
    expect(await screen.findByText("Ação cancelada.")).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe(`/api/acoes/${ID}/cancelar`);
    expect(post.corpo).toEqual(fixture("corpo_encerrar_acao"));
  });

  it("leitura (pode_gerir falso) não vê transições nem upload", async () => {
    instalarApi({ "GET /api/acoes/:id": { corpo: { ...fixture<DetalheAcao>("acao"), pode_gerir: false } } });
    renderApp(`/acoes/${ID}`);
    await screen.findByRole("heading", { level: 1, name: /Submeter ao jurídico/ });
    for (const n of ["Iniciar", "Concluir", "Cancelar", "Anexar"]) expect(screen.queryByRole("button", { name: n })).toBeNull();
    expect(screen.queryByRole("region", { name: "Anexar evidência" })).toBeNull();
    expect(screen.getByRole("link", { name: /parecer\.pdf/ })).toBeTruthy();
  });

  it("upload em multipart com o CSRF no cabeçalho e sem Content-Type manual", async () => {
    const { chamadas } = instalarApi({ "POST /api/acoes/:id/evidencias": { corpo: fixture("acao_resultado_evidencia") } });
    renderApp(`/acoes/${ID}`);
    const form = await screen.findByRole("region", { name: "Anexar evidência" });
    await userEvent.upload(within(form).getByLabelText("Arquivo", { selector: "input[type=file]" }), arquivo("contrato.pdf", 2048));
    await userEvent.type(within(form).getByLabelText("O que a evidência comprova"), "Contrato assinado.");
    await userEvent.click(within(form).getByRole("button", { name: "Anexar" }));
    expect(await screen.findByText("Evidência anexada.")).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe(`/api/acoes/${ID}/evidencias`);
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(Object.keys(post.cabecalhos).map((k) => k.toLowerCase())).not.toContain("content-type");
    const corpo = post.corpo as Record<string, unknown>;
    expect(corpo.tipo).toBe("arquivo");
    expect(corpo.descricao).toBe("Contrato assinado.");
    expect((corpo.arquivo as File).name).toBe("contrato.pdf");
  });

  it("413 do servidor aparece em pt-BR no campo do arquivo", async () => {
    instalarApi({ "POST /api/acoes/:id/evidencias": { status: 413, corpo: { erro: "muito_grande", mensagem: "Request Entity Too Large" } } });
    const { container } = renderApp(`/acoes/${ID}`);
    const form = await screen.findByRole("region", { name: "Anexar evidência" });
    await userEvent.upload(within(form).getByLabelText("Arquivo", { selector: "input[type=file]" }), arquivo("planilha.xlsx", 1024));
    await userEvent.type(within(form).getByLabelText("O que a evidência comprova"), "Memória de cálculo.");
    await userEvent.click(within(form).getByRole("button", { name: "Anexar" }));
    const msg = await within(form).findByText(/passa do limite de 25 MB/);
    expect(msg.textContent).not.toMatch(/Too Large/);
    expect(document.activeElement).toBe(within(form).getByLabelText("Arquivo", { selector: "input[type=file]" }));
    await semViolacoes(container);
  });

  it("arquivo acima do limite é barrado antes de enviar", async () => {
    const { chamadas } = instalarApi();
    renderApp(`/acoes/${ID}`);
    const form = await screen.findByRole("region", { name: "Anexar evidência" });
    const campo = within(form).getByLabelText("Arquivo", { selector: "input[type=file]" });
    fireEvent.change(campo, { target: { files: [arquivo("grande.pdf", 30 * 1024 * 1024)] } });
    await userEvent.type(within(form).getByLabelText("O que a evidência comprova"), "Arquivo grande.");
    await userEvent.click(within(form).getByRole("button", { name: "Anexar" }));
    expect(await within(form).findByText(/passa do limite de 25 MB/)).toBeTruthy();
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });
});
