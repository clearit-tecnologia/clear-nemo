import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Dashboard, NovidadesTema } from "../api/modelos";
import { fixture, instalarApi, renderApp, semViolacoes, textoDoSistema } from "./apoio";

const PENDENCIAS: NonNullable<Dashboard["pendencias"]> = {
  fila: { vigencia_nao_identificada: 2, classificacao_pendente: 0, tipo_outro: 1 },
  linha_de_base_agrupada: 0,
  extracao_falhou: 1,
  diagnostico_falhou: 0,
  fontes_silenciosas: 0,
  fontes_suspensas: 0,
  links: { vigencia_nao_identificada: "/pendencias/vigencia_nao_identificada", extracao_falhou: null },
};

function comPendencias(): Dashboard {
  return { ...fixture<Dashboard>("dashboard_leitura"), pendencias: PENDENCIAS };
}

async function abrir(d?: Dashboard) {
  instalarApi(d ? { "GET /api/dashboard": { corpo: d } } : {});
  const r = renderApp("/painel");
  await screen.findByRole("heading", { level: 2, name: "O que precisa da sua atenção agora" });
  return r;
}

describe("Painel (dashboard)", () => {
  it("faixa de atenção em chips clicáveis, montada com os dados do painel", async () => {
    await abrir();
    const faixa = screen.getByRole("region", { name: "O que precisa da sua atenção agora" });
    const links = within(faixa).getAllByRole("link");
    expect(links.map((a) => a.textContent)).toEqual([
      "2atrasados",
      "2vencem em até 7 dias",
      "2diagnósticos aguardando revisão",
      "6normas de alta relevância (Governo)",
      "0fontes coletando normalmente",
    ]);
    expect(links[0]!.getAttribute("href")).toBe("#bloco-prioridades");
    expect(links[2]!.getAttribute("href")).toBe("/app/revisao");
    expect(links[3]!.getAttribute("href")).toBe("/app/feed?aba=governo");
  });

  it("prioridades como cartões compactos: razão principal, trecho em citação e links mapeados", async () => {
    const d = fixture<Dashboard>("dashboard_leitura");
    await abrir();
    const bloco = screen.getByRole("region", { name: "Prioridades da semana" });
    const cartoes = within(bloco).getAllByRole("article");
    expect(cartoes).toHaveLength(d.prioridades.linhas.length);
    const primeiro = within(cartoes[0]!);
    expect(primeiro.getByText("Pré-diagnóstico aguardando sua revisão desde hoje").classList.contains("razao-principal")).toBe(true);
    expect(primeiro.getByText("Esta Resolução entra em vigor em 30/11/2026.").classList.contains("trecho-fonte")).toBe(true);
    expect(primeiro.getByRole("link", { name: /Resolução CGIBS nº 38/ }).getAttribute("href")).toBe(
      "/app/revisao/5a0487e4-5ffb-4e54-9893-2f07089cff99",
    );
    expect(primeiro.getByRole("link", { name: "Ver o item" }).getAttribute("href")).toBe(
      "/app/itens/ceacefe1-0d20-516c-adfd-ad386e85a6f2",
    );
  });

  it("diagnóstico que substitui outro aprovado leva o selo; os demais não (CA008-21)", async () => {
    const d = fixture<Dashboard>("dashboard_leitura");
    const linhas = d.prioridades.linhas.map((l, i) => (i === 3 ? { ...l, substitui_anterior: true } : l));
    await abrir({ ...d, prioridades: { ...d.prioridades, linhas } });
    const cartoes = within(screen.getByRole("region", { name: "Prioridades da semana" })).getAllByRole("article");
    const comSelo = cartoes.filter((c) => within(c).queryByText("substitui diagnóstico anterior"));
    expect(comSelo).toEqual([cartoes[3]]);
  });

  it("a contagem do cartão do tema leva à lista dos mesmos itens, com fonte, versão e captura (CA008-20)", async () => {
    const d = fixture<Dashboard>("dashboard_leitura");
    const tema = fixture<NovidadesTema>("tema_novidades");
    const { chamadas } = instalarApi({ "GET /api/temas/locacao": { corpo: tema } });
    renderApp("/painel");
    const temas = await screen.findByRole("region", { name: "Por tema" });
    const cartao = d.temas.cartoes.find((c) => c.codigo === "locacao")!;
    const rotulo = `${cartao.novidades} ${cartao.novidades === 1 ? "novidade" : "novidades"} em ${cartao.nome}: ver a lista`;
    const link = within(temas).getByRole("link", { name: rotulo });
    expect(link.getAttribute("href")).toBe("/app/temas/locacao");
    await userEvent.click(link);
    const lista = await screen.findByRole("list", { name: `Itens contados no cartão ${tema.nome}` });
    expect(chamadas.some((c) => c.url === "/api/temas/locacao")).toBe(true);
    const itens = within(lista).getAllByRole("article");
    expect(itens).toHaveLength(tema.itens.length);
    // Fixture com endereço fictício (.invalid): sem "Abrir na fonte", só a nota.
    expect(tema.itens[0]!.item.url_fonte).toMatch(/\.invalid\//);
    expect(within(lista).queryByRole("link", { name: "Abrir na fonte" })).toBeNull();
    expect(lista.querySelector('a[href*=".invalid"]')).toBeNull();
    expect(within(lista).getAllByText(/Documento fictício da demonstração: não existe no site oficial\./).length).toBeGreaterThan(0);
    expect(within(lista).getByRole("link", { name: "Versão 2" }).getAttribute("href")).toBe(`/app/itens/${tema.itens[0]!.item.item_id}`);
    expect(within(lista).getByText(/Sem documento arquivado/)).toBeTruthy();
  });

  it("novidades do tema com endereço real mantêm 'Abrir na fonte' externo", async () => {
    const tema = fixture<NovidadesTema>("tema_novidades");
    const real = "https://www.gov.br/cgibs/resolucoes/15-apuracao-assistida";
    const t = { ...tema, itens: tema.itens.map((n, i) => (i === 0 ? { ...n, item: { ...n.item, url_fonte: real } } : n)) };
    instalarApi({ "GET /api/temas/locacao": { corpo: t } });
    const { container } = renderApp("/temas/locacao");
    const lista = await screen.findByRole("list", { name: `Itens contados no cartão ${tema.nome}` });
    const abrir = within(lista).getByRole("link", { name: "Abrir na fonte" });
    expect(abrir.getAttribute("href")).toBe(real);
    expect(abrir.getAttribute("rel")).toContain("noopener");
    await semViolacoes(container);
  });

  it("temas em cartões, recolhidos num disclosure fechado, e os dois feeds", async () => {
    const d = fixture<Dashboard>("dashboard_leitura");
    await abrir();
    const temas = screen.getByRole("region", { name: "Por tema" });
    expect(within(temas).getAllByRole("article")).toHaveLength(d.temas.cartoes.length);
    const recolhidos = within(temas).getByText("Temas sem novidades").closest("details") as HTMLDetailsElement;
    expect(recolhidos.open).toBe(false);
    expect(screen.getByRole("article", { name: "Governo (fontes oficiais)" })).toBeTruthy();
    const mercado = screen.getByRole("article", { name: "Mercado (fontes complementares)" });
    expect(within(mercado).getByText("Notícia: buscar o ato oficial")).toBeTruthy();
  });

  it("saúde da coleta com as fontes com falha primeiro e o estado em pílula", async () => {
    const d = fixture<Dashboard>("dashboard_leitura");
    const falha = { ...d.saude.fontes[5]!, estado: "com_falha", estado_rotulo: "Com falha", tipo_falha_atual: "timeout", falhas_consecutivas: 3 };
    d.saude = { ...d.saude, com_falha: 1, fontes: d.saude.fontes.map((f, i) => (i === 5 ? falha : f)) };
    await abrir(d);
    const saude = screen.getByRole("region", { name: "Saúde da coleta" });
    const itens = within(saude).getAllByRole("listitem");
    expect(itens[0]!.textContent).toContain(falha.nome);
    expect(within(itens[0]!).getByText("Com falha").closest(".pilula")?.classList.contains("pilula--alta")).toBe(true);
    expect(itens[0]!.textContent).toContain("timeout (3 falhas seguidas)");
    expect(within(saude).getByText(/de 10/)).toBeTruthy();
  });

  it("leitura não vê Pendências; administradora vê, com links só quando há número", async () => {
    await abrir();
    expect(screen.queryByRole("region", { name: "Pendências de processamento" })).toBeNull();

    document.body.innerHTML = "";
    await abrir(comPendencias());
    const p = screen.getByRole("region", { name: "Pendências de processamento" });
    expect(within(p).getByRole("link", { name: "Vigência não identificada" }).getAttribute("href")).toBe("/app/pendencias/vigencia_nao_identificada");
    expect(within(p).queryByRole("link", { name: "Falha na extração de texto" })).toBeNull();
    expect(within(p).getByText("Falha na extração de texto")).toBeTruthy();
  });

  it('axe sem violações e nenhum "R$" fora de citação', async () => {
    const { container } = await abrir(comPendencias());
    await screen.findByText("Ainda sem coleta concluída");
    await semViolacoes(container);
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    await semViolacoes(container);
    expect(textoDoSistema(container)).not.toContain("R$");
  });
});

describe("Painel: blocos da 008 (T05, T06; React na T08)", () => {
  it("CA008-03: Zona Franca com o Mapa em dúvida, a sugestão pendente, o item da Suframa e os links", async () => {
    await abrir();
    const zf = screen.getByRole("region", { name: "Zona Franca / Suframa" });
    const mapa = within(zf).getByRole("list", { name: "Benefícios do Mapa" });
    expect(within(mapa).getByText("Em dúvida")).toBeTruthy();
    expect(within(mapa).getByRole("link", { name: /^IPI/ }).getAttribute("href")).toBe("/app/mapa/beneficios/zfm_compra_revenda_ao_ipi");
    expect(within(zf).getByRole("link", { name: "1 sugestão de status pendente" }).getAttribute("href")).toBe("/app/mapa");
    const itens = within(zf).getByRole("list", { name: "Itens da trilha Zona Franca" });
    expect(within(itens).getByRole("link", { name: /Suframa nº 912/ }).getAttribute("href")).toMatch(/^\/app\/itens\//);
    expect(within(zf).getByRole("link", { name: "Ver os 1 itens da trilha" }).getAttribute("href")).toBe("/app/zona-franca");
  });

  it("CA008-05: linha do tempo com os próximos 30 dias, a vigência não identificada e o link da página completa", async () => {
    await abrir();
    const lt = screen.getByRole("region", { name: "Linha do tempo de vigências" });
    const proximos = within(lt).getByRole("list", { name: "Próximos 30 dias" });
    expect(within(proximos).getByText("10/12/2026")).toBeTruthy();
    expect(within(proximos).getByText(/em 3 dias/)).toBeTruthy();
    expect(within(lt).getByRole("heading", { name: "Vigência não identificada (1)" })).toBeTruthy();
    expect(within(lt).getByRole("link", { name: "Ver a linha do tempo completa" }).getAttribute("href")).toBe("/app/vigencias");
    expect(within(lt).queryByRole("heading", { name: "Depois" })).toBeNull(); // só na página completa
  });

  it("CA008-06: plano de ação com status, responsável, prazo, atrasada em texto e ícone, e o filtro minhas ações", async () => {
    await abrir();
    const pl = screen.getByRole("region", { name: "Plano de ação" });
    const lista = within(pl).getByRole("list", { name: "Ações na ordem sugerida de início" });
    const [primeira] = within(lista).getAllByRole("listitem");
    expect(within(primeira!).getByText("Comece por aqui")).toBeTruthy();
    expect(within(primeira!).getByText("Em andamento")).toBeTruthy();
    expect(within(primeira!).getByText("Atrasada")).toBeTruthy();
    expect(primeira!.querySelector('[aria-hidden="true"]')?.textContent).toContain("⚠");
    expect(primeira!.textContent).toContain("Prazo: 27/11/2026");
    expect(primeira!.textContent).toContain("Responsável: Fornecedor do sistema");

    const minhas = within(pl).getByRole("button", { name: "Minhas ações (0)" });
    expect(minhas.getAttribute("aria-pressed")).toBe("false");
    await userEvent.click(minhas);
    expect(minhas.getAttribute("aria-pressed")).toBe("true");
    expect(within(pl).getByText("Nenhuma ação aberta com você como acompanhante.")).toBeTruthy();
  });

  it("descartados recolhido com a contagem e o link para a aba da 004, sem botões de decisão", async () => {
    await abrir();
    const ds = screen.getByRole("region", { name: "Descartados" });
    const det = ds.querySelector("details") as HTMLDetailsElement;
    expect(det.open).toBe(false);
    expect(within(ds).getByText("4 descartados")).toBeTruthy();
    det.open = true;
    expect(within(ds).getByRole("link", { name: "Ver os descartados" }).getAttribute("href")).toBe("/app/descartados");
    expect(within(ds).queryByRole("button")).toBeNull();
  });

  it("Prioridades: com mais linhas que o limite, o bloco leva a /prioridades", async () => {
    const d = fixture<Dashboard>("dashboard_leitura");
    await abrir({ ...d, prioridades: { ...d.prioridades, total: d.prioridades.linhas.length + 5 } });
    const pr = screen.getByRole("region", { name: "Prioridades da semana" });
    const link = within(pr).getByRole("link", { name: /^Ver todas as \d+ prioridades$/ });
    expect(link.getAttribute("href")).toBe("/app/prioridades");
  });
});

describe("Páginas completas da 008", () => {
  it("/prioridades lista todas as prioridades, na ordem do servidor", async () => {
    instalarApi();
    const { container } = renderApp("/prioridades");
    expect(await screen.findByRole("heading", { level: 1, name: "Prioridades da semana" })).toBeTruthy();
    const lista = await screen.findByRole("list", { name: "Prioridades da semana" });
    const p = fixture<{ prioridades: { linhas: unknown[] } }>("pagina_prioridades");
    expect(within(lista).getAllByRole("article")).toHaveLength(p.prioridades.linhas.length);
    await semViolacoes(container);
  });

  it("/vigencias mostra recentes, próximos, depois e não identificada", async () => {
    instalarApi();
    const { container } = renderApp("/vigencias");
    expect(await screen.findByRole("heading", { level: 1, name: "Linha do tempo de vigências" })).toBeTruthy();
    for (const nome of ["Últimos 30 dias", "Próximos 30 dias", "Depois", "Vigência não identificada"]) {
      expect(await screen.findByRole("list", { name: nome })).toBeTruthy();
    }
    expect(screen.getByText(/há 7 dias/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Ver a linha do tempo completa" })).toBeNull();
    await semViolacoes(container);
    expect(textoDoSistema(container)).not.toContain("R$");
  });

  it("CA008-17: /pendencias/:tipo lista os itens contados na linha do cartão", async () => {
    instalarApi();
    const { container } = renderApp("/pendencias/vigencia_nao_identificada");
    await screen.findByRole("heading", { level: 1, name: "Pendências: Vigência não identificada" });
    const lista = screen.getByRole("list", { name: "Vigência não identificada" });
    const links = within(lista).getAllByRole("link");
    expect(links).toHaveLength(2);
    expect(links[0]!.getAttribute("href")).toBe("/app/itens/f62b1df4-e647-5230-9593-bfdaa7d2dbfb");
    await semViolacoes(container);
  });

  it("/zona-franca lista os itens contados no bloco", async () => {
    instalarApi();
    const { container } = renderApp("/zona-franca");
    const lista = await screen.findByRole("list", { name: "Itens da trilha Zona Franca" });
    expect(within(lista).getByRole("link", { name: /Suframa nº 912/ })).toBeTruthy();
    expect(screen.getByText("Nenhuma alteração de capítulo.")).toBeTruthy();
    await semViolacoes(container);
  });
});
