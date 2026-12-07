import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { navegador } from "../api/api";
import { destinoSeguro } from "../telas/Entrar";
import { fixture, instalarApi, renderApp, semViolacoes } from "./apoio";

function espiarNavegacao() {
  return vi.spyOn(navegador, "ir").mockImplementation(() => undefined);
}

async function preencher(usuario: string, senha: string) {
  await userEvent.type(await screen.findByLabelText("Usuário"), usuario);
  await userEvent.type(screen.getByLabelText("Senha"), senha);
  await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
}

describe("Entrada (/app/entrar)", () => {
  it("é pública: não pede a sessão, mostra a marca Nemo, o aviso de demonstração e passa no axe", async () => {
    const { chamadas } = instalarApi();
    const { container } = renderApp("/entrar?destino=%2Fapp%2Ffeed%3Faba%3Dgoverno");
    expect(await screen.findByRole("heading", { level: 1, name: "Entrar" })).toBeTruthy();
    expect(screen.getByText("Nemo").classList.contains("logo__nome")).toBe(true);
    expect(screen.getByText("por ClearIT")).toBeTruthy();
    expect(container.querySelector(".logo svg")?.getAttribute("aria-hidden")).toBe("true");
    expect(screen.getByRole("note").textContent).toMatch(/Ambiente de demonstração/);
    expect(chamadas.some((c) => c.url === "/api/sessao")).toBe(false);
    expect(chamadas[0]?.url).toBe("/api/sessao/entrada?destino=%2Fapp%2Ffeed%3Faba%3Dgoverno");
    expect(screen.getByLabelText("Usuário").getAttribute("autocomplete")).toBe("username");
    expect(screen.getByLabelText("Senha").getAttribute("autocomplete")).toBe("current-password");
    expect(screen.getByLabelText("Senha").getAttribute("type")).toBe("password");
    await waitFor(() => expect(document.title).toBe("Entrar · Nemo"));
    await semViolacoes(container);
  });

  it("mostra “você saiu” com ?msg=saiu", async () => {
    instalarApi();
    const { container } = renderApp("/entrar?msg=saiu");
    const msg = await screen.findByText(/Você saiu do painel/);
    expect(msg.getAttribute("role")).toBe("status");
    await semViolacoes(container);
  });

  it("sem aviso de demonstração fora do modo de teste", async () => {
    instalarApi({ "GET /api/sessao/entrada": { corpo: { ...fixture<object>("entrada"), provedor: "oidc" } } });
    renderApp("/entrar");
    await screen.findByLabelText("Usuário");
    expect(screen.queryByText(/Ambiente de demonstração/)).toBeNull();
  });

  it("sucesso: envia usuário, senha e destino com o CSRF de pré-sessão e navega para o destino", async () => {
    const { chamadas } = instalarApi({ "POST /api/sessao": { corpo: fixture("entrada_resultado") } });
    const ir = espiarNavegacao();
    renderApp("/entrar?destino=%2Fapp%2Ffeed%3Faba%3Dgoverno");
    await preencher("ana", "senha-ficticia-de-exemplo");
    await waitFor(() => expect(ir).toHaveBeenCalledWith("/app/feed?aba=governo"));
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe("/api/sessao");
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-pre-sessao-de-exemplo");
    expect(post.corpo).toEqual(fixture("corpo_entrar"));
    expect((screen.getByLabelText("Senha") as HTMLInputElement).value).toBe("");
  });

  it.each(["//mal.example/roubar", "https://mal.example/", "/\\mal.example", "javascript:alert(1)", ""])(
    "destino malicioso %j é ignorado e vai para /app",
    async (destino) => {
      instalarApi({ "POST /api/sessao": { corpo: { destino } } });
      const ir = espiarNavegacao();
      renderApp("/entrar");
      await preencher("ana", "senha-ficticia-de-exemplo");
      await waitFor(() => expect(ir).toHaveBeenCalledWith("/app"));
      expect(ir).toHaveBeenCalledTimes(1);
    },
  );

  it("destinoSeguro só aceita caminho interno", () => {
    expect(destinoSeguro("/app/acoes")).toBe("/app/acoes");
    expect(destinoSeguro("//x.example")).toBe("/app");
    expect(destinoSeguro("https://x.example")).toBe("/app");
    expect(destinoSeguro(null)).toBe("/app");
  });

  it("401: erro em pt-BR na região aria-live, foco no primeiro campo inválido, senha limpa e sem redirecionar", async () => {
    instalarApi({ "POST /api/sessao": { status: 401, corpo: fixture("erro_credencial") } });
    const ir = espiarNavegacao();
    const { container } = renderApp("/entrar");
    await preencher("ana", "errada");
    const msg = await screen.findByText("Usuário ou senha inválidos. Confira e tente de novo.");
    expect(msg.closest("[aria-live]")?.getAttribute("aria-live")).toBe("assertive");
    const usuario = screen.getByLabelText("Usuário");
    expect(usuario.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(usuario);
    expect((screen.getByLabelText("Senha") as HTMLInputElement).value).toBe("");
    expect(ir).not.toHaveBeenCalled();
    await semViolacoes(container);
  });

  it("429: mostra o bloqueio em pt-BR", async () => {
    instalarApi({ "POST /api/sessao": { status: 429, corpo: fixture("erro_bloqueio") } });
    const ir = espiarNavegacao();
    renderApp("/entrar");
    await preencher("ana", "errada");
    const msg = await screen.findByText("Muitas tentativas sem sucesso. Aguarde 5 minutos e tente de novo.");
    expect(msg.closest("[aria-live]")).not.toBeNull();
    expect(ir).not.toHaveBeenCalled();
  });

  it("403 (CSRF expirado): avisa e busca uma nova entrada", async () => {
    const { chamadas } = instalarApi({ "POST /api/sessao": { status: 403, corpo: fixture("erro_csrf") } });
    renderApp("/entrar");
    await preencher("ana", "senha");
    expect(await screen.findByText(/A página de entrada expirou/)).toBeTruthy();
    await waitFor(() => expect(chamadas.filter((c) => c.url.startsWith("/api/sessao/entrada")).length).toBe(2));
  });

  it("campos vazios: erro no campo, foco no primeiro inválido e nada enviado", async () => {
    const { chamadas } = instalarApi();
    renderApp("/entrar");
    await userEvent.click(await screen.findByRole("button", { name: "Entrar" }));
    const usuario = screen.getByLabelText("Usuário");
    expect(document.activeElement).toBe(usuario);
    expect(usuario.getAttribute("aria-describedby")).toBeTruthy();
    expect(screen.getByText("Informe o usuário.")).toBeTruthy();
    expect(screen.getByText("Informe a senha.")).toBeTruthy();
    await userEvent.type(usuario, "ana");
    await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Senha"));
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("já autenticado vai direto para o destino", async () => {
    instalarApi({ "GET /api/sessao/entrada": { corpo: fixture("entrada_ja_autenticado") } });
    const ir = espiarNavegacao();
    renderApp("/entrar");
    await waitFor(() => expect(ir).toHaveBeenCalledWith("/app"));
    expect(screen.queryByLabelText("Senha")).toBeNull();
  });

  it("a senha nunca fica no estado: o campo é não controlado", async () => {
    instalarApi();
    renderApp("/entrar");
    const senha = (await screen.findByLabelText("Senha")) as HTMLInputElement;
    expect(senha.hasAttribute("value")).toBe(false);
    const form = senha.closest("form")!;
    expect(within(form).getAllByRole("textbox")).toHaveLength(1);
  });
});
