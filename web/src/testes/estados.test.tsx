// Estados de carregamento (rodada de UI de 21/12/2026): texto anunciado + esqueleto decorativo.
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Carregando } from "../componentes/Estados";
import { semViolacoes } from "./apoio";

describe("Carregando", () => {
  it("anuncia o texto (role=status) e mostra o esqueleto escondido de leitor de tela", async () => {
    const { container } = render(<Carregando texto="Carregando as novidades…" />);
    const status = screen.getByRole("status");
    expect(status.textContent).toBe("Carregando as novidades…");
    const esqueleto = container.querySelector(".esqueleto")!;
    expect(esqueleto.getAttribute("aria-hidden")).toBe("true");
    expect(esqueleto.querySelectorAll(".esqueleto__cartao")).toHaveLength(3);
    await semViolacoes(container);
  });

  it("sem esqueleto quando é só uma mensagem (sessão terminou, entrada)", () => {
    const { container } = render(<Carregando texto="Preparando a entrada…" esqueleto={false} />);
    expect(container.querySelector(".esqueleto")).toBeNull();
  });
});
