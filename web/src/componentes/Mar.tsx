/**
 * Decoração "mar de dados" da marca Nemo: ondas suaves e algumas bolhas, só ilustrativa (aria-hidden).
 * Usada com moderação: abertura do Início, estados vazios e tela de entrada. Fica atrás do texto,
 * em tons de baixo contraste do próprio fundo, para não atrapalhar a leitura.
 * As bolhas sobem devagar só se o usuário não pediu menos movimento (prefers-reduced-motion).
 */
export function DecoracaoMar({ variante = "abertura" }: { variante?: "abertura" | "vazio" | "entrada" }) {
  if (variante === "vazio") {
    return (
      <svg className="mar mar--vazio" viewBox="0 0 120 60" aria-hidden="true" focusable="false">
        <circle className="mar__bolha" cx="96" cy="40" r="5" />
        <circle className="mar__bolha mar__bolha--2" cx="108" cy="24" r="3" />
        <circle className="mar__bolha mar__bolha--3" cx="88" cy="16" r="2" />
      </svg>
    );
  }
  return (
    <svg className={`mar mar--${variante}`} viewBox="0 0 400 200" preserveAspectRatio="xMaxYMax slice" aria-hidden="true" focusable="false">
      <path className="mar__onda" d="M120 200c30-26 60-26 90 0s60 26 90 0 60-26 100 0v0H120Z" />
      <path className="mar__onda mar__onda--frente" d="M160 200c25-18 50-18 75 0s50 18 75 0 55-18 90 0v0H160Z" />
      <path className="mar__sonar" d="M330 70a26 26 0 0 1 0 40M346 56a46 46 0 0 1 0 68" />
      <circle className="mar__bolha" cx="300" cy="120" r="7" />
      <circle className="mar__bolha mar__bolha--2" cx="276" cy="86" r="4.5" />
      <circle className="mar__bolha mar__bolha--3" cx="292" cy="58" r="3" />
    </svg>
  );
}
