// Apoio aos formulários das telas da 003: mensagem de erro por campo, aria-describedby e erro geral.
import { useEffect, type RefObject } from "react";

/** Junta os ids de dica e de erro do campo (ou undefined, para não gerar aria-describedby vazio). */
export function descritoPor(id: string, erro?: string, dica = false): string | undefined {
  return [dica ? `${id}-dica` : null, erro ? `${id}-erro` : null].filter(Boolean).join(" ") || undefined;
}

export function ErroCampo({ id, erro }: { id: string; erro?: string }) {
  return erro ? (
    <p className="campo__erro" id={`${id}-erro`}>
      {erro}
    </p>
  ) : null;
}

/** Erros que não são de um campo da tela (inclui `geral` do 422). */
export function ErrosGerais({ erros, campos }: { erros: Record<string, string>; campos: (chave: string) => boolean }) {
  const gerais = Object.entries(erros).filter(([k]) => !campos(k));
  if (!gerais.length) return null;
  return (
    <div className="mensagem mensagem--erro" role="alert">
      {gerais.map(([k, v]) => (
        <p key={k}>{v}</p>
      ))}
    </div>
  );
}

/** Depois de um envio com erro, leva o foco ao primeiro campo marcado como inválido. */
export function usarFocoNoErro(form: RefObject<HTMLFormElement | null>, erros: Record<string, string>): void {
  useEffect(() => {
    if (!Object.keys(erros).length) return;
    form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }, [erros, form]);
}
