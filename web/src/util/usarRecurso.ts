import { useCallback, useEffect, useState } from "react";
import { ErroApi } from "../api/api";

export type Recurso<T> =
  | { estado: "carregando"; dados?: undefined; erro?: undefined }
  | { estado: "ok"; dados: T; erro?: undefined }
  | { estado: "erro"; dados?: undefined; erro: ErroApi };

/** Carrega um recurso da API; cancela a requisição anterior quando `chave` muda ou a tela sai. */
export function usarRecurso<T>(carregar: (sinal: AbortSignal) => Promise<T>, chave: string) {
  const [recurso, setRecurso] = useState<Recurso<T>>({ estado: "carregando" });
  const [versao, setVersao] = useState(0);

  useEffect(() => {
    const controle = new AbortController();
    setRecurso({ estado: "carregando" });
    carregar(controle.signal).then(
      (dados) => {
        if (!controle.signal.aborted) setRecurso({ estado: "ok", dados });
      },
      (e: unknown) => {
        if (controle.signal.aborted) return;
        const erro = e instanceof ErroApi ? e : new ErroApi(0, { erro: "desconhecido", mensagem: "Algo deu errado ao carregar." });
        setRecurso({ estado: "erro", erro });
      },
    );
    return () => controle.abort();
    // `carregar` muda a cada render de propósito: quem decide recarregar é a `chave` (ou `recarregar`).
  }, [chave, versao]);

  const recarregar = useCallback(() => setVersao((v) => v + 1), []);
  return { recurso, recarregar, definir: (dados: T) => setRecurso({ estado: "ok", dados }) };
}
