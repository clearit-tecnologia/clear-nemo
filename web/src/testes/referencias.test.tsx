import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { instalarApi, renderApp, semViolacoes } from "./apoio";
import { detalheCarga, painelReferencias, registros, rotas003, sessaoLeitura } from "./fixtures003";

async function carregado(container: HTMLElement) {
  await screen.findAllByRole("heading", { level: 1 });
  await waitFor(() => expect(container.querySelector(".estado--carregando")).toBeNull());
}

function csv(nome = "fornecedores.csv", bytes = 40) {
  return new File(["x".repeat(bytes)], nome, { type: "text/csv" });
}

describe("Referências", () => {
  it("mostra situação, o texto que a IA recebe, o histórico de cargas e as ações da administradora (axe)", async () => {
    instalarApi(rotas003());
    const { container } = renderApp("/referencias");
    expect(await screen.findByRole("heading", { level: 1, name: "Tabelas de referência" })).toBeTruthy();
    await carregado(container);
    expect(screen.getByText("Sem carga aprovada")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ver registros de fornecedores" }).getAttribute("href")).toBe("/app/referencias/tabelas/fornecedores");
    expect(screen.getByRole("region", { name: "Resumo agregado enviado à IA" }).textContent).toContain("menos de 3");
    expect(container.querySelector('[data-presumido="003-d009-ufs"]')).toBeTruthy();
    const cargas = screen.getByRole("region", { name: "Tabela do histórico de cargas" });
    expect(within(cargas).getByRole("link", { name: "nº 4 de fornecedores" }).getAttribute("href")).toBe("/app/referencias/cargas/12");
    expect(within(cargas).getByText("Aguardando aprovação")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Enviar carga (CSV)" }).getAttribute("href")).toBe("/app/referencias/enviar");
    expect(screen.getByRole("link", { name: "Pendências" }).getAttribute("href")).toBe("/app/referencias/pendencias");
    await semViolacoes(container);
  });

  it("perfil leitura vê só agregados: sem envio, sem pendências e sem registros individuais", async () => {
    const r = painelReferencias({ pode_upload: false, pode_individual: false });
    r.situacao = r.situacao.map((s) => ({ ...s, href: null }));
    instalarApi({ ...rotas003(), "GET /api/sessao": { corpo: sessaoLeitura() }, "GET /api/referencias": { corpo: r } });
    const { container } = renderApp("/referencias");
    await carregado(container);
    expect(screen.queryByRole("link", { name: "Enviar carga (CSV)" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Pendências" })).toBeNull();
    expect(screen.queryByRole("link", { name: /Ver registros/ })).toBeNull();
  });

  it("fonte indisponível: avisa em vez do resumo", async () => {
    instalarApi({ ...rotas003(), "GET /api/referencias": { corpo: painelReferencias({ fonte_indisponivel: true, resumo_texto: null }) } });
    const { container } = renderApp("/referencias");
    await carregado(container);
    expect(screen.getByText(/não foi possível montar o resumo agora/)).toBeTruthy();
  });
});

describe("Enviar carga", () => {
  it("envia o CSV em multipart com CSRF no cabeçalho e abre a carga com a mensagem (axe)", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      "POST /api/referencias/cargas": {
        status: 201,
        corpo: { mensagem: "Carga recebida como proposta; ela só passa a valer depois de aprovada.", carga: detalheCarga() },
      },
    });
    const { container } = renderApp("/referencias/enviar");
    expect(await screen.findByRole("heading", { level: 1, name: "Enviar carga de tabela de referência" })).toBeTruthy();
    await carregado(container);
    expect(screen.getByText("cnpj,razao_social,regime,percentual_compras")).toBeTruthy();
    await semViolacoes(container);
    await userEvent.selectOptions(screen.getByLabelText("Tabela"), "fornecedores");
    await userEvent.upload(screen.getByLabelText("Arquivo CSV"), csv());
    await userEvent.type(screen.getByLabelText("Observação (opcional)"), "Carga de dezembro.");
    await userEvent.click(screen.getByRole("button", { name: "Enviar para validação" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Carga nº 4 · Fornecedores" })).toBeTruthy();
    expect(screen.getByText("Carga recebida como proposta; ela só passa a valer depois de aprovada.")).toBeTruthy();
    const post = chamadas.find((c) => c.metodo === "POST")!;
    expect(post.url).toBe("/api/referencias/cargas");
    expect(post.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(post.cabecalhos["Content-Type"]).toBeUndefined();
    const corpo = post.corpo as Record<string, unknown>;
    expect(corpo.tabela).toBe("fornecedores");
    expect(corpo.justificativa).toBe("Carga de dezembro.");
    expect((corpo.arquivo as File).name).toBe("fornecedores.csv");
    expect(corpo.csrf_token).toBeUndefined();
  });

  it("validação local: tabela, arquivo obrigatório e limite de 5 MB (sem enviar)", async () => {
    const { chamadas } = instalarApi(rotas003());
    const { container } = renderApp("/referencias/enviar");
    await carregado(container);
    await userEvent.click(screen.getByRole("button", { name: "Enviar para validação" }));
    expect(await screen.findByText("Escolha a tabela da carga.")).toBeTruthy();
    expect(screen.getByText("Escolha o arquivo CSV.")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByLabelText("Tabela"));
    await userEvent.selectOptions(screen.getByLabelText("Tabela"), "clientes_publicos");
    await userEvent.upload(screen.getByLabelText("Arquivo CSV"), csv("grande.csv", 5 * 1024 * 1024 + 1));
    await userEvent.click(screen.getByRole("button", { name: "Enviar para validação" }));
    expect(await screen.findByText(/passa do limite de 5 MB/)).toBeTruthy();
    expect(screen.getByLabelText("Arquivo CSV").getAttribute("aria-invalid")).toBe("true");
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("observação é opcional, mas se preenchida exige 10 caracteres (sem enviar)", async () => {
    const { chamadas } = instalarApi(rotas003());
    const { container } = renderApp("/referencias/enviar");
    await carregado(container);
    await userEvent.selectOptions(screen.getByLabelText("Tabela"), "fornecedores");
    await userEvent.upload(screen.getByLabelText("Arquivo CSV"), csv());
    const obs = screen.getByLabelText("Observação (opcional)");
    expect(obs.getAttribute("aria-describedby")).toContain("-dica");
    await userEvent.type(obs, "Dezembro");
    await userEvent.click(screen.getByRole("button", { name: "Enviar para validação" }));
    expect(await screen.findByText("A observação precisa de pelo menos 10 caracteres, ou deixe em branco.")).toBeTruthy();
    expect(obs.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(obs);
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
    await semViolacoes(container);
  });

  it("422 por campo e 413 do servidor vão ao campo do arquivo", async () => {
    let status = 422;
    instalarApi({
      ...rotas003(),
      "POST /api/referencias/cargas": () =>
        status === 422
          ? { status, corpo: { erro: "validacao", mensagem: "Há campos inválidos.", campos: { arquivo: "O arquivo está vazio." } } }
          : { status, corpo: { erro: "grande", mensagem: "Arquivo grande demais." } },
    });
    const { container } = renderApp("/referencias/enviar");
    await carregado(container);
    await userEvent.selectOptions(screen.getByLabelText("Tabela"), "fornecedores");
    await userEvent.upload(screen.getByLabelText("Arquivo CSV"), csv());
    await userEvent.click(screen.getByRole("button", { name: "Enviar para validação" }));
    expect(await screen.findByText("O arquivo está vazio.")).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Arquivo CSV")));
    status = 413;
    await userEvent.click(screen.getByRole("button", { name: "Enviar para validação" }));
    expect(await screen.findByText(/passa do limite de 5 MB/)).toBeTruthy();
  });

  it("perfil sem upload_referencia não vê o formulário", async () => {
    instalarApi({
      ...rotas003(),
      "GET /api/sessao": { corpo: sessaoLeitura() },
      "GET /api/referencias": { corpo: painelReferencias({ pode_upload: false, pode_individual: false }) },
    });
    const { container } = renderApp("/referencias/enviar");
    await carregado(container);
    expect(screen.getByText("Sem permissão")).toBeTruthy();
    expect(screen.queryByLabelText("Arquivo CSV")).toBeNull();
  });
});

describe("Carga de referência", () => {
  it("mostra comparação, queda acima do limite e erros por linha (axe)", async () => {
    instalarApi(rotas003());
    const { container } = renderApp("/referencias/cargas/12");
    expect(await screen.findByRole("heading", { level: 1, name: "Carga nº 4 · Fornecedores" })).toBeTruthy();
    await carregado(container);
    expect(screen.getByText("ausentes do arquivo", { exact: false })).toBeTruthy();
    expect(container.querySelector(".numeros__alerta")?.textContent).toContain("42,5%");
    expect(screen.getByText(/Queda acima do limite:/).parentElement?.textContent).toContain("42,5%");
    const erros = screen.getByRole("region", { name: "Tabela de erros por linha" });
    expect(within(erros).getByText("CNPJ com dígito verificador inválido.")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: "Decidir sobre a proposta" })).toBeTruthy();
    await semViolacoes(container);
  });

  it("aprovar removendo ausentes exige confirmação; o 422 de confirmar_queda vai à caixa; a decisão atualiza a tela", async () => {
    let resposta: "422" | "ok" = "422";
    const { chamadas } = instalarApi({
      ...rotas003(),
      "POST /api/referencias/cargas/12/decisao": () =>
        resposta === "422"
          ? {
              status: 422,
              corpo: { erro: "validacao", mensagem: "Há campos inválidos.", campos: { confirmar_queda: "A proposta tem 40% menos registros. Confirme a queda." } },
            }
          : {
              corpo: {
                mensagem: "Carga aprovada; a tabela vigente foi atualizada.",
                carga: detalheCarga({
                  carga: { ...detalheCarga().carga, decisao: "aprovada", decisao_selo: { rotulo: "Aprovada", tom: "ok" } },
                }),
              },
            },
    });
    const { container } = renderApp("/referencias/cargas/12");
    await carregado(container);
    await userEvent.click(screen.getByRole("checkbox", { name: "Remover os ausentes" }));
    await userEvent.type(screen.getByLabelText("Justificativa"), "Base nova do ERP.");
    await userEvent.click(screen.getByRole("button", { name: "Aprovar carga" }));
    const confirmar = screen.getByRole("checkbox", { name: /Confirmo a remoção/ });
    await waitFor(() => expect(confirmar.getAttribute("aria-invalid")).toBe("true"));
    expect(document.activeElement).toBe(confirmar);
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);

    // Sem remover: o servidor confere a queda e devolve 422 em confirmar_queda.
    await userEvent.click(screen.getByRole("checkbox", { name: "Remover os ausentes" }));
    await userEvent.click(screen.getByRole("button", { name: "Aprovar carga" }));
    expect(await screen.findByText("A proposta tem 40% menos registros. Confirme a queda.")).toBeTruthy();

    resposta = "ok";
    await userEvent.click(confirmar);
    await userEvent.click(screen.getByRole("button", { name: "Aprovar carga" }));
    expect(await screen.findByText("Carga aprovada; a tabela vigente foi atualizada.")).toBeTruthy();
    expect(screen.getByText(/Decisão registrada:/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Aprovar carga" })).toBeNull();
    const posts = chamadas.filter((c) => c.metodo === "POST");
    expect(posts.at(-1)!.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(posts.at(-1)!.corpo).toEqual({ decisao: "aprovada", justificativa: "Base nova do ERP.", remover_ausentes: false, confirmar_queda: true });
  });

  it("decisão: justificativa com menos de 10 caracteres não envia", async () => {
    const { chamadas } = instalarApi(rotas003());
    const { container } = renderApp("/referencias/cargas/12");
    await carregado(container);
    const campo = screen.getByLabelText("Justificativa");
    await userEvent.type(campo, "Errado.");
    await userEvent.click(screen.getByRole("button", { name: "Recusar carga" }));
    await waitFor(() => expect(campo.getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByText("A justificativa precisa de pelo menos 10 caracteres.")).toBeTruthy();
    expect(document.activeElement).toBe(campo);
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
  });

  it("recusar envia a decisão; 409 pede para recarregar", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      "POST /api/referencias/cargas/12/decisao": { status: 409, corpo: { erro: "conflito", mensagem: "A carga já foi decidida." } },
    });
    const { container } = renderApp("/referencias/cargas/12");
    await carregado(container);
    await userEvent.type(screen.getByLabelText("Justificativa"), "Arquivo errado.");
    await userEvent.click(screen.getByRole("button", { name: "Recusar carga" }));
    expect(await screen.findByText(/A carga já foi decidida\. Recarregue antes de decidir\./)).toBeTruthy();
    expect(chamadas.find((c) => c.metodo === "POST")!.corpo).toMatchObject({ decisao: "recusada" });
    await userEvent.click(screen.getByRole("button", { name: "Recarregar a carga" }));
    await waitFor(() => expect(chamadas.filter((c) => c.url === "/api/referencias/cargas/12").length).toBe(2));
  });

  it("sem permissão individual: erros por linha restritos e sem formulário de decisão", async () => {
    instalarApi({
      ...rotas003(),
      "GET /api/sessao": { corpo: sessaoLeitura() },
      "GET /api/referencias/cargas/12": { corpo: detalheCarga({ erros_linha: null, pode_decidir: false }) },
    });
    const { container } = renderApp("/referencias/cargas/12");
    await carregado(container);
    expect(screen.getByText(/restritos às administradoras/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Tabela de erros por linha" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Aprovar carga" })).toBeNull();
  });
});

describe("Pendências e registros (dado individualizado)", () => {
  it("pendências: contagem por tipo (axe); sem a permissão nem consulta a API", async () => {
    instalarApi(rotas003());
    const { container, unmount } = renderApp("/referencias/pendencias");
    await carregado(container);
    expect(screen.getByText("Fornecedor sem regime ou com regime DESCONHECIDO")).toBeTruthy();
    await semViolacoes(container);
    unmount();

    const { chamadas } = instalarApi({ ...rotas003(), "GET /api/sessao": { corpo: sessaoLeitura() } });
    const r = renderApp("/referencias/pendencias");
    await carregado(r.container);
    expect(screen.getByText("Sem permissão")).toBeTruthy();
    expect(chamadas.some((c) => c.url.startsWith("/api/referencias/pendencias"))).toBe(false);
  });

  it("registros: CNPJ, razão social, selo de pendência e filtro só pendentes (axe)", async () => {
    const { chamadas } = instalarApi({
      ...rotas003(),
      "GET /api/referencias/tabelas/fornecedores": (c) => ({
        corpo: c.url.includes("so_pendentes=1") ? registros({ so_pendentes: true, linhas: [registros().linhas[1]!] }) : registros(),
      }),
    });
    const { container } = renderApp("/referencias/tabelas/fornecedores");
    expect(await screen.findByRole("heading", { level: 1, name: "Fornecedores" })).toBeTruthy();
    await carregado(container);
    expect(screen.getByText("00.000.000/0001-91")).toBeTruthy();
    expect(screen.getByText("Pendente: regime ausente")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Todos" }).getAttribute("aria-current")).toBe("page");
    await semViolacoes(container);
    await userEvent.click(screen.getByRole("link", { name: "Só pendentes" }));
    expect(await screen.findByText("Registros pendentes (1)")).toBeTruthy();
    expect(screen.queryByText("00.000.000/0001-91")).toBeNull();
    expect(chamadas.some((c) => c.url === "/api/referencias/tabelas/fornecedores?so_pendentes=1")).toBe(true);
  });

  it("registros: 503 avisa que a fonte está indisponível e tenta de novo", async () => {
    let falhar = true;
    instalarApi({
      ...rotas003(),
      "GET /api/referencias/tabelas/fornecedores": () =>
        falhar ? { status: 503, corpo: { erro: "indisponivel", mensagem: "Fonte das tabelas de referência indisponível." } } : { corpo: registros() },
    });
    const { container } = renderApp("/referencias/tabelas/fornecedores");
    expect(await screen.findByText("Fonte indisponível")).toBeTruthy();
    await semViolacoes(container);
    falhar = false;
    await userEvent.click(screen.getByRole("button", { name: "Tentar de novo" }));
    expect(await screen.findByText("00.000.000/0001-91")).toBeTruthy();
  });

  it("registros: sem a permissão, nenhum CNPJ e nenhuma consulta", async () => {
    const { chamadas } = instalarApi({ ...rotas003(), "GET /api/sessao": { corpo: sessaoLeitura() } });
    const { container } = renderApp("/referencias/tabelas/fornecedores");
    await carregado(container);
    expect(screen.getByText("Sem permissão")).toBeTruthy();
    expect(chamadas.some((c) => c.url.startsWith("/api/referencias/tabelas"))).toBe(false);
    expect(container.textContent).not.toMatch(/\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2}/);
  });
});

describe("Auditoria", () => {
  it("é um aviso de área em construção, acessível, sem jargão técnico (fora do menu)", async () => {
    instalarApi();
    const { container } = renderApp("/auditoria");
    expect(await screen.findByRole("heading", { level: 1, name: "Auditoria" })).toBeTruthy();
    expect(screen.getByText(/ainda não tem tela/)).toBeTruthy();
    expect(container.textContent).not.toMatch(/spec \d/);
    await semViolacoes(container);
  });
});
