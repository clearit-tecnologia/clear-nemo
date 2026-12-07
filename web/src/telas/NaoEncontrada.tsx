import { Link } from "react-router-dom";
import { usarTituloDocumento } from "../util/titulo";

export function NaoEncontrada() {
  usarTituloDocumento("Página não encontrada");
  return (
    <div className="pagina pagina--leitura">
      <h1 className="titulo-pagina" tabIndex={-1}>
        Página não encontrada
      </h1>
      <p>
        O endereço não existe no painel. <Link to="/">Voltar ao início</Link>
      </p>
    </div>
  );
}
