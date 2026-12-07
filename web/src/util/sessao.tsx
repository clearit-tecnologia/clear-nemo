import { createContext, useContext } from "react";
import type { Sessao } from "../api/modelos";

export const ContextoSessao = createContext<Sessao | null>(null);

export function usarSessao(): Sessao {
  const s = useContext(ContextoSessao);
  if (!s) throw new Error("usarSessao fora do ContextoSessao");
  return s;
}

export function pode(sessao: Sessao, permissao: string): boolean {
  return sessao.permissoes.includes(permissao);
}
