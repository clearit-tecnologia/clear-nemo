import { useEffect } from "react";

export function usarTituloDocumento(titulo: string): void {
  useEffect(() => {
    document.title = `${titulo} · Painel Tributário`;
  }, [titulo]);
}
