import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { navegador } from "../api/api";
import { fixture, instalarApi, renderApp, semViolacoes } from "./apoio";
import { rotas003 } from "./fixtures003";

describe("casca do app", () => {
  it("mostra marca, usuário, perfil, faixa de demo, Sair com CSRF e navegação", async () => {
    instalarApi();
    const { container } = renderApp("/");
    expect(await screen.findByText("Ambiente de demonstração · dados fictícios")).toBeTruthy();
    const cab = screen.getByRole("banner");
    const logo = within(cab).getByRole("link", { name: "Nemo por ClearIT, página inicial" });
    expect(logo.getAttribute("href")).toBe("/app");
    expect(logo.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
    expect(within(cab).getByText("Ana")).toBeTruthy();
    expect(within(cab).getByText("Administradora")).toBeTruthy();

    expect(within(cab).getByRole("button", { name: "Sair" }).closest("form")).toBeNull();

    const nav = screen.getByRole("navigation", { name: "Principal" });
    expect(within(nav).getByRole("link", { name: "Início" }).getAttribute("href")).toBe("/app");
    expect(within(nav).getByRole("link", { name: "Novidades" }).getAttribute("href")).toBe("/app/feed");
    expect(within(nav).getByRole("link", { name: "Painel" }).getAttribute("href")).toBe("/app/painel");
    expect(within(nav).getByRole("link", { name: "Descartados" }).getAttribute("href")).toBe("/app/descartados");
    expect(within(nav).queryByRole("link", { name: "Dashboard antigo" })).toBeNull();
    for (const [nome, href] of [
      ["Revisão fiscal", "/app/revisao"],
      ["Plano de ação", "/app/acoes"],
      ["Alertas", "/app/alertas"],
      ["Pergunte ao Nemo", "/app/chat"],
    ]) {
      expect(within(nav).getByRole("link", { name: nome! }).getAttribute("href")).toBe(href);
    }
    // A Auditoria saiu do menu (decisão de 21/12/2026); a rota continua existindo.
    expect(within(nav).queryByRole("link", { name: "Auditoria" })).toBeNull();
    // Perfil, Mapa e Referências ficam no grupo "Configuração fiscal" (fechado por padrão).
    expect(within(nav).queryByRole("link", { name: "Perfil Fiscal" })).toBeNull();
    await userEvent.click(within(nav).getByRole("button", { name: "Configuração fiscal" }));
    for (const [nome, href] of [
      ["Perfil Fiscal", "/app/perfil"],
      ["Mapa de Benefícios", "/app/mapa"],
      ["Tabelas de referência", "/app/referencias"],
    ]) {
      expect(within(nav).getByRole("link", { name: nome! }).getAttribute("href")).toBe(href);
    }
    expect(screen.getByRole("link", { name: "Pular para o conteúdo" }).getAttribute("href")).toBe("#conteudo");
    expect(container.querySelector("#conteudo")).toBeTruthy();
    expect(await screen.findByText("Ainda sem coleta concluída")).toBeTruthy();
  });

  it("mostra 'Atualizado em' e o aviso de fonte com falha", async () => {
    const estado = fixture<{ atualizacao: Record<string, unknown> }>("estado");
    estado.atualizacao = { atualizado_em: "2026-12-07T14:29:58Z", ha_fonte_com_falha: true, fontes_com_falha: 2 };
    instalarApi({ "GET /api/estado": { corpo: estado } });
    renderApp("/");
    const quando = await screen.findByText("Atualizado em", { exact: false, selector: ".barra-atualizacao p" });
    expect(quando.textContent).toBe("Atualizado em 07/12/2026 às 11:29");
    expect(screen.getByText(/2 fontes com falha na coleta/)).toBeTruthy();
  });

  it("sem demo, sem faixa; perfil leitura não vê “Pergunte ao Nemo”", async () => {
    const s = { ...fixture<Record<string, unknown>>("sessao"), demo: false, perfil: "leitura", permissoes: ["ver"] };
    instalarApi({ "GET /api/sessao": { corpo: s } });
    renderApp("/");
    await screen.findByText("Leitura");
    expect(screen.queryByText(/Ambiente de demonstração/)).toBeNull();
    expect(screen.queryByRole("link", { name: "Pergunte ao Nemo" })).toBeNull();
    // Perfil, Mapa e Referências exigem só `ver`; Auditoria só com ver_auditoria.
    const nav = screen.getByRole("navigation", { name: "Principal" });
    await userEvent.click(within(nav).getByRole("button", { name: "Configuração fiscal" }));
    for (const nome of ["Perfil Fiscal", "Mapa de Benefícios", "Tabelas de referência"]) expect(within(nav).getByRole("link", { name: nome })).toBeTruthy();
    expect(within(nav).queryByRole("link", { name: "Auditoria" })).toBeNull();
  });

  describe("grupo Configuração fiscal (disclosure)", () => {
    async function abrirCasca(rota = "/") {
      instalarApi(rotas003());
      const r = renderApp(rota);
      const nav = await screen.findByRole("navigation", { name: "Principal" });
      const botao = await within(nav).findByRole("button", { name: "Configuração fiscal" });
      return { ...r, nav, botao };
    }

    it("botão com aria-expanded/aria-controls, sem role=menu; abre e fecha por clique", async () => {
      const { nav, botao } = await abrirCasca();
      const lista = document.getElementById(botao.getAttribute("aria-controls")!)!;
      expect(lista.tagName).toBe("UL");
      expect(botao.getAttribute("aria-expanded")).toBe("false");
      expect(lista.hidden).toBe(true);
      expect(nav.querySelector('[role="menu"], [role="menuitem"]')).toBeNull();
      await userEvent.click(botao);
      expect(botao.getAttribute("aria-expanded")).toBe("true");
      expect(lista.hidden).toBe(false);
      expect(within(lista).getAllByRole("link").map((l) => l.textContent)).toEqual(["Perfil Fiscal", "Mapa de Benefícios", "Tabelas de referência"]);
      await userEvent.click(botao);
      expect(botao.getAttribute("aria-expanded")).toBe("false");
      expect(lista.hidden).toBe(true);
      // A Auditoria não está no menu (nem no grupo nem fora dele).
      expect(within(nav).queryByRole("link", { name: "Auditoria" })).toBeNull();
    });

    it("teclado: Enter e Espaço abrem, Tab percorre os links, Esc fecha e devolve o foco ao botão", async () => {
      const { botao } = await abrirCasca();
      botao.focus();
      await userEvent.keyboard("{Enter}");
      expect(botao.getAttribute("aria-expanded")).toBe("true");
      await userEvent.keyboard("{Enter}");
      expect(botao.getAttribute("aria-expanded")).toBe("false");
      await userEvent.keyboard(" ");
      expect(botao.getAttribute("aria-expanded")).toBe("true");
      await userEvent.tab();
      expect(document.activeElement).toBe(screen.getByRole("link", { name: "Perfil Fiscal" }));
      await userEvent.tab();
      expect(document.activeElement).toBe(screen.getByRole("link", { name: "Mapa de Benefícios" }));
      await userEvent.keyboard("{Escape}");
      expect(botao.getAttribute("aria-expanded")).toBe("false");
      expect(document.activeElement).toBe(botao);
    });

    it("fecha ao clicar fora e quando o foco sai do grupo", async () => {
      const { botao } = await abrirCasca();
      await userEvent.click(botao);
      await userEvent.click(screen.getByRole("banner"));
      expect(botao.getAttribute("aria-expanded")).toBe("false");
      botao.focus();
      await userEvent.keyboard("{Enter}");
      await userEvent.tab();
      await userEvent.tab();
      await userEvent.tab();
      await userEvent.tab();
      expect(botao.closest("li")!.contains(document.activeElement)).toBe(false);
      expect(botao.getAttribute("aria-expanded")).toBe("false");
    });

    it("fecha ao navegar, marca o item com aria-current e destaca o botão do grupo (axe aberto e fechado)", async () => {
      const { container, botao } = await abrirCasca();
      expect(botao.classList.contains("navegacao__botao--ativo")).toBe(false);
      await userEvent.click(botao);
      await semViolacoes(container);
      await userEvent.click(screen.getByRole("link", { name: "Mapa de Benefícios" }));
      expect(await screen.findByRole("heading", { level: 1, name: "Mapa de Benefícios" })).toBeTruthy();
      expect(botao.getAttribute("aria-expanded")).toBe("false");
      expect(botao.classList.contains("navegacao__botao--ativo")).toBe(true);
      expect(botao.hasAttribute("aria-current")).toBe(false);
      await userEvent.click(botao);
      expect(screen.getByRole("link", { name: "Mapa de Benefícios" }).getAttribute("aria-current")).toBe("page");
      expect(screen.getByRole("link", { name: "Perfil Fiscal" }).hasAttribute("aria-current")).toBe(false);
      await semViolacoes(screen.getByRole("navigation", { name: "Principal" }));
    });

    it("sub-rota (detalhe de um benefício) também destaca o grupo", async () => {
      const { botao } = await abrirCasca("/mapa/beneficios/zfm_ipi");
      expect(botao.classList.contains("navegacao__botao--ativo")).toBe(true);
    });

    it("permissões: sem `ver` o grupo não aparece; Auditoria fora do menu", async () => {
      const s = { ...fixture<Record<string, unknown>>("sessao"), demo: false, perfil: "leitura", permissoes: [] };
      instalarApi({ "GET /api/sessao": { corpo: s } });
      renderApp("/");
      await screen.findByText("Leitura");
      const nav = screen.getByRole("navigation", { name: "Principal" });
      expect(within(nav).queryByRole("button", { name: "Configuração fiscal" })).toBeNull();
      expect(within(nav).queryByRole("link", { name: "Auditoria" })).toBeNull();
      expect(within(nav).getByRole("link", { name: "Novidades" })).toBeTruthy();
    });
  });

  it("401 na sessão leva para a entrada", async () => {
    instalarApi({ "GET /api/sessao": { status: 401, corpo: fixture("erro_sem_sessao") } });
    const ir = vi.spyOn(navegador, "ir").mockImplementation(() => undefined);
    renderApp("/");
    await waitFor(() => expect(ir).toHaveBeenCalledWith("/app/entrar?destino=/app"));
    expect(await screen.findByText(/Levando você para a entrada/)).toBeTruthy();
  });

  it("move o foco para o h1 ao trocar de rota", async () => {
    instalarApi();
    renderApp("/");
    await screen.findByRole("heading", { level: 1, name: "Boa tarde, Ana." });
    await userEvent.click(screen.getByRole("link", { name: "Novidades" }));
    const h1 = await screen.findByRole("heading", { level: 1, name: "Novidades" });
    await waitFor(() => expect(document.activeElement).toBe(h1));
  });

  it("alterna o tema e grava o cookie compartilhado com as telas atuais", async () => {
    instalarApi();
    renderApp("/");
    const botao = await screen.findByRole("button", { name: "Tema escuro" });
    // Tema claro: mostra a lua (ação: ir para o escuro); ícone decorativo, sem texto visível.
    expect(botao.getAttribute("aria-pressed")).toBe("false");
    expect(botao.getAttribute("title")).toBe("Ativar tema escuro");
    expect(botao.textContent).toBe("");
    expect(botao.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
    expect(botao.querySelector("svg circle")).toBeNull();
    await userEvent.click(botao);
    expect(document.documentElement.getAttribute("data-tema")).toBe("escuro");
    expect(document.cookie).toContain("painel_tema=escuro");
    expect(botao.getAttribute("aria-pressed")).toBe("true");
    // Tema escuro: mostra o sol (ação: voltar ao claro); o nome acessível não muda com o estado.
    expect(botao.getAttribute("title")).toBe("Ativar tema claro");
    expect(botao.querySelector("svg circle")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Tema escuro" })).toBe(botao);
    await userEvent.click(botao);
    expect(document.documentElement.getAttribute("data-tema")).toBe("claro");
    expect(botao.getAttribute("aria-pressed")).toBe("false");
    await semViolacoes(screen.getByRole("banner"));
  });

  it("a logo tem versão para fundo claro, acessível e sem atributo style", async () => {
    const { render } = await import("@testing-library/react");
    const { MemoryRouter } = await import("react-router-dom");
    const { Logo } = await import("../componentes/Logo");
    const { container } = render(
      <MemoryRouter basename="/app" initialEntries={["/app"]}>
        <Logo fundo="claro" />
      </MemoryRouter>,
    );
    expect(container.querySelector(".logo--claro")).toBeTruthy();
    expect(container.querySelector("[style]")).toBeNull();
    await semViolacoes(container);
  });

  it("Sair usa POST /api/sessao/sair com CSRF e vai para a entrada com o aviso", async () => {
    const { chamadas } = instalarApi({ "POST /api/sessao/sair": { corpo: fixture("saida_resultado") } });
    const ir = vi.spyOn(navegador, "ir").mockImplementation(() => undefined);
    renderApp("/");
    await userEvent.click(await within(await screen.findByRole("banner")).findByRole("button", { name: "Sair" }));
    await waitFor(() => expect(ir).toHaveBeenCalledWith("/app/entrar?msg=saiu"));
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe("/api/sessao/sair");
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
  });

  it("Sair com resposta de outro site cai na entrada local", async () => {
    instalarApi({ "POST /api/sessao/sair": { corpo: { entrar: "//mal.example/x" } } });
    const ir = vi.spyOn(navegador, "ir").mockImplementation(() => undefined);
    renderApp("/");
    await userEvent.click(await within(await screen.findByRole("banner")).findByRole("button", { name: "Sair" }));
    await waitFor(() => expect(ir).toHaveBeenCalledWith("/app/entrar?msg=saiu"));
  });

  it("marca Nemo: logo com texto acessível “Nemo”, título das páginas, favicon e decoração escondida", async () => {
    const { readFileSync } = await import("node:fs");
    const { resolve } = await import("node:path");
    instalarApi();
    renderApp("/");
    const cab = await screen.findByRole("banner");
    const logo = within(cab).getByRole("link", { name: /^Nemo por ClearIT/ });
    expect(logo.querySelector(".logo__nome")?.textContent).toBe("Nemo");
    expect(logo.querySelector(".logo__assinatura")?.textContent).toBe("por ClearIT");
    expect(logo.textContent).not.toMatch(/Painel Tributário/);
    await waitFor(() => expect(document.title).toMatch(/· Nemo$/));
    const mar = document.querySelector(".mar");
    expect(mar?.getAttribute("aria-hidden")).toBe("true");
    const indice = readFileSync(resolve(process.cwd(), "index.html"), "utf8");
    expect(indice).toContain("<title>Nemo · ClearIT</title>");
    const favicon = readFileSync(resolve(process.cwd(), "public/favicon.svg"), "utf8");
    expect(favicon).toContain("<title>Nemo</title>");
    expect(favicon).not.toMatch(/#f[0-9a-f]8[0-9a-f]{3}|orange/i);
  });

  it("tela de rota inexistente e axe", async () => {
    instalarApi();
    const { container } = renderApp("/nao-existe");
    expect(await screen.findByRole("heading", { level: 1, name: "Página não encontrada" })).toBeTruthy();
    await semViolacoes(container);
  });
});
