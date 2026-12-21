// Contraste WCAG 2.1 AA dos tokens do app, nos dois temas: texto ≥ 4,5:1; foco, bordas de controle e marcas ≥ 3:1.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(process.cwd(), "src/estilos/tokens.css"), "utf8");

function bloco(seletor: string): Record<string, string> {
  const i = css.indexOf(seletor);
  if (i < 0) throw new Error(`bloco ${seletor} ausente`);
  const ini = css.indexOf("{", i + seletor.length);
  let nivel = 0;
  let fim = ini;
  for (; fim < css.length; fim++) {
    if (css[fim] === "{") nivel++;
    if (css[fim] === "}" && --nivel === 0) break;
  }
  const vars: Record<string, string> = {};
  for (const m of css.slice(ini, fim).matchAll(/(--cor-[a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{6})/g)) vars[m[1]!] = m[2]!;
  return vars;
}

function luminancia(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const [r, g, b] = c.map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function razao(a: string, b: string): number {
  const [x, y] = [luminancia(a), luminancia(b)].sort((p, q) => q - p) as [number, number];
  return (x + 0.05) / (y + 0.05);
}

const TEXTO: Array<[string, string]> = [
  ["--cor-texto", "--cor-fundo"],
  ["--cor-texto", "--cor-fundo-suave"],
  ["--cor-texto-suave", "--cor-fundo"],
  ["--cor-texto-suave", "--cor-fundo-suave"],
  ["--cor-texto", "--cor-citacao-fundo"],
  ["--cor-link", "--cor-fundo"],
  ["--cor-link", "--cor-fundo-suave"],
  ["--cor-cabecalho-texto", "--cor-cabecalho-fundo"],
  ["--cor-cabecalho-suave", "--cor-cabecalho-fundo"],
  ["--cor-primario-texto", "--cor-primario-fundo"],
  ["--cor-primario-texto", "--cor-primario-fundo-hover"],
  ["--cor-secundario-texto", "--cor-fundo"],
  ["--cor-secundario-texto", "--cor-secundario-hover"],
  ["--cor-alta-texto", "--cor-fundo"],
  ["--cor-media-texto", "--cor-fundo"],
  ["--cor-baixa-texto", "--cor-fundo"],
  ["--cor-nsa-texto", "--cor-fundo"],
  ["--cor-ia-texto", "--cor-fundo"],
  ["--cor-sucesso-texto", "--cor-sucesso-fundo"],
  ["--cor-erro-texto", "--cor-erro-fundo"],
  ["--cor-aviso-texto", "--cor-fundo-suave"],
  ["--cor-demo-texto", "--cor-demo-fundo"],
  // Início: cartões em superfície, abertura em gradiente (as duas pontas), pílulas e chips
  ["--cor-texto", "--cor-superficie"],
  ["--cor-texto-suave", "--cor-superficie"],
  ["--cor-link", "--cor-superficie"],
  ["--cor-secundario-texto", "--cor-superficie"],
  ["--cor-texto", "--cor-abertura-de"],
  ["--cor-texto", "--cor-abertura-ate"],
  ["--cor-texto-suave", "--cor-abertura-de"],
  ["--cor-texto-suave", "--cor-abertura-ate"],
  ["--cor-texto", "--cor-abertura-curva"],
  ["--cor-texto-suave", "--cor-abertura-curva"],
  // Marca Nemo: texto que passa por cima das ondas da decoração "mar de dados"
  ["--cor-texto", "--cor-mar-onda-frente"],
  ["--cor-texto-suave", "--cor-mar-onda-frente"],
  ["--cor-link", "--cor-mar-onda-frente"],
  ["--cor-texto-suave", "--cor-chip-fundo"],
  ["--cor-alta-texto", "--cor-alta-fundo"],
  ["--cor-media-texto", "--cor-media-fundo"],
  ["--cor-baixa-texto", "--cor-baixa-fundo"],
  ["--cor-texto", "--cor-citacao-tinta-fundo"],
  // Feed e Detalhe: pílula "não se aplica", Sugestão da IA, links da fonte na abertura, aviso e erro
  ["--cor-nsa-texto", "--cor-nsa-fundo"],
  ["--cor-ia-texto", "--cor-ia-fundo"],
  ["--cor-texto-suave", "--cor-ia-fundo"],
  ["--cor-texto", "--cor-ia-fundo"],
  ["--cor-link", "--cor-abertura-de"],
  ["--cor-link", "--cor-abertura-ate"],
  ["--cor-alta-texto", "--cor-abertura-ate"],
  ["--cor-aviso-texto", "--cor-aviso-fundo"],
  ["--cor-texto", "--cor-erro-fundo"],
  ["--cor-texto", "--cor-chip-fundo"],
  ["--cor-secundario-texto", "--cor-secundario-hover"],
  // Painel e Descartados: etiquetas de alerta, chips grandes e o painel de ação em fundo suave
  ["--cor-alta-texto", "--cor-superficie"],
  ["--cor-media-texto", "--cor-superficie"],
  ["--cor-link", "--cor-superficie"],
  ["--cor-texto-suave", "--cor-fundo-suave"],
  ["--cor-secundario-texto", "--cor-fundo-suave"],
  ["--cor-erro-texto", "--cor-fundo-suave"],
  // Lote 2: sugestão da IA e resposta do chatbot sobre o fundo lavanda; links e citações nele
  ["--cor-link", "--cor-ia-fundo"],
  ["--cor-secundario-texto", "--cor-ia-fundo"],
  ["--cor-aviso-texto", "--cor-ia-fundo"],
  ["--cor-texto", "--cor-aviso-fundo"],
  // Rodada de UI (21/12/2026): hover visível (linhas de tabela, menu, sublinks), zebra das tabelas e selos unificados
  ["--cor-texto", "--cor-hover-fundo"],
  ["--cor-texto-suave", "--cor-hover-fundo"],
  ["--cor-link", "--cor-hover-fundo"],
  ["--cor-secundario-texto", "--cor-hover-fundo"],
  ["--cor-texto", "--cor-zebra"],
  ["--cor-texto-suave", "--cor-zebra"],
  ["--cor-link", "--cor-zebra"],
  ["--cor-ia-texto", "--cor-superficie"],
  ["--cor-sucesso-texto", "--cor-superficie"],
  ["--cor-aviso-texto", "--cor-superficie"],
  ["--cor-erro-texto", "--cor-superficie"],
  ["--cor-nsa-texto", "--cor-superficie"],
  ["--cor-texto-suave", "--cor-nsa-fundo"],
  ["--cor-texto-suave", "--cor-superficie"],
  // Identidade ClearIT (21/12/2026): texto do botão principal nas duas pontas do degradê azul
  ["--cor-primario-texto", "--cor-primario-fundo-2"],
  ["--cor-alta-texto", "--cor-media-fundo"],
  ["--cor-aviso-texto", "--cor-media-fundo"],
];

const NAO_TEXTO: Array<[string, string]> = [
  ["--cor-foco", "--cor-fundo"],
  ["--cor-foco", "--cor-fundo-suave"],
  ["--cor-cabecalho-foco", "--cor-cabecalho-fundo"],
  ["--cor-borda-controle", "--cor-fundo"],
  ["--cor-secundario-borda", "--cor-fundo"],
  ["--cor-alta-marca", "--cor-fundo"],
  ["--cor-media-marca", "--cor-fundo"],
  ["--cor-baixa-marca", "--cor-fundo"],
  ["--cor-erro-texto", "--cor-fundo"],
  ["--cor-foco", "--cor-superficie"],
  ["--cor-foco", "--cor-abertura-ate"],
  ["--cor-alta-marca", "--cor-superficie"],
  ["--cor-media-marca", "--cor-superficie"],
  ["--cor-baixa-marca", "--cor-superficie"],
  ["--cor-borda-controle", "--cor-superficie"],
  ["--cor-foco", "--cor-ia-fundo"],
  ["--cor-ia-marca", "--cor-ia-fundo"],
  ["--cor-media-marca", "--cor-fundo"],
  ["--cor-borda-controle", "--cor-fundo-suave"],
  ["--cor-borda-controle", "--cor-ia-fundo"],
  ["--cor-secundario-borda", "--cor-ia-fundo"],
  // 008-T09: o botão pressionado (.grupo-botoes, "Minhas ações") se distingue pelo preenchimento (WCAG 1.4.11)
  ["--cor-primario-fundo", "--cor-superficie"],
  ["--cor-primario-fundo", "--cor-fundo"],
  // Rodada de UI (21/12/2026): borda de realce ao passar o mouse/focar em cartões e foco sobre o hover
  ["--cor-borda-hover", "--cor-superficie"],
  ["--cor-borda-hover", "--cor-fundo"],
  ["--cor-foco", "--cor-hover-fundo"],
  ["--cor-borda-controle", "--cor-zebra"],
  ["--cor-primario-fundo", "--cor-hover-fundo"],
  ["--cor-ia-marca", "--cor-superficie"],
  ["--cor-baixa-marca", "--cor-fundo"],
  ["--cor-nsa-marca", "--cor-fundo"],
  ["--cor-cabecalho-foco", "--cor-cabecalho-fundo"],
];

describe.each([
  ["claro", ':root[data-tema="claro"]'],
  ["escuro (sistema)", ':root:not([data-tema="claro"])'],
  ["escuro (manual)", ':root[data-tema="escuro"]'],
])("contraste AA no tema %s", (_nome, seletor) => {
  const v = bloco(seletor);
  it.each(TEXTO)("texto %s sobre %s ≥ 4,5:1", (a, b) => {
    expect(razao(v[a]!, v[b]!)).toBeGreaterThanOrEqual(4.5);
  });
  it.each(NAO_TEXTO)("%s sobre %s ≥ 3:1", (a, b) => {
    expect(razao(v[a]!, v[b]!)).toBeGreaterThanOrEqual(3);
  });
});

/** Matiz (0–360°) de uma cor #rrggbb. */
function matiz(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255) as [number, number, number];
  const max = Math.max(r, g, b);
  const d = max - Math.min(r, g, b);
  if (!d) return 0;
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return (h * 60 + 360) % 360;
}

it.each([
  ["claro", ':root[data-tema="claro"]'],
  ["escuro", ':root[data-tema="escuro"]'],
])("tema %s: a cor da IA (verde ClearIT) se distingue do azul das ações", (_n, seletor) => {
  const v = bloco(seletor);
  expect(Math.abs(matiz(v["--cor-ia-marca"]!) - matiz(v["--cor-primario-fundo"]!))).toBeGreaterThanOrEqual(25);
  expect(v["--cor-ia-fundo"]).not.toBe(v["--cor-superficie"]);
});

it("os dois blocos do tema escuro são iguais", () => {
  expect(bloco(':root:not([data-tema="claro"])')).toEqual(bloco(':root[data-tema="escuro"]'));
});
