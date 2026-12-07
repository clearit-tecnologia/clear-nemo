import { Link } from "react-router-dom";

/**
 * Marca do produto "Painel Tributário" (original; não usa nem imita a logo da ClearIT, só as cores).
 * Símbolo: uma folha de norma com cantos arredondados; a primeira linha é uma barra ciano de destaque
 * (o que importa) e, no canto, um sinal circular com check (acompanhado/validado).
 * O nome acessível vem do aria-label (contém o texto visível, WCAG 2.5.3).
 * Cores por classe (CSS), nunca por atributo style: `fundo="navy"` para o cabeçalho, `fundo="claro"` para fundo claro.
 */
export function SimboloLogo({ className = "" }: { className?: string }) {
  return (
    <svg className={`logo__simbolo ${className}`} viewBox="0 0 32 32" width="32" height="32" aria-hidden="true" focusable="false">
      <rect className="logo__folha" x="4" y="4" width="20" height="25" rx="4" />
      <rect className="logo__linha-destaque" x="8" y="10" width="12" height="3" rx="1.5" />
      <rect className="logo__linha" x="8" y="16" width="9" height="2.2" rx="1.1" />
      <rect className="logo__linha" x="8" y="21" width="11" height="2.2" rx="1.1" />
      <circle className="logo__sinal-anel" cx="24.5" cy="7.5" r="6.5" />
      <circle className="logo__sinal" cx="24.5" cy="7.5" r="5" />
      <path className="logo__check" d="M22.2 7.6l1.6 1.6 3-3.1" fill="none" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Logo({ fundo = "navy" }: { fundo?: "navy" | "claro" }) {
  return (
    <Link to="/" className={`logo logo--${fundo}`} aria-label="Painel Tributário por ClearIT, página inicial">
      <SimboloLogo />
      <span className="logo__texto">
        <span className="logo__nome">
          <span className="logo__nome-curto">Painel</span>
          <span className="logo__nome-resto"> Tributário</span>
        </span>
        <span className="logo__assinatura">por ClearIT</span>
      </span>
    </Link>
  );
}
