import { Link } from "react-router-dom";
import { usarTituloDocumento } from "../util/titulo";

/** Área prevista, ainda sem tela: aviso simples, sem dados. */
export function EmConstrucao({ titulo, aviso }: { titulo: string; aviso: string }) {
  usarTituloDocumento(titulo);
  return (
    <div className="pagina pagina--leitura">
      <h1 className="titulo-pagina" tabIndex={-1}>
        {titulo}
      </h1>
      <div className="mensagem mensagem--aviso" role="status">
        <p>
          <strong>Em construção:</strong> {aviso}
        </p>
      </div>
      <p>
        <Link to="/">Voltar ao início</Link>
      </p>
    </div>
  );
}
