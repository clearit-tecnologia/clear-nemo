import { Link } from "react-router-dom";

/**
 * Marca "Nemo" (arte original; o tema é "navegar no mar de dados").
 * Símbolo: um peixinho geométrico (corpo em lente, cauda triangular, olho) com um traço de sonar à frente
 * e uma onda embaixo. Nada de personagem, peixe-palhaço ou listras: só formas simples nas cores da marca
 * (navy #292658, ciano #30AEE5, lavanda #8F8AE0).
 * O nome acessível vem do aria-label e contém o texto visível (WCAG 2.5.3).
 * Cores por classe (CSS), nunca por atributo style: `fundo="navy"` para o cabeçalho, `fundo="claro"` para fundo claro.
 */
export function SimboloLogo({ className = "" }: { className?: string }) {
  return (
    <svg className={`logo__simbolo ${className}`} viewBox="0 0 32 32" width="32" height="32" aria-hidden="true" focusable="false">
      <path className="logo__cauda" d="M9.5 13 3 7.5l1.8 5.5L3 18.5Z" />
      <path className="logo__corpo" d="M8 13c3.6-6.4 13-7.2 17.6 0-4.6 7.2-14 6.4-17.6 0Z" />
      <path className="logo__barbatana" d="M14 13.6l3.4 3.2h-4.2Z" />
      <circle className="logo__olho" cx="21" cy="11.8" r="1.5" />
      <path className="logo__sonar" d="M27.6 9.6a5 5 0 0 1 0 6.8M29.8 7.6a8 8 0 0 1 0 10.8" fill="none" strokeWidth="1.5" strokeLinecap="round" />
      <path className="logo__onda" d="M3 25.5c2.2-2 4.3-2 6.5 0s4.3 2 6.5 0 4.3-2 6.5 0 4.3 2 6.5 0" fill="none" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

function Marca() {
  return (
    <>
      <SimboloLogo />
      <span className="logo__texto">
        <span className="logo__nome">Nemo</span>
        <span className="logo__assinatura">por ClearIT</span>
      </span>
    </>
  );
}

/** `link={false}` (tela de entrada): só a marca, sem levar à página inicial; o texto visível já é o nome. */
export function Logo({ fundo = "navy", link = true, grande = false }: { fundo?: "navy" | "claro"; link?: boolean; grande?: boolean }) {
  const classe = `logo logo--${fundo}${grande ? " logo--grande" : ""}`;
  if (!link) {
    return (
      <p className={classe}>
        <Marca />
      </p>
    );
  }
  return (
    <Link to="/" className={classe} aria-label="Nemo por ClearIT, página inicial">
      <Marca />
    </Link>
  );
}
