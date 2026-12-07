// RN10 / CA008-11: o sistema não escreve "R$"; só pode aparecer dentro de trecho literal (.trecho-fonte).
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { DetalheItem, Feed, ResumoDia } from "../api/modelos";
import { fixture, instalarApi, renderApp, textoDoSistema } from "./apoio";

describe('nenhum "R$" fora de .trecho-fonte', () => {
  it.each([
    ["/", "list", "O que você precisa ver"],
    ["/feed", "list", "Itens de relevância alta e média"],
    ["/itens/ceacefe1-0d20-516c-adfd-ad386e85a6f2", "button", "Reclassificar"],
  ])("%s", async (caminho, papel, nome) => {
    instalarApi();
    const { container } = renderApp(caminho);
    await screen.findByRole(papel, { name: nome });
    expect(textoDoSistema(container)).not.toContain("R$");
  });

  it("valores literais da fonte (títulos e trechos) ficam marcados como .trecho-fonte", async () => {
    const f = fixture<Feed>("feed_governo");
    f.principais[0]!.titulo = "Resolução que fixa multa de R$ 500,00";
    f.principais[0]!.trechos = ["Multa de R$ 1.000,00 por nota."];
    const d = fixture<DetalheItem>("item");
    d.motivos[0]!.trecho = "Teto de R$ 2.000,00.";
    const r = fixture<ResumoDia>("resumo_do_dia");
    r.frases[0]!.trechos = ["Valor de R$ 10,00."];
    instalarApi({ "GET /api/feed": { corpo: f }, "GET /api/itens/:id": { corpo: d }, "GET /api/resumo-do-dia": { corpo: r } });

    for (const [caminho, papel, nome] of [
      ["/feed", "list", "Itens de relevância alta e média"],
      ["/itens/x", "button", "Reclassificar"],
      ["/", "list", "O que você precisa ver"],
    ] as const) {
      const { container, unmount } = renderApp(caminho);
      await screen.findByRole(papel, { name: nome });
      expect(container.textContent).toContain("R$");
      expect(textoDoSistema(container)).not.toContain("R$");
      unmount();
    }
  });
});
