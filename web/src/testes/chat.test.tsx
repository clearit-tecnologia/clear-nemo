import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ErroApi, LeitorSse, perguntarFluxo, type EventoFluxo } from "../api/api";
import type { ResultadoPergunta, Sessao } from "../api/modelos";
import {
  eventoSse,
  fixture,
  fluxoControlado,
  instalarApi,
  renderApp,
  respostaSse,
  semViolacoes,
  textoDoSistema,
  type Chamada,
} from "./apoio";

const ID = "6f1c2b9e-3d4a-4f6b-9c1e-2a7d5e8b0c11";

/** Fluxo SSE completo de uma resposta (recebida → fila 0 → documentos → gerando → frases → fim), com um ping. */
function fluxoDe(r: ResultadoPergunta): string {
  let id = 0;
  const ev = (nome: string, dados: unknown) => eventoSse(nome, dados, ++id);
  return [
    ev("recebida", {
      pergunta_id: ID,
      pergunta: r.pergunta,
      mascaras: r.mascaras,
      aviso_independente: r.aviso_independente,
      aviso_apos_s: 60,
      modo_demo: r.modo_demo,
    }),
    ": ping\n\n",
    ev("fila", { posicao: 0 }),
    ev("documentos", { citacoes: r.resposta.citacoes }),
    ev("gerando", {}),
    ...r.resposta.frases.map((f, i) => ev("frase", { i, texto: f.texto, citacoes: f.citacoes })),
    ev("fim", { resultado: r.resposta.resultado, resposta: r.resposta, pergunta_id: ID }),
  ].join("");
}

function sessaoSem(...tirar: string[]) {
  const s = fixture<Sessao>("sessao");
  return { ...s, permissoes: s.permissoes.filter((p) => !tirar.includes(p)) };
}

