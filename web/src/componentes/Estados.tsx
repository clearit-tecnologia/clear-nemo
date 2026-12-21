import { DecoracaoMar } from "./Mar";
import type { ReactNode } from "react";
import type { ErroApi } from "../api/api";

/**
 * Carregando: o texto (anunciado por leitor de tela, role=status) e um esqueleto de cartões que antecipa o
 * formato da página. Com movimento reduzido, o esqueleto fica parado. `esqueleto={false}` só mostra o texto.
 */
export function Carregando({ texto = "Carregando…", esqueleto = true }: { texto?: string; esqueleto?: boolean }) {
  return (
    <div className="estado estado--carregando" role="status">
      <p className="estado__texto">{texto}</p>
      {esqueleto ? (
        <div className="esqueleto" aria-hidden="true">
          {[0, 1, 2].map((i) => (
            <div key={i} className="esqueleto__cartao">
              <span className="esqueleto__linha esqueleto__linha--curta" />
              <span className="esqueleto__linha esqueleto__linha--titulo" />
              <span className="esqueleto__linha" />
              <span className="esqueleto__linha esqueleto__linha--media" />
            </div>
          ))}
        </div>
      ) : null}
    </div>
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
  if (erro.status === 401) return <Carregando texto="Sua sessão terminou. Levando você para a entrada…" esqueleto={false} />;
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
