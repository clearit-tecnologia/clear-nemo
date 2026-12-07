import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Dashboard } from "../api/modelos";
import { fixture, instalarApi, renderApp, semViolacoes, textoDoSistema } from "./apoio";

const PENDENCIAS: NonNullable<Dashboard["pendencias"]> = {
  fila: { vigencia_nao_identificada: 2, classificacao_pendente: 0, tipo_outro: 1 },
  linha_de_base_agrupada: 0,
  extracao_falhou: 1,
  diagnostico_falhou: 0,
  fontes_silenciosas: 0,
  fontes_suspensas: 0,
  links: { vigencia_nao_identificada: "/feed?aba=governo", extracao_falhou: null },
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
    expect(within(p).getByRole("link", { name: "Vigência não identificada" }).getAttribute("href")).toBe("/app/feed?aba=governo");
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
