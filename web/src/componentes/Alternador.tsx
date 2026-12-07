import { useId, useState, type ReactNode } from "react";

export type OpcaoAlternador = { chave: string; rotulo: string; conteudo: ReactNode };

/**
 * Botões que abrem/fecham um painel de decisão (um por vez), com aria-expanded/aria-controls.
 * Usado nas decisões do Descartados, da revisão e da ação.
 */
export function Alternador({
  opcoes,
  descritoPor,
  rotulo = "O que fazer",
  nivelRotulo,
}: {
  opcoes: OpcaoAlternador[];
  descritoPor?: string;
  rotulo?: string;
  /** Quando os painéis trazem h3, o rótulo vira h2 para manter a hierarquia. */
  nivelRotulo?: 2;
}) {
  const base = useId();
  const [aberto, setAberto] = useState<string | null>(null);
  if (!opcoes.length) return null;
  const atual = opcoes.find((o) => o.chave === aberto);
  return (
    <div className="bloco o-que-fazer">
      {nivelRotulo ? <h2 className="bloco__rotulo">{rotulo}</h2> : <p className="bloco__rotulo">{rotulo}</p>}
      <div className="o-que-fazer__acoes">
        {opcoes.map((o) => (
          <button
            key={o.chave}
            type="button"
            className={`botao ${aberto === o.chave ? "botao--primario" : "botao--secundario"}`}
            aria-expanded={aberto === o.chave}
            aria-controls={aberto === o.chave ? `${base}-painel` : undefined}
            aria-describedby={descritoPor}
            onClick={() => setAberto((a) => (a === o.chave ? null : o.chave))}
          >
            {o.rotulo}
          </button>
        ))}
      </div>
      {atual ? <div id={`${base}-painel`}>{atual.conteudo}</div> : null}
    </div>
  );
}
