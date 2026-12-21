import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { fixture, instalarApi, renderApp, semViolacoes, textoDoSistema } from "./apoio";

const SINALIZADO = "be6d2a26-3432-51b8-acf2-727f64fd9214";

async function abrir(extra = {}) {
  const api = instalarApi(extra);
  const r = renderApp("/descartados");
  await screen.findByRole("heading", { level: 2, name: "Descartado por regra, mas a data indica atenção" });
  return { ...api, ...r };
}

describe("Descartados", () => {
  it("sinalizados primeiro, em destaque, com o trecho da data em citação; depois os descartados", async () => {
    await abrir();
    const sinal = screen.getByRole("region", { name: "Descartado por regra, mas a data indica atenção" });
    const [cartao] = within(sinal).getAllByRole("article");
    expect(cartao!.classList.contains("cartao--sinalizado")).toBe(true);
    expect(within(cartao!).getByText("Sinalizado pela data")).toBeTruthy();
    expect(within(cartao!).getByText(/Descartado por regra, mas a data indica atenção \(vigência em até 30 dias\)/)).toBeTruthy();
    expect(within(cartao!).getByText("Este Ato Conjunto entra em vigor em 27/12/2026.").classList.contains("trecho-fonte")).toBe(true);
    expect(within(cartao!).getByText("Vigência em 20 dias (27/12/2026)")).toBeTruthy();

    const desc = screen.getByRole("region", { name: "Descartados" });
    expect(within(desc).getAllByRole("article")).toHaveLength(3);
    expect(within(desc).getByText("A devolução é destinada a pessoas físicas de baixa renda e não alcança as operações da ClearIT.")).toBeTruthy();
  });

  it("confirmar descarte envia avaliacao_id, justificativa e CSRF, e recarrega a lista", async () => {
    const { chamadas } = await abrir({
      [`POST /api/itens/${SINALIZADO}/confirmar-descarte`]: { corpo: { mensagem: "Descarte confirmado.", item: null } },
    });
    const [cartao] = within(screen.getByRole("region", { name: "Descartado por regra, mas a data indica atenção" })).getAllByRole("article");
    const botao = within(cartao!).getByRole("button", { name: "Confirmar descarte" });
    await userEvent.click(botao);
    expect(botao.getAttribute("aria-expanded")).toBe("true");

    const form = within(cartao!).getByRole("region", { name: "Confirmar o descarte" });
    await userEvent.click(within(form).getByRole("button", { name: "Confirmar descarte" }));
    expect(within(form).getByText("A justificativa é obrigatória.")).toBeTruthy();

    await userEvent.type(within(form).getByLabelText("Justificativa"), fixture<{ justificativa: string }>("corpo_confirmar_descarte").justificativa);
    await userEvent.click(within(form).getByRole("button", { name: "Confirmar descarte" }));
    expect(await screen.findByText("Descarte confirmado.")).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual({
      avaliacao_id: "b129f983-5aaf-41ad-89f6-4b29769213fc",
      justificativa: "Fora do escopo: combustíveis não se aplicam.",
    });
    await waitFor(() => expect(chamadas.filter((c) => c.url === "/api/relevancia/descartados")).toHaveLength(2));
  });

  it("409 ao confirmar pede para recarregar", async () => {
    await abrir({ [`POST /api/itens/${SINALIZADO}/confirmar-descarte`]: { status: 409, corpo: fixture("erro_conflito") } });
    const [cartao] = within(screen.getByRole("region", { name: "Descartado por regra, mas a data indica atenção" })).getAllByRole("article");
    await userEvent.click(within(cartao!).getByRole("button", { name: "Confirmar descarte" }));
    await userEvent.type(within(cartao!).getByLabelText("Justificativa"), "Justificativa suficiente.");
    const form = within(cartao!).getByRole("region", { name: "Confirmar o descarte" });
    await userEvent.click(within(form).getByRole("button", { name: "Confirmar descarte" }));
    expect(await within(cartao!).findByText(/O item mudou desde que você o abriu/)).toBeTruthy();
  });

  it("reclassificar usa o formulário do Detalhe com o numero_base do item", async () => {
    const id = "53418691-b13b-556f-bef9-f5f0d620872a";
    const { chamadas } = await abrir({ [`POST /api/itens/${id}/reclassificar`]: { corpo: { mensagem: "Relevância alterada para média.", item: null } } });
    const cartao = screen.getByRole("article", { name: /Resolução CGIBS nº 44\/2026/ });
    expect(within(cartao).queryByRole("button", { name: "Confirmar descarte" })).toBeNull();
    await userEvent.click(within(cartao).getByRole("button", { name: "Reclassificar" }));
    const form = within(cartao).getByRole("region", { name: "Reclassificar" });
    await userEvent.click(within(form).getByLabelText(/^Média/));
    await userEvent.type(within(form).getByLabelText("Justificativa"), "Tema já tratado no contrato vigente.");
    await userEvent.click(within(form).getByRole("button", { name: "Reclassificar" }));
    expect(await screen.findAllByText("Relevância alterada para média.")).not.toHaveLength(0);
    expect(chamadas.find((c) => c.metodo === "POST")?.corpo).toEqual(fixture("corpo_reclassificar"));
  });

  it("leitura não vê os botões de ação", async () => {
    const s = { ...fixture<Record<string, unknown>>("sessao"), perfil: "leitura", permissoes: ["ver"] };
    await abrir({ "GET /api/sessao": { corpo: s } });
    expect(screen.queryByRole("button", { name: "Confirmar descarte" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Reclassificar" })).toBeNull();
  });

  it("as Novidades levam aos Descartados", async () => {
    instalarApi();
    renderApp("/feed");
    await screen.findByRole("heading", { level: 1, name: "Novidades" });
    const links = screen.getAllByRole("link", { name: "Descartados" }); // navegação + atalho nas Novidades
    expect(links.every((a) => a.getAttribute("href") === "/app/descartados")).toBe(true);
    expect(links.length).toBe(2);
  });

  it('axe sem violações (com os dois formulários abertos e com erro) e nenhum "R$" fora de citação', async () => {
    const { container } = await abrir();
    await screen.findByText("Ainda sem coleta concluída");
    await semViolacoes(container);
    const [cartao] = within(screen.getByRole("region", { name: "Descartado por regra, mas a data indica atenção" })).getAllByRole("article");
    await userEvent.click(within(cartao!).getByRole("button", { name: "Confirmar descarte" }));
    const outro = screen.getByRole("article", { name: /Portaria RFB nº 9/ });
    await userEvent.click(within(outro).getByRole("button", { name: "Reclassificar" }));
    await userEvent.click(within(within(outro).getByRole("region", { name: "Reclassificar" })).getByRole("button", { name: "Reclassificar" }));
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    await semViolacoes(container);
    expect(textoDoSistema(container)).not.toContain("R$");
  });
});
