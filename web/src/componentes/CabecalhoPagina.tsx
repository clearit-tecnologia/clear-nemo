import type { ReactNode } from "react";
import { Link } from "react-router-dom";

type Props = {
  titulo: ReactNode;
  /** Uma frase curta sobre a página (opcional). */
  sub?: ReactNode;
  /** Botões/links da página, alinhados à direita do título. */
  acoes?: ReactNode;
  /** Link de volta, acima do título. */
  voltar?: { para: string; rotulo: string };
  /** Selos acima do título (ex.: status do benefício). */
  antes?: ReactNode;
  /** Conteúdo complementar logo abaixo (contagens, notas, selo da IA). */
  children?: ReactNode;
  idTitulo?: string;
};

/**
 * Cabeçalho padrão das páginas (decisão de 21/12/2026): título, subtítulo opcional e ações à direita.
 * O h1 recebe tabIndex=-1 porque a casca move o foco para ele a cada troca de rota.
 */
export function CabecalhoPagina({ titulo, sub, acoes, voltar, antes, children, idTitulo }: Props) {
  return (
    <div className="pagina__cabeca">
      {voltar ? (
        <p className="voltar">
          <Link to={voltar.para}>{voltar.rotulo}</Link>
        </p>
      ) : null}
      <div className="pagina__linha">
        <div className="pagina__titulos">
          {antes}
          <h1 className="titulo-pagina" id={idTitulo} tabIndex={-1}>
            {titulo}
          </h1>
          {sub ? <p className="pagina__sub">{sub}</p> : null}
        </div>
        {acoes ? <div className="pagina__acoes pagina__acoes--topo">{acoes}</div> : null}
      </div>
      {children}
    </div>
  );
}
