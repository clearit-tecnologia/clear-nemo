/** Trecho literal da fonte. A classe `trecho-fonte` marca o texto que não é do sistema (teste do "R$", D008-06). */
export function Citacao({ texto }: { texto: string }) {
  return (
    <blockquote className="citacao">
      <p className="trecho-fonte">{texto}</p>
    </blockquote>
  );
}

export function ListaTrechos({ trechos, titulo = "Trechos da fonte" }: { trechos: string[]; titulo?: string }) {
  if (!trechos.length) return null;
  return (
    <div className="bloco">
      <p className="bloco__rotulo">{titulo}</p>
      <ul className="lista-trechos">
        {trechos.map((t, i) => (
          <li key={i}>
            <Citacao texto={t} />
          </li>
        ))}
      </ul>
    </div>
  );
}
