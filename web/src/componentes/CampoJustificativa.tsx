import { forwardRef } from "react";

export const JUSTIFICATIVA_MIN = 10;
export const JUSTIFICATIVA_MAX = 1000;

/** Mesma regra da API (10 a 1.000 caracteres), com mensagens em pt-BR. */
export function validarJustificativa(valor: string): string | null {
  const t = valor.trim();
  if (!t) return "A justificativa é obrigatória.";
  if (t.length < JUSTIFICATIVA_MIN) return `A justificativa precisa de pelo menos ${JUSTIFICATIVA_MIN} caracteres.`;
  if (t.length > JUSTIFICATIVA_MAX) return `A justificativa pode ter no máximo ${JUSTIFICATIVA_MAX.toLocaleString("pt-BR")} caracteres.`;
  return null;
}

type Props = {
  id: string;
  valor: string;
  aoMudar: (v: string) => void;
  erro?: string;
  dica?: string;
};

export const CampoJustificativa = forwardRef<HTMLTextAreaElement, Props>(function CampoJustificativa(
  { id, valor, aoMudar, erro, dica = "Diga por que." },
  ref,
) {
  return (
    <div className="campo">
      <label htmlFor={id}>Justificativa</label>
      <p className="campo__dica" id={`${id}-dica`}>
        Obrigatória, de {JUSTIFICATIVA_MIN} a {JUSTIFICATIVA_MAX.toLocaleString("pt-BR")} caracteres. {dica}
      </p>
      <textarea
        id={id}
        ref={ref}
        rows={4}
        maxLength={JUSTIFICATIVA_MAX}
        required
        aria-required="true"
        value={valor}
        onChange={(e) => aoMudar(e.target.value)}
        aria-invalid={erro ? true : undefined}
        aria-describedby={`${id}-dica${erro ? ` ${id}-erro` : ""}`}
      />
      {erro ? (
        <p className="campo__erro" id={`${id}-erro`}>
          {erro}
        </p>
      ) : null}
    </div>
  );
});
