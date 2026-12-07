import { describe, expect, it, vi } from "vitest";
import { api, caminhoSeguro, definirCsrf, ErroApi, navegador } from "../api/api";
import { fixture, instalarApi } from "./apoio";

describe("cliente da API", () => {
  it("envia o X-CSRF-Token e o JSON nos POST, com credenciais same-origin", async () => {
    const { fetchFalso, chamadas } = instalarApi({
      "POST /api/itens/abc/reclassificar": { corpo: { mensagem: "ok", item: null } },
    });
    definirCsrf("token-csrf-de-exemplo");
    await api.reclassificar("abc", fixture("corpo_reclassificar"));
    expect(chamadas[0]?.cabecalhos["X-CSRF-Token"]).toBe("token-csrf-de-exemplo");
    expect(chamadas[0]?.cabecalhos["Content-Type"]).toBe("application/json");
    expect(chamadas[0]?.corpo).toEqual(fixture("corpo_reclassificar"));
    expect(fetchFalso.mock.calls[0]?.[1]?.credentials).toBe("same-origin");
  });

  it("não envia CSRF em GET", async () => {
    const { chamadas } = instalarApi();
    await api.sessao();
    expect(chamadas[0]?.cabecalhos["X-CSRF-Token"]).toBeUndefined();
  });

  it("401 redireciona para o `entrar` da resposta", async () => {
    instalarApi({ "GET /api/resumo-do-dia": { status: 401, corpo: fixture("erro_sem_sessao") } });
    const ir = vi.spyOn(navegador, "ir").mockImplementation(() => undefined);
    await expect(api.resumoDoDia()).rejects.toBeInstanceOf(ErroApi);
    expect(ir).toHaveBeenCalledWith("/app/entrar?destino=/app");
  });

  it("401 com `entrar` de outro site cai na entrada local", async () => {
    instalarApi({ "GET /api/estado": { status: 401, corpo: { erro: "sem_sessao", mensagem: "x", entrar: "//mal.example/entrar" } } });
    const ir = vi.spyOn(navegador, "ir").mockImplementation(() => undefined);
    await expect(api.estado()).rejects.toBeInstanceOf(ErroApi);
    expect(ir.mock.calls[0]?.[0]).toMatch(/^\/app\/entrar\?destino=/);
  });

  it("devolve erros tipados (409, 422 com campos, 403)", async () => {
    instalarApi({
      "POST /api/itens/a/reclassificar": { status: 409, corpo: fixture("erro_conflito") },
      "POST /api/itens/b/reclassificar": { status: 422, corpo: fixture("erro_validacao") },
      "POST /api/itens/c/reclassificar": { status: 403, corpo: fixture("erro_perfil") },
    });
    const corpo = fixture<Parameters<typeof api.reclassificar>[1]>("corpo_reclassificar");
    const e409 = await api.reclassificar("a", corpo).catch((e: ErroApi) => e);
    expect(e409).toMatchObject({ status: 409, codigo: "conflito" });
    const e422 = await api.reclassificar("b", corpo).catch((e: ErroApi) => e);
    expect((e422 as ErroApi).campos.justificativa).toMatch(/10 caracteres/);
    const e403 = await api.reclassificar("c", corpo).catch((e: ErroApi) => e);
    expect((e403 as ErroApi).message).toMatch(/permissão/);
  });

  it("aceita só caminhos locais", () => {
    expect(caminhoSeguro("/entrar?destino=/app")).toBe("/entrar?destino=/app");
    expect(caminhoSeguro("//x.example")).toBeNull();
    expect(caminhoSeguro("https://x.example")).toBeNull();
    expect(caminhoSeguro("/\\x.example")).toBeNull();
  });
});
