import { DecoracaoMar } from "./Mar";
import type { ReactNode } from "react";
import type { ErroApi } from "../api/api";

export function Carregando({ texto = "Carregando…" }: { texto?: string }) {
  return (
    <p className="estado estado--carregando" role="status">
      {texto}
    </p>
  );
}

export function EstadoVazio({ children }: { children: ReactNode }) {
  return (
    <div className="estado estado--vazio">
      <DecoracaoMar variante="vazio" />
      {children}
    </div>
  );
}

const TITULOS: Record<number, string> = {
  0: "Sem conexão",
  403: "Sem permissão",
  404: "Não encontrado",
};

export function EstadoErro({ erro, aoTentarDeNovo }: { erro: ErroApi; aoTentarDeNovo?: () => void }) {
  if (erro.status === 401) return <Carregando texto="Sua sessão terminou. Levando você para a entrada…" />;
  return (
    <div className="estado estado--erro" role="alert">
      <p className="estado__titulo">{TITULOS[erro.status] ?? "Não foi possível carregar"}</p>
      <p>{erro.message}</p>
      {aoTentarDeNovo && erro.status !== 403 && erro.status !== 404 ? (
        <button type="button" className="botao botao--secundario" onClick={aoTentarDeNovo}>
          Tentar de novo
        </button>
      ) : null}
    </div>
  );
}
