import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { caminhoSeguro } from "../api/api";
import { LinkPainel } from "../componentes/LinkPainel";
import { destinoSeguro } from "../telas/Entrar";
import { destino, hrefSeguro } from "../util/rotas";
import { caminhoInterno, urlExterna, urlFicticia } from "../util/url";

// O navegador remove \t, \n e \r da URL ("/\t/evil.com" vira "//evil.com") e trata "\" como "/".
const MALICIOSOS = [
  "/\t/evil.com/x",
  "/\n/evil.com/x",
  "/\r/evil.com/x",
  "/\x00/evil.com/x",
  "/app/feed\x7f",
  "/\\evil.com",
  "/app\\..\\evil",
  "//evil.com",
  "https://evil.com",
  "javascript:alert(1)",
  "\tjavascript:alert(1)",
  "",
];

describe("regra única de URL segura", () => {
  it.each(MALICIOSOS)("caminhoInterno recusa %j (e caminhoSeguro, destinoSeguro e destino() também)", (u) => {
    expect(caminhoInterno(u)).toBeNull();
    expect(caminhoSeguro(u)).toBeNull();
    expect(destinoSeguro(u)).toBe("/app");
    expect(destino(u).tipo).toBe("externo");
  });

  it.each(MALICIOSOS.filter((u) => u !== "https://evil.com"))("hrefSeguro e urlExterna recusam %j", (u) => {
    expect(hrefSeguro(u)).toBeNull();
    expect(urlExterna(u, true)).toBeNull();
  });

  it.each(["https://ex.com/\tx", "https://ex.com/\nx", "https:\\\\evil.com", "https:///evil.com", "http://ex.com"])(
    "urlExterna (só https) recusa %j",
    (u) => expect(urlExterna(u)).toBeNull(),
  );

  it("aceita caminhos internos e https válidos", () => {
    expect(caminhoInterno("/app/feed?aba=governo#x")).toBe("/app/feed?aba=governo#x");
    expect(caminhoSeguro("/entrar?destino=/app")).toBe("/entrar?destino=/app");
    expect(hrefSeguro("/itens/1")).toBe("/itens/1");
    expect(hrefSeguro("https://www.gov.br/receitafederal")).toBe("https://www.gov.br/receitafederal");
    expect(urlExterna("http://ex.com", true)).toBe("http://ex.com");
  });

  it.each(["/\t/evil.com/x", "/\n/evil.com", "javascript:alert(1)", "https://ex.com/\tx"])("LinkPainel não vira link com %j", (u) => {
    const { container } = render(
      <MemoryRouter>
        <LinkPainel href={u}>texto</LinkPainel>
      </MemoryRouter>,
    );
    expect(container.querySelector("a")).toBeNull();
    expect(container.textContent).toBe("texto");
  });

  it.each([
    ["/", "/painel"],
    ["/#bloco-saude", "/painel#bloco-saude"],
    ["/revisao/diagnosticos/d1", "/revisao/d1"],
    ["/relevancia/descartados", "/descartados"],
    ["/alertas?estado=nao_lidos", "/alertas?estado=nao_lidos"],
    ["/acoes?estado=a_fazer", "/acoes?estado=a_fazer"],
    ["/perfil", "/perfil"],
    ["/perfil/versoes/3", "/perfil/versoes/3"],
    ["/perfil/editar/temas", "/perfil/editar/temas"],
    ["/mapa", "/mapa"],
    ["/mapa/beneficios/zfm", "/mapa/beneficios/zfm"],
    ["/referencias", "/referencias"],
    ["/referencias/cargas", "/referencias/enviar"],
    ["/referencias/cargas/12", "/referencias/cargas/12"],
    ["/referencias/pendencias", "/referencias/pendencias"],
    ["/referencias/tabelas/fornecedores?so_pendentes=1", "/referencias/tabelas/fornecedores?so_pendentes=1"],
    ["/auditoria", "/auditoria"],
  ])("destino() leva %j à rota da SPA %j", (href, para) => {
    expect(destino(href)).toEqual({ tipo: "spa", para });
  });

  it.each(["/itens/1/versoes/2/original", "/acoes/1/evidencias/2"])(
    "destino() mantém %j como página do servidor (download)",
    (href) => expect(destino(href)).toEqual({ tipo: "pagina", href }),
  );
});

describe("urlFicticia (endereço fictício da demonstração)", () => {
  it.each([
    "https://demo.invalid/004/15-apuracao-assistida",
    "http://exemplo.invalid",
    "https://DEMO.INVALID/x",
    "https://demo.invalid./x",
    "https://a.b.invalid:8443/x?y=1#z",
  ])("reconhece %j", (u) => expect(urlFicticia(u)).toBe(true));

  it.each([
    "https://www.gov.br/cgibs/resolucoes/15",
    "https://invalid.gov.br/x",
    "https://demo.invalido.com/x",
    "https://gov.br/x?u=demo.invalid",
    "/itens/1/texto",
    "nao é url",
    "",
    null,
    undefined,
  ])("não reconhece %j", (u) => expect(urlFicticia(u)).toBe(false));
});
