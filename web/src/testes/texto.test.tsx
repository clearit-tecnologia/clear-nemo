// Visualizador do texto extraído (PRESUMIDO fis-d008-visualizador-texto, spec 008 D008-15).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { TextoItem } from "../api/modelos";
import { destino } from "../util/rotas";
import { fixture, instalarApi, renderApp, semViolacoes, textoDoSistema } from "./apoio";

const ID = "ceacefe1-0d20-516c-adfd-ad386e85a6f2";
const ROTA = `GET /api/itens/${ID}/texto`;

function texto(mudar: Partial<TextoItem> = {}): TextoItem {
  return { ...fixture<TextoItem>("item_texto"), ...mudar };
}

function paginas(n: number): TextoItem["paginas"] {
  return Array.from({ length: n }, (_, i) => ({ n: i + 1, texto: `Art. ${i + 1}º Conteúdo da página ${i + 1}.\nParágrafo único.` }));
}

/** Lei montada (origem "capitulos"): `n` capítulos sintéticos com rótulo LIVRO > TÍTULO > CAPÍTULO, ~9 mil caracteres cada. */
function lei(n: number): TextoItem["paginas"] {
  const romano = (k: number) => ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"][(k - 1) % 10]!;
  return Array.from({ length: n }, (_, i) => {
    const livro = romano(Math.floor(i / 30) + 1);
    const titulo = romano(Math.floor(i / 10) % 3 + 1);
    const cap = romano((i % 10) + 1);
    const nome = `TEMA ${i + 1}`;
    const corpo = Array.from({ length: 40 }, (_, k) => `Art. ${i * 40 + k + 1}. Dispositivo sobre o tributo e a apuração ${k}.`).join("\n");
    return {
      n: i + 1,
      rotulo: `LIVRO ${livro} > TÍTULO ${titulo} > CAPÍTULO ${cap} — ${nome}`,
      texto: `CAPÍTULO ${cap} ${nome}\n${corpo}`.repeat(4),
    };
  });
}

const DOC_REAL = "https://www.gov.br/cgibs/resolucoes/15-apuracao-assistida";
const PAGINA_REAL = "https://www.gov.br/cgibs/noticias/15-apuracao-assistida";
const NOTA = "Documento fictício da demonstração: não existe no site oficial.";

