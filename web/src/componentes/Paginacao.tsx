import { Link } from "react-router-dom";
import type { Feed } from "../api/modelos";

type Props = { paginacao: Feed["paginacao"]; hrefDaPagina: (pagina: number) => string; rotulo?: string };

export function Paginacao({ paginacao: p, hrefDaPagina, rotulo = "Paginação" }: Props) {
  if (p.paginas <= 1) return null;
  return (
    <nav className="paginacao" aria-label={rotulo}>
      {p.tem_anterior ? (
        <Link to={hrefDaPagina(p.pagina - 1)} className="paginacao__link" rel="prev">
          Página anterior
        </Link>
      ) : (
        <span className="paginacao__vazio" aria-hidden="true" />
      )}
      <span className="paginacao__atual" aria-current="page">
        Página {p.pagina} de {p.paginas}
      </span>
      {p.tem_proxima ? (
        <Link to={hrefDaPagina(p.pagina + 1)} className="paginacao__link" rel="next">
          Próxima página
        </Link>
      ) : (
        <span className="paginacao__vazio" aria-hidden="true" />
      )}
    </nav>
  );
}