describe("Chatbot", () => {
  it("pergunta com CSRF e mostra a resposta da IA com citações", async () => {
    const { chamadas } = instalarApi({ "POST /api/chat/perguntas/fluxo": () => respostaSse(fluxoDe(fixture("chat_resposta")), 7) });
    const { container } = renderApp("/chat");
    await userEvent.type(await screen.findByLabelText("Sua pergunta"), "O split payment do IBS começa quando?");
    await userEvent.click(screen.getByRole("button", { name: "Perguntar" }));
    const respostas = await screen.findByRole("region", { name: "Respostas" });
    expect(within(respostas).getByText(/^Resposta da IA/)).toBeTruthy();
    expect(within(respostas).getByText(/Resposta gerada pela IA/)).toBeTruthy();
    expect(within(respostas).getByRole("link", { name: "Fonte 1" })).toBeTruthy();
    expect(within(respostas).getByText(/Resolução CGIBS nº 41\/2026/)).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe("/api/chat/perguntas/fluxo");
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.corpo).toEqual(fixture("corpo_pergunta"));
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    await semViolacoes(container);
    expect(textoDoSistema(container)).not.toContain("R$");
  });

  it("resposta mascarada aparece como texto, com o aviso fixo e o aviso de máscara", async () => {
    instalarApi({ "POST /api/chat/perguntas/fluxo": () => respostaSse(fluxoDe(fixture("chat_resposta_mascarada"))) });
    renderApp("/chat");
    await userEvent.type(await screen.findByLabelText("Sua pergunta"), "O cliente 123.456.789-09 do Órgão X entra no split payment?");
    await userEvent.click(screen.getByRole("button", { name: "Perguntar" }));
    const respostas = await screen.findByRole("region", { name: "Respostas" });
    expect(within(respostas).getByText("O cliente [CPF] do [cliente do setor público] entra no split payment?")).toBeTruthy();
    expect(within(respostas).getByText(/nome de cliente ou fornecedor foi mascarado/)).toBeTruthy();
    expect(
      within(respostas).getByText(/Mascarado na sua pergunta antes da busca e do registro: 1 CPF e 1 nome de cliente do setor público\./),
    ).toBeTruthy();
    expect(respostas.textContent).not.toContain("123.456.789-09");
  });

  it("sem máscara não mostra o aviso de máscara", async () => {
    instalarApi({ "POST /api/chat/perguntas/fluxo": () => respostaSse(fluxoDe(fixture("chat_resposta")), 7) });
    renderApp("/chat");
    await userEvent.type(await screen.findByLabelText("Sua pergunta"), "O split payment do IBS começa quando?");
    await userEvent.click(screen.getByRole("button", { name: "Perguntar" }));
    const respostas = await screen.findByRole("region", { name: "Respostas" });
    expect(within(respostas).queryByText(/Mascarado na sua pergunta/)).toBeNull();
  });

  it("citação com texto_href traz 'Ler o texto' (rota da SPA); sem o campo, não traz e não quebra", async () => {
    const r = fixture<ResultadoPergunta>("chat_resposta");
    const pergunta = async () => {
      renderApp("/chat");
      await userEvent.type(await screen.findByLabelText("Sua pergunta"), "O split payment do IBS começa quando?");
      await userEvent.click(screen.getByRole("button", { name: "Perguntar" }));
      return screen.findByRole("region", { name: "Respostas" });
    };
    instalarApi({ "POST /api/chat/perguntas/fluxo": () => respostaSse(fluxoDe(r)) });
    let respostas = await pergunta();
    const ler = await within(respostas).findByRole("link", { name: "Ler o texto da fonte 1" });
    expect(ler.getAttribute("href")).toBe("/app/itens/253623de-fbdf-5282-a6d2-281bd147096c/texto?extracao=300");
    document.body.innerHTML = "";

    const semCampo = {
      ...r,
      resposta: {
        ...r.resposta,
        citacoes: r.resposta.citacoes.map((c) => {
          const { texto_href: _fora, ...resto } = c as typeof c & { texto_href?: string | null };
          return resto;
        }),
      },
    };
    instalarApi({ "POST /api/chat/perguntas/fluxo": () => respostaSse(fluxoDe(semCampo as ResultadoPergunta)) });
    respostas = await pergunta();
    await within(respostas).findByRole("link", { name: "Fonte 1" });
    expect(within(respostas).queryByRole("link", { name: /Ler o texto/ })).toBeNull();
    expect(within(respostas).getByText(/Resolução CGIBS nº 41\/2026/)).toBeTruthy();
  });

  it("sem sinais de mercado, mesmo se a API antiga ainda mandasse `sinais`", async () => {
    const r = fixture<ResultadoPergunta>("chat_resposta");
    const antigo = { ...r, resposta: { ...r.resposta, sinais: [{ titulo: "Manchete de mercado", fonte_nome: "Jornal", url: "https://x.example" }] } };
    instalarApi({ "POST /api/chat/perguntas/fluxo": () => respostaSse(fluxoDe(antigo as ResultadoPergunta)) });
    renderApp("/chat");
    await userEvent.type(await screen.findByLabelText("Sua pergunta"), "O split payment do IBS começa quando?");
    await userEvent.click(screen.getByRole("button", { name: "Perguntar" }));
    const respostas = await screen.findByRole("region", { name: "Respostas" });
    expect(respostas.textContent).not.toMatch(/Sinais de mercado/i);
    expect(respostas.textContent).not.toContain("Manchete de mercado");
    expect(respostas.textContent).not.toContain("Sem fonte oficial");
  });

  it("citação de norma traz versão vigente, hash curto e link para o original; diagnóstico traz o rótulo", async () => {
    instalarApi({ "POST /api/chat/perguntas/fluxo": () => respostaSse(fluxoDe(fixture("chat_resposta")), 7) });
    const { container } = renderApp("/chat");
    await userEvent.type(await screen.findByLabelText("Sua pergunta"), "O split payment do IBS começa quando?");
    await userEvent.click(screen.getByRole("button", { name: "Perguntar" }));
    const respostas = await screen.findByRole("region", { name: "Respostas" });
    const nt = container.querySelector("#resposta-1-citacao-2") as HTMLElement;
    expect(nt.textContent).toContain("versão 2 (vigente)");
    expect(within(nt).getByText("3b8e1f0c9a72").tagName).toBe("CODE");
    const original = within(nt).getByRole("link", { name: "Abrir o original arquivado da fonte 2" });
    expect(original.getAttribute("href")).toBe("/itens/54fdfd26-4256-5895-8d6c-a42afde81748/versoes/41/original");
    const diag = container.querySelector("#resposta-1-citacao-3") as HTMLElement;
    expect(within(diag).getByText("Diagnóstico aprovado por ana em 15/12/2026")).toBeTruthy();
    expect(within(diag).queryByRole("link", { name: /original arquivado/ })).toBeNull();
    expect(within(diag).getByRole("link", { name: /Decreto fictício/ }).getAttribute("href")).toBe(
      "/app/revisao/8f0c2a7e-5b1d-4c3e-9a6f-2d4b7e1c9a30",
    );
    const sem = container.querySelector("#resposta-1-citacao-1") as HTMLElement;
    expect(sem.textContent).not.toContain("versão");
    expect(within(sem).queryByRole("link", { name: /original arquivado/ })).toBeNull();
    expect(screen.getByText(/Resposta recebida: Respondida\./)).toBeTruthy();
    await semViolacoes(respostas);
  });

  it("503: avisa a indisponibilidade, mantém a pergunta e deixa tentar de novo", async () => {
    let vez = 0;
    const { chamadas } = instalarApi({
      "POST /api/chat/perguntas/fluxo": () =>
        ++vez === 1
          ? {
              status: 503,
              corpo: {
                erro: "indisponivel",
                mensagem: "O chatbot está indisponível: a lista de clientes e fornecedores não respondeu. Nada foi gravado.",
              },
            }
          : respostaSse(fluxoDe(fixture("chat_resposta"))),
    });
    const { container } = renderApp("/chat");
    const campo = await screen.findByLabelText("Sua pergunta");
    await userEvent.type(campo, "O split payment do IBS começa quando?");
    await userEvent.click(screen.getByRole("button", { name: "Perguntar" }));
    const alerta = await screen.findByRole("alert");
    expect(within(alerta).getByText("Perguntas indisponíveis")).toBeTruthy();
    expect(within(alerta).getByText(/Nada foi gravado/)).toBeTruthy();
    expect((campo as HTMLTextAreaElement).value).toBe("O split payment do IBS começa quando?");
    expect(campo.getAttribute("aria-invalid")).toBeNull();
    expect(screen.queryByRole("region", { name: "Respostas" })).toBeNull();
    await semViolacoes(container);
    await userEvent.click(within(alerta).getByRole("button", { name: "Tentar de novo" }));
    expect(await screen.findByRole("region", { name: "Respostas" })).toBeTruthy();
    expect(screen.queryByText("Perguntas indisponíveis")).toBeNull();
    expect(chamadas.filter((c) => c.metodo === "POST")).toHaveLength(2);
  });

  it("pergunta vazia mostra erro em pt-BR sem chamar a API", async () => {
    const { chamadas } = instalarApi();
    renderApp("/chat");
    await userEvent.click(await screen.findByRole("button", { name: "Perguntar" }));
    expect(await screen.findByText("Escreva a pergunta.")).toBeTruthy();
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("histórico próprio para quem não audita: sem alternância, com resposta, fontes, versão e citado", async () => {
    const { chamadas } = instalarApi({ "GET /api/sessao": { corpo: sessaoSem("ver_auditoria") } });
    const { container } = renderApp("/chat");
    const secao = await screen.findByRole("region", { name: "Histórico de perguntas" });
    expect(await within(secao).findByText("O split payment do IBS começa quando?")).toBeTruthy();
    expect(within(secao).queryByRole("button", { name: "Histórico global" })).toBeNull();
    expect(within(secao).queryByText(/administradora/)).toBeNull();
    const urls = chamadas.filter((c) => c.url.startsWith("/api/chat/historico")).map((c) => c.url);
    expect(urls).toEqual(["/api/chat/historico"]);
    // escopo próprio: não repete o nome de quem perguntou
    expect(within(secao).queryByText(/leo \(leitura\)/)).toBeNull();
    container.querySelectorAll("details").forEach((d) => (d.open = true));
    const nt = container.querySelector('[id$="-fonte-2"]') as HTMLElement;
    expect(nt.textContent).toContain("versão 2");
    expect(nt.textContent).not.toContain("(vigente)");
    expect(within(nt).getByText("Citado na resposta")).toBeTruthy();
    expect(within(nt).getByRole("link", { name: "Abrir o original arquivado da fonte 2" })).toBeTruthy();
    const diag = container.querySelector('[id$="-fonte-3"]') as HTMLElement;
    expect(within(diag).getByText("Diagnóstico aprovado por ana em 15/12/2026")).toBeTruthy();
    expect(within(diag).getByText("Consultado, não citado")).toBeTruthy();
    expect(within(secao).getAllByText(/Disciplina o recolhimento/).length).toBeGreaterThan(0);
    expect(within(secao).getAllByText(/Versões usadas: modelo fixo-demo · instruções v2/).length).toBe(2);
    await semViolacoes(container);
  });

  it("administradora alterna entre o próprio histórico e o global (escopo=global)", async () => {
    const global = { ...fixture<Record<string, unknown>>("chat_historico"), escopo: "global" };
    const { chamadas } = instalarApi({
      "GET /api/chat/historico": (c) => ({ corpo: c.url.includes("escopo=global") ? global : fixture("chat_historico") }),
    });
    const { container } = renderApp("/chat");
    const secao = await screen.findByRole("region", { name: "Histórico de perguntas" });
    const meu = await within(secao).findByRole("button", { name: "Meu histórico" });
    const todos = within(secao).getByRole("button", { name: "Histórico global" });
    expect(meu.getAttribute("aria-pressed")).toBe("true");
    expect(todos.getAttribute("aria-pressed")).toBe("false");
    await within(secao).findByRole("list", { name: "Minhas perguntas" });
    await userEvent.click(todos);
    expect(todos.getAttribute("aria-pressed")).toBe("true");
    await within(secao).findByRole("list", { name: "Perguntas de todas as pessoas" });
    expect(within(secao).getAllByText(/leo \(leitura\)/).length).toBeGreaterThan(0);
    expect(chamadas.some((c) => c.url === "/api/chat/historico?escopo=global")).toBe(true);
    await semViolacoes(container);
  });

  it("histórico global negado (403) mostra sem permissão", async () => {
    instalarApi({
      "GET /api/chat/historico": (c) =>
        c.url.includes("escopo=global") ? { status: 403, corpo: fixture("erro_perfil") } : { corpo: fixture("chat_historico") },
    });
    renderApp("/chat");
    const secao = await screen.findByRole("region", { name: "Histórico de perguntas" });
    fireEvent.click(await within(secao).findByRole("button", { name: "Histórico global" }));
    expect(await within(secao).findByText("Sem permissão")).toBeTruthy();
  });

  it("registro antigo `sem_base_oficial` aparece só como rótulo de histórico", async () => {
    const h = fixture<{ linhas: Record<string, unknown>[] }>("chat_historico");
    h.linhas[2] = { ...h.linhas[2], resultado: "sem_base_oficial" };
    instalarApi({ "GET /api/chat/historico": { corpo: h } });
    renderApp("/chat");
    expect(await screen.findByText(/Sem fonte oficial \(registro antigo\)/)).toBeTruthy();
  });

  it("sem usar_chatbot não há formulário nem histórico", async () => {
    const { chamadas } = instalarApi({ "GET /api/sessao": { corpo: sessaoSem("ver_auditoria", "usar_chatbot") } });
    renderApp("/chat");
    expect(await screen.findByText("O seu perfil não faz perguntas ao Nemo.")).toBeTruthy();
    expect(screen.queryByLabelText("Sua pergunta")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Histórico de perguntas" })).toBeNull();
    await waitFor(() => expect(chamadas.some((c) => c.url.startsWith("/api/chat/historico"))).toBe(false));
  });
});

// ---------------------------------------------------------------------------------------------------------------
// Streaming, fila, cancelamento e estado da IA (lote 2: CA007-07, 09, 11, 12, 13)

const FLUXO_TXT = readFileSync(resolve(process.cwd(), "../tests/fixtures/api/chat_fluxo.txt"), "utf8");
const RECEBIDA = {
  pergunta_id: ID,
  pergunta: "O split payment do IBS começa quando?",
  mascaras: { cnpj: 0, cpf: 0, cliente_publico: 0, cliente_privado: 0, fornecedor: 0 },
  aviso_independente: "Cada pergunta é respondida isoladamente; o chatbot não lembra perguntas anteriores.",
  aviso_apos_s: 60,
  modo_demo: false,
};

/** Instala a API com o POST de streaming controlado pelo teste (um fluxo por envio). */
function instalarFluxo(extra: Parameters<typeof instalarApi>[0] = {}) {
  const fluxos: ReturnType<typeof fluxoControlado>[] = [];
  const api_ = instalarApi({
    "POST /api/chat/perguntas/fluxo": (c: Chamada) => {
      const f = fluxoControlado(c.sinal);
      fluxos.push(f);
      return f.resposta;
    },
    [`POST /api/chat/perguntas/${ID}/cancelar`]: { corpo: fixture("chat_cancelada") },
    ...extra,
  });
  let seq = 0;
  const enviar = async (nome: string, dados: unknown) => {
    await act(async () => {
      fluxos[fluxos.length - 1]!.enviar(eventoSse(nome, dados, ++seq));
      await new Promise((r) => setTimeout(r, 0));
    });
  };
  return { ...api_, fluxos, enviar };
}

async function perguntar(texto = "O split payment do IBS começa quando?") {
  const campo = await screen.findByLabelText("Sua pergunta");
  fireEvent.change(campo, { target: { value: texto } });
  fireEvent.click(screen.getByRole("button", { name: "Perguntar" }));
}

function cartao(): HTMLElement {
  return screen.getByRole("region", { name: /Pergunta em andamento|Pergunta cancelada|Não foi possível responder/ });
}

afterEach(() => {
  vi.useRealTimers();
});

describe("leitor SSE", () => {
  it("monta eventos partidos em qualquer ponto, com várias linhas data:, CRLF partido e ping", () => {
    const texto = "id: 1\r\nevent: frase\r\ndata: {\"a\":\r\ndata: 1}\r\n\r\n: ping\r\n\r\nevent: fim\ndata: {}\n\n";
    for (let corte = 1; corte < texto.length; corte++) {
      const l = new LeitorSse();
      const eventos = [...l.alimentar(texto.slice(0, corte)), ...l.alimentar(texto.slice(corte))];
      expect(eventos).toEqual([
        { evento: "frase", dados: '{"a":\n1}', id: "1" },
        { evento: "fim", dados: "{}", id: "1" },
      ]);
    }
  });

  it("ignora comentário, campo desconhecido e evento sem data; descarta evento incompleto", () => {
    const l = new LeitorSse();
    expect(l.alimentar(": ping\n\nretry: 10\nevent: x\n\nevent:fila\ndata:{\"posicao\":2}\n\nevent: frase\ndata: {")).toEqual([
      { evento: "fila", dados: '{"posicao":2}', id: null },
    ]);
  });

  it("lê a fixture do contrato em pedaços de 5 bytes (UTF-8 partido) e devolve o terminal `fim`", async () => {
    instalarApi({ "POST /api/chat/perguntas/fluxo": () => respostaSse(FLUXO_TXT, 5) });
    const vistos: EventoFluxo[] = [];
    const fim = await perguntarFluxo("O split payment do IBS começa quando?", (e) => vistos.push(e));
    expect(vistos.map((e) => e.tipo)).toEqual(["recebida", "fila", "fila", "documentos", "gerando", "frase", "frase", "fim"]);
    expect(fim.tipo).toBe("fim");
    const recebida = vistos[0];
    expect(recebida?.tipo === "recebida" && recebida.dados.pergunta).toBe("O split payment do IBS começa quando?");
  });

  it("stream que acaba sem evento terminal vira erro de conexão", async () => {
    const semFim = FLUXO_TXT.slice(0, FLUXO_TXT.indexOf("event: fim"));
    instalarApi({ "POST /api/chat/perguntas/fluxo": () => respostaSse(semFim, 64) });
    const erro = await perguntarFluxo("x", () => undefined).catch((e: unknown) => e);
    expect(erro).toBeInstanceOf(ErroApi);
    expect((erro as ErroApi).codigo).toBe("conexao");
  });

  it("recusa antes do stream (429) vira ErroApi com em_andamento_id", async () => {
    instalarApi({ "POST /api/chat/perguntas/fluxo": { status: 429, corpo: fixture("erro_chat_em_andamento") } });
    const erro = (await perguntarFluxo("x", () => undefined).catch((e: unknown) => e)) as ErroApi;
    expect(erro.status).toBe(429);
    expect(erro.codigo).toBe("pergunta_em_andamento");
    expect((erro.corpo as { em_andamento_id?: string }).em_andamento_id).toBe(ID);
  });

  it("abortar rejeita com AbortError; cancelar e estado usam as rotas do contrato", async () => {
    const { chamadas } = instalarFluxo({ "GET /api/chat/estado": { corpo: fixture("chat_estado") } });
    const controle = new AbortController();
    const p = perguntarFluxo("x", () => undefined, controle.signal);
    await new Promise((r) => setTimeout(r, 0));
    controle.abort();
    await expect(p).rejects.toMatchObject({ name: "AbortError" });
    await api.cancelarPergunta(ID);
    expect((await api.estadoChat()).minha?.posicao).toBe(2);
    const cancelar = chamadas.find((c) => c.url.endsWith("/cancelar"))!;
    expect(cancelar.metodo).toBe("POST");
    expect(cancelar.cabecalhos["X-CSRF-Token"]).toBeDefined();
  });
});

describe("Chatbot em streaming", () => {
  it("mostra a pergunta recebida na hora, a posição na fila, os documentos e as frases uma a uma (CA007-07)", async () => {
    const { enviar, fluxos } = instalarFluxo();
    const { container } = renderApp("/chat");
    await perguntar();
    await waitFor(() => expect(fluxos).toHaveLength(1));
    expect(within(cartao()).getByText("Enviando a pergunta…")).toBeTruthy();
    expect(cartao().getAttribute("aria-busy")).toBe("true");

    await enviar("recebida", RECEBIDA);
    expect(within(cartao()).getByText(/Pergunta recebida/)).toBeTruthy();
    expect((screen.getByLabelText("Sua pergunta") as HTMLTextAreaElement).value).toBe("");
    expect(screen.getByRole("button", { name: "Aguardando a resposta…" })).toHaveProperty("disabled", true);

    await enviar("fila", { posicao: 2 });
    expect(within(cartao()).getByText("Pergunta recebida. Você é a 2ª da fila.")).toBeTruthy();
    await enviar("fila", { posicao: 1 });
    expect(within(cartao()).getByText(/Você é a 1ª da fila/)).toBeTruthy();
    await semViolacoes(container);

    await enviar("fila", { posicao: 0 });
    expect(within(cartao()).getByText("Buscando documentos…")).toBeTruthy();
    const r = fixture<ResultadoPergunta>("chat_resposta");
    await enviar("documentos", { citacoes: r.resposta.citacoes });
    expect(within(cartao()).getByText(`Documentos encontrados (${r.resposta.citacoes.length})`)).toBeTruthy();
    await enviar("gerando", {});
    expect(within(cartao()).getByText("Gerando a resposta…")).toBeTruthy();
    await enviar("frase", { i: 0, texto: "Primeira frase.", citacoes: [1] });
    expect(within(cartao()).getByText("Primeira frase.")).toBeTruthy();
    expect(within(cartao()).queryByText("Segunda frase.")).toBeNull();
    await enviar("frase", { i: 1, texto: "Segunda frase.", citacoes: [2] });
    expect(within(cartao()).getByText("Segunda frase.")).toBeTruthy();
    expect(within(cartao()).getByRole("link", { name: "Fonte 2" })).toBeTruthy();

    // anúncio por frase (nunca por token), em região polite
    const log = screen.getByRole("log");
    expect(log.getAttribute("aria-live")).toBe("polite");
    expect(within(log).getByText("Primeira frase.")).toBeTruthy();
    expect(within(log).getByText("Você é a 2ª da fila.")).toBeTruthy();
    await semViolacoes(container);

    await enviar("fim", { resultado: "respondida", resposta: r.resposta, pergunta_id: ID });
    const respostas = await screen.findByRole("region", { name: "Respostas" });
    expect(within(respostas).getByText(/Resposta gerada pela IA/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: /Pergunta em andamento/ })).toBeNull();
    expect(within(log).getByText("Resposta recebida: Respondida.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Perguntar" })).toHaveProperty("disabled", false);
    await waitFor(() => expect(document.activeElement?.id).toBe("resposta-1"));
  });

  it("substituir apaga as frases e mostra a mensagem fixa (CA007-03)", async () => {
    const { enviar } = instalarFluxo();
    renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await enviar("fila", { posicao: 0 });
    await enviar("gerando", {});
    await enviar("frase", { i: 0, texto: "Frase que será retirada.", citacoes: [1] });
    expect(within(cartao()).getByText("Frase que será retirada.")).toBeTruthy();
    await enviar("substituir", {
      resultado: "substituida_citacao",
      mensagens_fixas: ["Não foi possível conferir as citações da resposta. Consulte as fontes encontradas."],
    });
    expect(within(cartao()).queryByText("Frase que será retirada.")).toBeNull();
    expect(within(cartao()).getByText(/Não foi possível conferir as citações/)).toBeTruthy();
    expect(within(cartao()).getByText("Substituída: citação não conferida")).toBeTruthy();
  });

  it("cancelar na fila: confirmação leve, POST cancelar com CSRF, fetch abortado e estado final (CA007-13)", async () => {
    const { enviar, fluxos, chamadas } = instalarFluxo();
    const { container } = renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await enviar("fila", { posicao: 2 });
    await userEvent.click(within(cartao()).getByRole("button", { name: "Cancelar pergunta" }));
    // confirmação na própria linha; Esc desiste e devolve o foco ao botão
    const confirmar = within(cartao()).getByRole("group", { name: /Cancelar a pergunta\?/ });
    expect(document.activeElement).toBe(within(confirmar).getByRole("button", { name: "Sim, cancelar" }));
    await semViolacoes(container);
    await userEvent.keyboard("{Escape}");
    expect(document.activeElement).toBe(within(cartao()).getByRole("button", { name: "Cancelar pergunta" }));
    expect(chamadas.some((c) => c.url.endsWith("/cancelar"))).toBe(false);

    await userEvent.keyboard("{Enter}");
    await userEvent.click(within(cartao()).getByRole("button", { name: "Sim, cancelar" }));
    await screen.findByRole("heading", { name: "Pergunta cancelada" });
    const post = chamadas.find((c) => c.url === `/api/chat/perguntas/${ID}/cancelar`)!;
    expect(post.metodo).toBe("POST");
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(fluxos[0]!.abortado).toBe(true);
    expect(within(cartao()).getByText(/saiu da fila e ficou registrada no histórico como cancelada/)).toBeTruthy();
    expect(cartao().getAttribute("aria-busy")).toBe("false");
    expect(within(cartao()).queryByRole("button", { name: "Cancelar pergunta" })).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Pergunta cancelada" })));
    expect(screen.getByRole("button", { name: "Perguntar" })).toHaveProperty("disabled", false);
    await semViolacoes(container);
  });

  it("cancelar em geração: interrompe depois da 1ª frase, com POST cancelar e fetch abortado (CA007-09)", async () => {
    const { enviar, fluxos, chamadas } = instalarFluxo();
    renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await enviar("fila", { posicao: 0 });
    await enviar("gerando", {});
    await enviar("frase", { i: 0, texto: "Primeira frase.", citacoes: [] });
    await userEvent.click(within(cartao()).getByRole("button", { name: "Cancelar pergunta" }));
    await userEvent.click(within(cartao()).getByRole("button", { name: "Sim, cancelar" }));
    await screen.findByRole("heading", { name: "Pergunta cancelada" });
    expect(chamadas.filter((c) => c.url.endsWith("/cancelar"))).toHaveLength(1);
    expect(fluxos[0]!.abortado).toBe(true);
    expect(within(cartao()).getByText(/A geração foi interrompida/)).toBeTruthy();
  });

  it("cancelar quando a resposta já estava pronta (409): continua e mostra o fim", async () => {
    const { enviar } = instalarFluxo({
      [`POST /api/chat/perguntas/${ID}/cancelar`]: { status: 409, corpo: fixture("erro_chat_ja_terminou") },
    });
    renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await enviar("fila", { posicao: 0 });
    await userEvent.click(within(cartao()).getByRole("button", { name: "Cancelar pergunta" }));
    await userEvent.click(within(cartao()).getByRole("button", { name: "Sim, cancelar" }));
    expect(await screen.findByText("A resposta já estava pronta; nada foi cancelado.")).toBeTruthy();
    const r = fixture<ResultadoPergunta>("chat_resposta");
    await enviar("fim", { resultado: "respondida", resposta: r.resposta, pergunta_id: ID });
    expect(await screen.findByRole("region", { name: "Respostas" })).toBeTruthy();
  });

  it("evento `cancelada` do servidor (encerramento) encerra a pergunta", async () => {
    const { enviar } = instalarFluxo();
    renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await enviar("cancelada", { por: "encerramento", fase: "fila" });
    expect(await screen.findByRole("heading", { name: "Pergunta cancelada" })).toBeTruthy();
    expect(within(cartao()).getByText(/O serviço de perguntas foi reiniciado/)).toBeTruthy();
  });

  it("429 fila_cheia: mensagem amigável, a pergunta fica no campo e dá para tentar de novo (CA007-11)", async () => {
    const { chamadas } = instalarApi({ "POST /api/chat/perguntas/fluxo": { status: 429, corpo: fixture("erro_chat_fila_cheia") } });
    const { container } = renderApp("/chat");
    await perguntar();
    const alerta = await screen.findByRole("alert");
    expect(within(alerta).getByText("Fila cheia")).toBeTruthy();
    expect(within(alerta).getByText(/Tente novamente em alguns minutos/)).toBeTruthy();
    expect((screen.getByLabelText("Sua pergunta") as HTMLTextAreaElement).value).toBe("O split payment do IBS começa quando?");
    expect(screen.queryByRole("region", { name: /Pergunta em andamento/ })).toBeNull();
    expect(within(alerta).getByRole("button", { name: "Tentar de novo" })).toBeTruthy();
    expect(chamadas.filter((c) => c.metodo === "POST")).toHaveLength(1);
    await semViolacoes(container);
  });

  it("429 pergunta_em_andamento: oferece acompanhar e cancelar a pergunta anterior (CA007-12)", async () => {
    const { chamadas } = instalarApi({
      "POST /api/chat/perguntas/fluxo": { status: 429, corpo: fixture("erro_chat_em_andamento") },
      "GET /api/chat/estado": { corpo: fixture("chat_estado") },
      [`POST /api/chat/perguntas/${ID}/cancelar`]: { corpo: fixture("chat_cancelada") },
    });
    const { container } = renderApp("/chat");
    // ao abrir, /estado já traz a pergunta em andamento (de outra aba)
    const painel = await screen.findByRole("region", { name: "Você já tem uma pergunta em andamento" });
    expect(await within(painel).findByText("A pergunta anterior é a 2ª da fila.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Perguntar" })).toHaveProperty("disabled", true);
    await semViolacoes(container);

    await userEvent.click(within(painel).getByRole("button", { name: "Cancelar a pergunta em andamento" }));
    await userEvent.click(within(painel).getByRole("button", { name: "Sim, cancelar" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Você já tem uma pergunta em andamento" })).toBeNull());
    expect(chamadas.some((c) => c.metodo === "POST" && c.url === `/api/chat/perguntas/${ID}/cancelar`)).toBe(true);
    expect(screen.getByRole("button", { name: "Perguntar" })).toHaveProperty("disabled", false);
  });

  it("429 pergunta_em_andamento ao enviar: acompanhar consulta /estado até a anterior terminar", async () => {
    let consultas = 0;
    instalarApi({
      "POST /api/chat/perguntas/fluxo": { status: 429, corpo: fixture("erro_chat_em_andamento") },
      "GET /api/chat/estado": () => {
        consultas++;
        const e = fixture<Record<string, unknown>>("chat_estado");
        // 1ª: abertura da tela (sem pergunta); 2ª: posição 2; depois: terminou
        return { corpo: consultas === 2 ? e : { ...e, minha: null } };
      },
    });
    renderApp("/chat");
    await perguntar();
    const painel = await screen.findByRole("region", { name: "Você já tem uma pergunta em andamento" });
    expect(within(painel).getByText(/Aguarde a resposta ou cancele-a/)).toBeTruthy();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fireEvent.click(within(painel).getByRole("button", { name: "Acompanhar a pergunta em andamento" }));
    expect(await within(painel).findByText("A pergunta anterior é a 2ª da fila.")).toBeTruthy();
    await act(async () => {
      vi.advanceTimersByTime(3000);
    });
    expect(await within(painel).findByText(/A pergunta anterior terminou/)).toBeTruthy();
    expect(within(painel).getByRole("link", { name: "Ver a resposta da pergunta anterior" }).getAttribute("href")).toBe(`/app/chat?pergunta=${ID}`);
    expect(screen.getByRole("button", { name: "Perguntar" })).toHaveProperty("disabled", false);
  });

  it("erro ia_indisponivel: mensagem clara, selo e botão de tentar de novo", async () => {
    let consultas = 0;
    const { enviar, fluxos } = instalarFluxo({
      // o servidor marca a IA como indisponível depois da falha
      "GET /api/chat/estado": () => ({
        corpo: { ...fixture<Record<string, unknown>>("chat_estado"), minha: null, ia: ++consultas === 1 ? "ok" : "indisponivel" },
      }),
    });
    const { container } = renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await enviar("fila", { posicao: 0 });
    await enviar("erro", { codigo: "ia_indisponivel", mensagem: "O servidor de IA não respondeu. Tente novamente em alguns minutos." });
    const alerta = await within(cartao()).findByRole("alert");
    expect(within(alerta).getByText("A IA está indisponível")).toBeTruthy();
    expect(within(alerta).getByText(/O servidor de IA não respondeu/)).toBeTruthy();
    expect(await screen.findByText("IA indisponível")).toBeTruthy();
    await semViolacoes(container);
    await userEvent.click(within(alerta).getByRole("button", { name: "Tentar de novo" }));
    await waitFor(() => expect(fluxos).toHaveLength(2));
    expect(within(cartao()).getByText("Enviando a pergunta…")).toBeTruthy();
  });

  it("queda da conexão no meio vira erro com tentar de novo", async () => {
    const { enviar, fluxos } = instalarFluxo();
    renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await act(async () => {
      fluxos[0]!.fechar();
      await new Promise((r) => setTimeout(r, 0));
    });
    const alerta = await within(cartao()).findByRole("alert");
    expect(within(alerta).getByText("A conexão caiu")).toBeTruthy();
  });

  it("aviso de demora depois de aviso_apos_s (timers falsos)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { enviar } = instalarFluxo();
    renderApp("/chat");
    await perguntar();
    await enviar("recebida", { ...RECEBIDA, aviso_apos_s: 60 });
    await enviar("fila", { posicao: 1 });
    await act(async () => {
      vi.advanceTimersByTime(59_000);
    });
    expect(screen.queryByText(/demorando mais que o normal/)).toBeNull();
    await act(async () => {
      vi.advanceTimersByTime(1_500);
    });
    expect(within(cartao()).getByText(/A resposta está demorando mais que o normal/)).toBeTruthy();
    expect(within(cartao()).getByRole("button", { name: "Cancelar pergunta" })).toBeTruthy();
  });

  it("sair da tela aborta o streaming (o servidor cancela por desconexão)", async () => {
    const { enviar, fluxos } = instalarFluxo();
    const { unmount } = renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await enviar("fila", { posicao: 3 });
    expect(fluxos[0]!.abortado).toBe(false);
    unmount();
    expect(fluxos[0]!.abortado).toBe(true);
  });

  it("selo do estado da IA: modo demonstração e IA indisponível", async () => {
    instalarApi({ "GET /api/chat/estado": { corpo: { ...fixture<Record<string, unknown>>("chat_estado"), ia: "demo", minha: null } } });
    const { container } = renderApp("/chat");
    expect(await screen.findByText("Modo demonstração")).toBeTruthy();
    await semViolacoes(container);
  });

  it("selo IA indisponível a partir de /estado", async () => {
    instalarApi({ "GET /api/chat/estado": { corpo: { ...fixture<Record<string, unknown>>("chat_estado"), ia: "indisponivel", minha: null } } });
    renderApp("/chat");
    expect(await screen.findByText("IA indisponível")).toBeTruthy();
  });

  it("histórico mostra rótulos dos resultados novos", async () => {
    const h = fixture<{ linhas: Record<string, unknown>[] }>("chat_historico");
    h.linhas[0] = { ...h.linhas[0], resultado: "cancelada" };
    h.linhas[1] = { ...h.linhas[1], resultado: "recusada_fila_cheia" };
    h.linhas[2] = { ...h.linhas[2], resultado: "recusada_em_andamento" };
    instalarApi({ "GET /api/chat/historico": { corpo: h } });
    renderApp("/chat");
    expect(await screen.findByText(/· Cancelada ·/)).toBeTruthy();
    expect(screen.getByText(/· Recusada: fila cheia ·/)).toBeTruthy();
    expect(screen.getByText(/· Recusada: já havia pergunta em andamento ·/)).toBeTruthy();
  });
});

describe("Chatbot: parâmetros da URL (Jinja aposentado: /chat → /app/chat)", () => {
  const GRAVADA = "6a1f3c2e-8d4b-4f7a-9c1e-2b5d7e9f0a13";

  it("?pergunta=<id> mostra a pergunta gravada com o mesmo componente de resposta", async () => {
    const { chamadas } = instalarApi({ [`GET /api/chat/perguntas/${GRAVADA}`]: { corpo: fixture("chat_pergunta_gravada") } });
    const { container } = renderApp(`/chat?pergunta=${GRAVADA}`);
    const secao = await screen.findByRole("region", { name: "Pergunta gravada" });
    const artigo = await within(secao).findByRole("article");
    expect(within(artigo).getByText("O split payment do IBS começa quando?")).toBeTruthy();
    expect(within(artigo).getByText(/^Resposta da IA/)).toBeTruthy();
    expect(within(artigo).getAllByRole("link", { name: /^Fonte \d/ }).length).toBeGreaterThan(0);
    expect(artigo.id).toBe("resposta-gravada");
    expect(chamadas.some((c) => c.url === `/api/chat/perguntas/${GRAVADA}`)).toBe(true);
    await semViolacoes(container);
  });

  it("?pergunta=<id> de outra pessoa ou inexistente (404) avisa sem quebrar a tela", async () => {
    instalarApi({ [`GET /api/chat/perguntas/${GRAVADA}`]: { status: 404, corpo: { erro: "nao_encontrado", mensagem: "Não encontrado." } } });
    const { container } = renderApp(`/chat?pergunta=${GRAVADA}`);
    expect(await screen.findByText("Pergunta não encontrada ou de outra pessoa.")).toBeTruthy();
    expect(screen.getByLabelText("Sua pergunta")).toBeTruthy();
    await semViolacoes(container);
  });

  it("?historico=1 leva o foco ao histórico", async () => {
    instalarApi();
    renderApp("/chat?historico=1");
    const titulo = await screen.findByRole("heading", { name: "Histórico de perguntas" });
    await waitFor(() => expect(document.activeElement).toBe(titulo));
  });

  it("?historico=1&escopo=global&pagina=2 repassa escopo e página ao histórico", async () => {
    const { chamadas } = instalarApi();
    renderApp("/chat?historico=1&escopo=global&pagina=2");
    const secao = await screen.findByRole("region", { name: "Histórico de perguntas" });
    await waitFor(() => expect(chamadas.some((c) => c.url === "/api/chat/historico?pagina=2&escopo=global")).toBe(true));
    expect(within(secao).getByRole("button", { name: "Histórico global" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("escopo=global sem perfil de auditoria cai no histórico próprio", async () => {
    const { chamadas } = instalarApi({ "GET /api/sessao": { corpo: sessaoSem("ver_auditoria") } });
    renderApp("/chat?historico=1&escopo=global");
    await screen.findByRole("region", { name: "Histórico de perguntas" });
    await waitFor(() => expect(chamadas.some((c) => c.url.startsWith("/api/chat/historico"))).toBe(true));
    expect(chamadas.some((c) => c.url.includes("escopo=global"))).toBe(false);
  });

  it("link de pergunta anterior terminada aponta para a rota do React", async () => {
    // /estado sem pergunta em andamento: ao acompanhar, a anterior já terminou
    instalarApi({ "POST /api/chat/perguntas/fluxo": { status: 429, corpo: fixture("erro_chat_em_andamento") } });
    renderApp("/chat");
    await perguntar();
    const painel = await screen.findByRole("region", { name: "Você já tem uma pergunta em andamento" });
    fireEvent.click(within(painel).getByRole("button", { name: "Acompanhar a pergunta em andamento" }));
    const link = await within(painel).findByRole("link", { name: "Ver a resposta da pergunta anterior" });
    expect(link.getAttribute("href")).toBe(`/app/chat?pergunta=${ID}`);
  });
});

describe("Chatbot: revisão (parciais e IA ocupada)", () => {
  it("erro no meio da geração apaga as frases parciais e mostra só o erro", async () => {
    const { enviar } = instalarFluxo();
    renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await enviar("fila", { posicao: 0 });
    await enviar("documentos", { citacoes: fixture<ResultadoPergunta>("chat_resposta").resposta.citacoes });
    await enviar("gerando", {});
    await enviar("frase", { i: 0, texto: "Frase parcial não validada.", citacoes: [1] });
    expect(within(cartao()).getByText("Frase parcial não validada.")).toBeTruthy();
    await enviar("erro", { codigo: "ia_timeout", mensagem: "A IA não terminou a resposta a tempo." });
    const c = cartao();
    expect(within(c).getByRole("alert")).toBeTruthy();
    expect(within(c).getByText("A IA não terminou a resposta a tempo.")).toBeTruthy();
    expect(within(c).queryByText("Frase parcial não validada.")).toBeNull();
    expect(within(c).queryByText(/Resposta da IA/)).toBeNull();
    expect(within(c).queryByText(/Documentos encontrados/)).toBeNull();
  });

  it("`cancelada` do servidor no meio da geração apaga as frases parciais", async () => {
    const { enviar } = instalarFluxo();
    renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await enviar("fila", { posicao: 0 });
    await enviar("gerando", {});
    await enviar("frase", { i: 0, texto: "Frase parcial não validada.", citacoes: [] });
    await enviar("cancelada", { por: "desconexao", fase: "geracao" });
    await screen.findByRole("heading", { name: "Pergunta cancelada" });
    expect(within(cartao()).queryByText("Frase parcial não validada.")).toBeNull();
    expect(within(cartao()).getByText(/A conexão caiu e a pergunta foi cancelada/)).toBeTruthy();
  });

  it("cancelar pela tela no meio da geração também apaga as frases parciais", async () => {
    const { enviar } = instalarFluxo();
    renderApp("/chat");
    await perguntar();
    await enviar("recebida", RECEBIDA);
    await enviar("fila", { posicao: 0 });
    await enviar("gerando", {});
    await enviar("frase", { i: 0, texto: "Frase parcial não validada.", citacoes: [] });
    await userEvent.click(within(cartao()).getByRole("button", { name: "Cancelar pergunta" }));
    await userEvent.click(within(cartao()).getByRole("button", { name: "Sim, cancelar" }));
    await screen.findByRole("heading", { name: "Pergunta cancelada" });
    expect(within(cartao()).queryByText("Frase parcial não validada.")).toBeNull();
  });

  it("ia: \"ocupada\" mostra o selo \"IA ocupada, aguarde\" sem bloquear o envio", async () => {
    const { fluxos } = instalarFluxo({
      "GET /api/chat/estado": { corpo: { ...fixture<Record<string, unknown>>("chat_estado"), ia: "ocupada", minha: null } },
    });
    const { container } = renderApp("/chat");
    expect(await screen.findByText("IA ocupada, aguarde")).toBeTruthy();
    expect(screen.queryByText("IA indisponível")).toBeNull();
    expect(screen.getByRole("button", { name: "Perguntar" })).toHaveProperty("disabled", false);
    await semViolacoes(container);
    await perguntar();
    await waitFor(() => expect(fluxos).toHaveLength(1));
  });

  it("valor desconhecido de `ia` não quebra a tela nem mostra selo", async () => {
    instalarApi({ "GET /api/chat/estado": { corpo: { ...fixture<Record<string, unknown>>("chat_estado"), ia: "futuro", minha: null } } });
    renderApp("/chat");
    expect(await screen.findByLabelText("Sua pergunta")).toBeTruthy();
    await waitFor(() => expect(screen.queryByText(/IA (ocupada|indisponível)|Modo demonstração/)).toBeNull());
  });
});