describe("Texto extraído do item", () => {
  it("mostra título, fonte, versão, aviso com método e os links do documento e do original", async () => {
    instalarApi({ [ROTA]: { corpo: texto({ documento_url: DOC_REAL, url_fonte: PAGINA_REAL }) } });
    const { container } = renderApp(`/itens/${ID}/texto`);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Resolução CGIBS nº 38/2026 — apuração assistida do IBS" }),
    ).toBeTruthy();
    expect(screen.getByText("CGIBS — Resoluções")).toBeTruthy();
    const aviso = screen.getByRole("note", { name: "Sobre este texto" });
    expect(
      within(aviso).getByText("Texto lido do documento guardado pelo Nemo. Em caso de dúvida, vale o documento original."),
    ).toBeTruthy();
    expect(within(aviso).getByText(/Lido a partir de: texto puro/)).toBeTruthy();
    // Detalhes técnicos (programa de leitura, impressão digital) ficam recolhidos em "Dados para auditoria".
    const auditoria = screen.getByText("Dados para auditoria").closest("details") as HTMLDetailsElement;
    expect(auditoria.open).toBe(false);
    expect(within(auditoria).getByText("semente-demo-1")).toBeTruthy();
    expect(within(auditoria).getByText("fb04dcb6970e")).toBeTruthy();
    expect(within(aviso).queryByText("semente-demo-1")).toBeNull();
    expect(screen.getByText("Versão do documento").nextElementSibling?.textContent).toBe("2");

    const doc = screen.getByRole("link", { name: /Abrir o documento na fonte/ });
    expect(doc.getAttribute("href")).toBe(DOC_REAL);
    expect(doc.getAttribute("rel")).toContain("noopener");
    const original = screen.getByRole("link", { name: "Abrir ou baixar o original arquivado" });
    expect(original.getAttribute("href")).toBe(`/itens/${ID}/versoes/12/original`); // download do servidor, fora da SPA
    expect(screen.getByRole("link", { name: /Abrir a página da fonte/ }).getAttribute("href")).toBe(PAGINA_REAL);
    expect(screen.queryByText(NOTA)).toBeNull();
    expect(screen.getByRole("link", { name: "Voltar ao item" }).getAttribute("href")).toBe(`/app/itens/${ID}`);

    // Uma página só: sem sumário, título "Texto do documento", quebras preservadas.
    expect(screen.queryByRole("navigation", { name: /Ir para a página/ })).toBeNull();
    const pagina = container.querySelector("#p1")!;
    expect(within(pagina as HTMLElement).getByRole("heading", { level: 2, name: "Texto do documento" })).toBeTruthy();
    expect(pagina.querySelector(".texto-extraido__corpo")!.textContent).toBe(fixture<TextoItem>("item_texto").paginas[0]!.texto);
    await semViolacoes(container);
  });

  it("repassa ?versao= e ?extracao= à API (só dígitos)", async () => {
    const { chamadas } = instalarApi();
    const { unmount } = renderApp(`/itens/${ID}/texto?versao=12`);
    await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS/ });
    expect(chamadas.some((c) => c.url === `/api/itens/${ID}/texto?versao=12`)).toBe(true);
    unmount();
    renderApp(`/itens/${ID}/texto?extracao=41`);
    await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS/ });
    expect(chamadas.some((c) => c.url === `/api/itens/${ID}/texto?extracao=41`)).toBe(true);
  });

  it("texto com <script> e HTML aparece literal, nunca vira elemento", async () => {
    const malicioso = '<script>alert("x")</script><img src=x onerror="alert(1)"><b>negrito</b> R$ 10,00';
    instalarApi({ [ROTA]: { corpo: texto({ titulo: "<i>Título</i>", paginas: [{ n: 1, texto: malicioso }] }) } });
    const { container } = renderApp(`/itens/${ID}/texto`);
    expect(await screen.findByRole("heading", { level: 1, name: "<i>Título</i>" })).toBeTruthy();
    const corpo = container.querySelector(".texto-extraido__corpo")!;
    expect(corpo.textContent).toBe(malicioso);
    expect(container.querySelector("script, img, b, i")).toBeNull();
    // Texto da fonte fica em .trecho-fonte (RN10: o sistema não escreve "R$").
    expect(textoDoSistema(container)).not.toContain("R$");
  });

  it("muitas páginas: âncora por página (#pN) e sumário com link para cada uma", async () => {
    instalarApi({ [ROTA]: { corpo: texto({ paginas: paginas(6) }) } });
    const { container } = renderApp(`/itens/${ID}/texto#p3`);
    const nav = await screen.findByRole("navigation", { name: "Ir para a página (6)" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["#p1", "#p2", "#p3", "#p4", "#p5", "#p6"]);
    for (let n = 1; n <= 6; n++) {
      const s = container.querySelector(`#p${n}`) as HTMLElement;
      expect(within(s).getByRole("heading", { level: 2, name: `Página ${n} de 6` })).toBeTruthy();
      expect(s.textContent).toContain(`Conteúdo da página ${n}.`);
    }
    expect(screen.getAllByRole("link", { name: "Voltar à lista de páginas" })).toHaveLength(6);
    await semViolacoes(container);
  });

  it("busca: realça as ocorrências (sem acento e sem caixa) e aponta as páginas", async () => {
    instalarApi({
      [ROTA]: {
        corpo: texto({
          paginas: [
            { n: 1, texto: "A apuração do IBS." },
            { n: 2, texto: "Sem nada aqui." },
            { n: 3, texto: "APURACAO assistida; apuração final." },
          ],
        }),
      },
    });
    const { container } = renderApp(`/itens/${ID}/texto`);
    await userEvent.type(await screen.findByRole("searchbox", { name: "Buscar no texto" }), "apuração");
    await waitFor(() => expect(screen.getByText("3 ocorrências em 2 páginas.")).toBeTruthy());
    const marcas = Array.from(container.querySelectorAll(".texto-extraido__corpo mark")).map((m) => m.textContent);
    expect(marcas).toEqual(["apuração", "APURACAO", "apuração"]);
    // O texto continua igual: o realce não muda nem injeta HTML.
    expect(container.querySelector("#p3 .texto-extraido__corpo")!.textContent).toBe("APURACAO assistida; apuração final.");
    expect(within(screen.getByText(/Páginas com resultado/)).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual([
      "#p1",
      "#p3",
    ]);
    await semViolacoes(container);

    await userEvent.clear(screen.getByRole("searchbox", { name: "Buscar no texto" }));
    await userEvent.type(screen.getByRole("searchbox", { name: "Buscar no texto" }), "<script>");
    await waitFor(() => expect(screen.getByText("Nenhuma ocorrência.")).toBeTruthy());
    expect(container.querySelector("mark")).toBeNull();
  });

  it("capítulo e texto dos metadados explicam a origem", async () => {
    instalarApi({
      [ROTA]: {
        corpo: texto({ origem_texto: "capitulo", capitulo: { rotulo: "Capítulo II", titulo: "Do split payment" } }),
      },
    });
    const { unmount } = renderApp(`/itens/${ID}/texto`);
    expect(await screen.findByText("Capítulo II — Do split payment")).toBeTruthy();
    expect(screen.getByText(/é um capítulo do texto compilado/)).toBeTruthy();
    unmount();

    instalarApi({
      [ROTA]: {
        corpo: texto({ origem_texto: "metadados_item", versao: null, documento_url: null, url_fonte: PAGINA_REAL, metodo: "pdf_ocr" }),
      },
    });
    renderApp(`/itens/${ID}/texto`);
    expect(await screen.findByText(/não tem documento arquivado/)).toBeTruthy();
    expect(screen.getByText(/reconhecimento óptico \(OCR\)/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Abrir o documento na fonte/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /original arquivado/ })).toBeNull();
    // Sem documento, o link da página da fonte continua.
    expect(screen.getByRole("link", { name: /Abrir a página da fonte/ })).toBeTruthy();
  });

  it("endereços fictícios (.invalid): só a nota, sem link externo (o documento é o desta tela)", async () => {
    expect(fixture<TextoItem>("item_texto").documento_url).toMatch(/^https:\/\/demo\.invalid\//);
    instalarApi();
    const { container } = renderApp(`/itens/${ID}/texto`);
    await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS/ });
    expect(screen.getAllByText(NOTA)).toHaveLength(1);
    expect(screen.queryByRole("link", { name: /Abrir o documento na fonte|Abrir a página da fonte/ })).toBeNull();
    expect(screen.queryByRole("link", { name: "Ver o documento no painel" })).toBeNull();
    expect(container.querySelector('a[href*=".invalid"]')).toBeNull();
    // O original arquivado continua.
    expect(screen.getByRole("link", { name: "Abrir ou baixar o original arquivado" })).toBeTruthy();
    await semViolacoes(container);
  });

  it("URL do documento que não é http(s) não vira link", async () => {
    instalarApi({ [ROTA]: { corpo: texto({ documento_url: "javascript:alert(1)" }) } });
    renderApp(`/itens/${ID}/texto`);
    await screen.findByRole("heading", { level: 1, name: /Resolução CGIBS/ });
    expect(screen.queryByRole("link", { name: /Abrir o documento na fonte/ })).toBeNull();
  });

  it("404: 'Este item não tem texto extraído' com volta ao item", async () => {
    instalarApi({ [ROTA]: { status: 404, corpo: { erro: "nao_encontrado", mensagem: "Sem texto extraído." } } });
    const { container } = renderApp(`/itens/${ID}/texto`);
    expect(await screen.findByText("Este item não tem texto extraído")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Voltar ao item" }).every((a) => a.getAttribute("href") === `/app/itens/${ID}`)).toBe(
      true,
    );
    await semViolacoes(container);
  });

  it("503: avisa que o armazenamento não respondeu e permite tentar de novo", async () => {
    const { chamadas } = instalarApi({
      [ROTA]: { status: 503, corpo: { erro: "indisponivel", mensagem: "Armazenamento indisponível." } },
    });
    renderApp(`/itens/${ID}/texto`);
    const alerta = await screen.findByRole("alert");
    expect(within(alerta).getByText("Texto indisponível agora")).toBeTruthy();
    const antes = chamadas.filter((c) => c.url.startsWith(`/api/itens/${ID}/texto`)).length;
    await userEvent.click(within(alerta).getByRole("button", { name: "Tentar de novo" }));
    await waitFor(() => expect(chamadas.filter((c) => c.url.startsWith(`/api/itens/${ID}/texto`)).length).toBe(antes + 1));
  });

  it("o href da API (/itens/{id}/texto?…) vira rota da SPA preservando query e âncora", () => {
    expect(destino(`/itens/${ID}/texto`)).toEqual({ tipo: "spa", para: `/itens/${ID}/texto` });
    expect(destino(`/itens/${ID}/texto?versao=12#p3`)).toEqual({ tipo: "spa", para: `/itens/${ID}/texto?versao=12#p3` });
    expect(destino(`/itens/${ID}/texto/?extracao=41`)).toEqual({ tipo: "spa", para: `/itens/${ID}/texto?extracao=41` });
  });
  it("lei montada (capitulos): aviso, sumário pelos rótulos, títulos das seções e âncoras", async () => {
    const caps = [
      { n: 1, rotulo: "LIVRO I > TÍTULO I > CAPÍTULO I — DISPOSIÇÕES PRELIMINARES", texto: "CAPÍTULO I DISPOSIÇÕES PRELIMINARES\nArt. 1º Fica instituído o IBS." },
      { n: 2, rotulo: "LIVRO I > TÍTULO I > CAPÍTULO II — DO FATO GERADOR", texto: "CAPÍTULO II DO FATO GERADOR\nArt. 3º Considera-se ocorrido." },
      { n: 3, rotulo: "LIVRO I > TÍTULO II > CAPÍTULO I — DO SPLIT PAYMENT", texto: "CAPÍTULO I DO SPLIT PAYMENT\nArt. 31. Recolhimento na liquidação." },
    ];
    instalarApi({ [ROTA]: { corpo: texto({ origem_texto: "capitulos", paginas: caps }) } });
    const { container } = renderApp(`/itens/${ID}/texto#p3`);
    const nav = await screen.findByRole("navigation", { name: "Sumário (3 capítulos)" });
    // Sumário sempre visível com rótulos (mesmo com menos de 4 seções); caminho em texto menor, agrupado.
    expect(within(nav).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["CAPÍTULO I — DISPOSIÇÕES PRELIMINARES", "#p1"],
      ["CAPÍTULO II — DO FATO GERADOR", "#p2"],
      ["CAPÍTULO I — DO SPLIT PAYMENT", "#p3"],
    ]);
    expect(Array.from(nav.querySelectorAll(".texto-extraido__caminho")).map((e) => e.textContent)).toEqual([
      "LIVRO I › TÍTULO I",
      "LIVRO I › TÍTULO II",
    ]);
    expect(screen.getByText(/Lei montada a partir dos capítulos extraídos \(3 capítulos\)/)).toBeTruthy();
    expect(screen.queryByRole("navigation", { name: /Ir para a página/ })).toBeNull();

    for (const c of caps) {
      const s = container.querySelector(`#p${c.n}`) as HTMLElement;
      const nome = c.rotulo.split(" > ").pop()!;
      const h = within(s).getByRole("heading", { level: 2 });
      expect(h.textContent).toContain(nome);
      expect(h.className).toContain("texto-extraido__titulo-pagina--capitulo");
      expect(h.textContent).not.toMatch(/Página \d/);
      // O texto da fonte fica como veio (repete o capítulo), separado do título.
      expect(s.querySelector(".texto-extraido__corpo")!.textContent).toBe(c.texto);
    }
    expect(screen.getByRole("heading", { level: 2, name: "LIVRO I › TÍTULO II: CAPÍTULO I — DO SPLIT PAYMENT" })).toBeTruthy();
    const voltar = screen.getAllByRole("link", { name: "Voltar ao sumário" });
    expect(voltar).toHaveLength(3);
    expect(voltar[0]!.getAttribute("href")).toBe(`#${nav.id}`);
    expect(screen.queryByRole("link", { name: "Voltar à lista de páginas" })).toBeNull();
    await semViolacoes(container);
  });

  it("lei grande (60 capítulos, ~530 mil caracteres): busca conta tudo, aponta capítulos e limita o realce", async () => {
    const caps = lei(60);
    expect(caps.reduce((s, p) => s + p.texto.length, 0)).toBeGreaterThan(500_000);
    instalarApi({ [ROTA]: { corpo: texto({ origem_texto: "capitulos", paginas: caps }) } });
    const { container } = renderApp(`/itens/${ID}/texto`);
    const nav = await screen.findByRole("navigation", { name: "Sumário (60 capítulos)" });
    expect(within(nav).getAllByRole("link")).toHaveLength(60);
    expect(container.querySelectorAll(".texto-extraido--capitulos > section")).toHaveLength(60);
    const busca = screen.getByRole("searchbox", { name: "Buscar no texto" });

    // Termo raro: 4 ocorrências (o texto repete) num capítulo só, com link e caminho.
    await userEvent.type(busca, "Art. 1234.");
    await waitFor(() => expect(screen.getByText("4 ocorrências em 1 capítulo.")).toBeTruthy());
    const achados = container.querySelector(".texto-extraido__achados") as HTMLElement;
    const link = within(achados).getByRole("link");
    expect(link.textContent).toBe("CAPÍTULO I — TEMA 31");
    expect(link.getAttribute("href")).toBe("#p31");
    expect(achados.textContent).toContain("LIVRO II › TÍTULO I");
    expect(container.querySelectorAll("#p31 mark")).toHaveLength(4);

    // Termo comum (sem acento): 60 × 4 × 40 = 9.600 ocorrências; só as primeiras 1.000 são realçadas, com aviso.
    await userEvent.clear(busca);
    await userEvent.type(busca, "APURACAO");
    await waitFor(() => expect(screen.getByText(/^9\.600 ocorrências em 60 capítulos\./)).toBeTruthy());
    expect(screen.getByRole("status").textContent).toContain("Realçadas só as primeiras 1.000");
    expect(container.querySelectorAll(".texto-extraido__corpo mark")).toHaveLength(1000);
    expect(container.querySelector("#p1 mark")!.textContent).toBe("apuração");
    expect(container.querySelector("#p60 mark")).toBeNull();
    await semViolacoes(container);
  }, 30_000); // o axe sobre ~530 mil caracteres leva alguns segundos no jsdom

  it("busca com debounce: não busca a cada tecla", async () => {
    instalarApi({ [ROTA]: { corpo: texto({ paginas: [{ n: 1, texto: "A apuração do IBS." }] }) } });
    renderApp(`/itens/${ID}/texto`);
    const busca = await screen.findByRole("searchbox", { name: "Buscar no texto" });
    await userEvent.type(busca, "ibs");
    // Logo após digitar, ainda mostra a dica; o resultado chega depois da espera.
    expect(screen.getByRole("status").textContent).toMatch(/Digite ao menos|Buscando/);
    await waitFor(() => expect(screen.getByText("1 ocorrência.")).toBeTruthy());
  });
});
