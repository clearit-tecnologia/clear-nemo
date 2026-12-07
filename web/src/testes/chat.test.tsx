import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Sessao } from "../api/modelos";
import { fixture, instalarApi, renderApp, semViolacoes, textoDoSistema } from "./apoio";

function sessaoSem(...tirar: string[]) {
  const s = fixture<Sessao>("sessao");
  return { ...s, permissoes: s.permissoes.filter((p) => !tirar.includes(p)) };
}

describe("Chatbot", () => {
  it("pergunta com CSRF e mostra a resposta da IA com citações", async () => {
    const { chamadas } = instalarApi({ "POST /api/chat/perguntas": { corpo: fixture("chat_resposta") } });
    const { container } = renderApp("/chat");
    await userEvent.type(await screen.findByLabelText("Sua pergunta"), "O split payment do IBS começa quando?");
    await userEvent.click(screen.getByRole("button", { name: "Perguntar" }));
    const respostas = await screen.findByRole("region", { name: "Respostas" });
    expect(within(respostas).getByText(/^Resposta da IA/)).toBeTruthy();
    expect(within(respostas).getByText(/Resposta gerada pela IA/)).toBeTruthy();
    expect(within(respostas).getByRole("link", { name: "Fonte 1" })).toBeTruthy();
    expect(within(respostas).getByText(/Resolução CGIBS nº 41\/2026/)).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe("/api/chat/perguntas");
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual(fixture("corpo_pergunta"));
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    await semViolacoes(container);
    expect(textoDoSistema(container)).not.toContain("R$");
  });

  it("resposta mascarada aparece como texto, com o aviso fixo", async () => {
    instalarApi({ "POST /api/chat/perguntas": { corpo: fixture("chat_resposta_mascarada") } });
    renderApp("/chat");
    await userEvent.type(await screen.findByLabelText("Sua pergunta"), "O cliente 123.456.789-09 entra no split payment?");
    await userEvent.click(screen.getByRole("button", { name: "Perguntar" }));
    const respostas = await screen.findByRole("region", { name: "Respostas" });
    expect(within(respostas).getByText("O cliente [CPF] entra no split payment?")).toBeTruthy();
    expect(within(respostas).getByText(/CPF ou CNPJ foi mascarado/)).toBeTruthy();
    expect(respostas.textContent).not.toContain("123.456.789-09");
  });

  it("pergunta vazia mostra erro em pt-BR sem chamar a API", async () => {
    const { chamadas } = instalarApi();
    renderApp("/chat");
    await userEvent.click(await screen.findByRole("button", { name: "Perguntar" }));
    expect(await screen.findByText("Escreva a pergunta.")).toBeTruthy();
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("histórico só com ver_auditoria", async () => {
    const { chamadas } = instalarApi();
    renderApp("/chat");
    expect(await screen.findByRole("heading", { name: "Histórico de perguntas" })).toBeTruthy();
    expect(await screen.findByText("Quanto vou pagar de CBS sobre R$ 50 mil?")).toBeTruthy();
    expect(chamadas.some((c) => c.url.startsWith("/api/chat/historico"))).toBe(true);
  });

  it("sem ver_auditoria não busca nem mostra o histórico; sem usar_chatbot não há formulário", async () => {
    const { chamadas } = instalarApi({ "GET /api/sessao": { corpo: sessaoSem("ver_auditoria", "usar_chatbot") } });
    renderApp("/chat");
    expect(await screen.findByText("O seu perfil não usa o chatbot.")).toBeTruthy();
    expect(screen.queryByLabelText("Sua pergunta")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Histórico de perguntas" })).toBeNull();
    await waitFor(() => expect(chamadas.some((c) => c.url.startsWith("/api/chat/historico"))).toBe(false));
  });
});
