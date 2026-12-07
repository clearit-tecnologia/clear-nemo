import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { destino } from "../util/rotas";
import { urlExterna } from "../util/url";

type Props = { href: string; className?: string; children: ReactNode; "aria-describedby"?: string };

/** Link para um href da API: rota da SPA quando há tela React; senão, a tela atual (Jinja) ou o site externo. */
export function LinkPainel({ href, className, children, ...resto }: Props) {
  const d = destino(href);
  if (d.tipo === "spa") {
    return (
      <Link to={d.para} className={className} {...resto}>
        {children}
      </Link>
    );
  }
  if (d.tipo === "externo") {
    // Só http(s): qualquer outro esquema (javascript:, data:…) vira texto, nunca link.
    if (!urlExterna(d.href, true)) return <span className={className}>{children}</span>;
    return (
      <a href={d.href} className={className} rel="noopener noreferrer" {...resto}>
        {children}
      </a>
    );
  }
  return (
    <a href={d.href} className={className} {...resto}>
      {children}
    </a>
  );
}
