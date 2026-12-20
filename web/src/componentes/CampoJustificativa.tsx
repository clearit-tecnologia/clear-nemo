import { forwardRef } from "react";

export const JUSTIFICATIVA_MIN = 10;
export const JUSTIFICATIVA_MAX = 1000;

/**
 * Mesma regra da API (10 a 1.000 caracteres), com mensagens em pt-BR. `minimo` = 1 para as rotas da 003
 * (Perfil, Mapa e Referências), que exigem só a justificativa preenchida.
 */
export function validarJustificativa(valor: string, minimo = JUSTIFICATIVA_MIN): string | null {
  const t = valor.trim();
  if (!t) return "A justificativa é obrigatória.";
  if (t.length < minimo) return `A justificativa precisa de pelo menos ${minimo} caracteres.`;
  if (t.length > JUSTIFICATIVA_MAX) return `A justificativa pode ter no máximo ${JUSTIFICATIVA_MAX.toLocaleString("pt-BR")} caracteres.`;
  return null;
}

type Props = {
  id: string;
  valor: string;
  aoMudar: (v: string) => void;
  erro?: string;
  dica?: string;
  /** Mínimo de caracteres exibido na dica (padrão 10; 1 = só obrigatória). */
  minimo?: number;
  linhas?: number;
};

export const CampoJustificativa = forwardRef<HTMLTextAreaElement, Props>(function CampoJustificativa(
  { id, valor, aoMudar, erro, dica = "Diga por que.", minimo = JUSTIFICATIVA_MIN, linhas = 4 },
  ref,
) {
  const limite = JUSTIFICATIVA_MAX.toLocaleString("pt-BR");
  return (
    <div className="campo">
      <label htmlFor={id}>Justificativa</label>
      <p className="campo__dica" id={`${id}-dica`}>
        {minimo > 1 ? `Obrigatória, de ${minimo} a ${limite} caracteres.` : `Obrigatória, até ${limite} caracteres.`} {dica}
      </p>
      <textarea
        id={id}
        ref={ref}
        rows={linhas}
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
