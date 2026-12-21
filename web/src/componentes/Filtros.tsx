import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

export type CampoFiltro = { nome: string; rotulo: string; opcoes: ReadonlyArray<{ valor: string; rotulo: string }>; vazio: string };

type Props = {
  campos: CampoFiltro[];
  valores: Record<string, string>;
  aoAplicar: (v: Record<string, string>) => void;
  hrefLimpar: string;
  rotulo: string;
};

/**
 * Barra de filtros: selects aplicados por botão (nada muda só ao trocar a opção, WCAG 3.2.2). O filtro aplicado
 * fica destacado, a barra diz quantos estão valendo e "Limpar filtros" volta à lista inteira.
 */
export function Filtros({ campos, valores, aoAplicar, hrefLimpar, rotulo }: Props) {
  const [v, setV] = useState(valores);
  const chave = JSON.stringify(valores);
  // Re-sincroniza quando a URL muda (a chave resume os valores).
  useEffect(() => setV(valores), [chave]);
  const algum = Object.values(valores).some(Boolean);
  const quantos = campos.filter((c) => valores[c.nome]).length;
  function enviar(e: FormEvent) {
    e.preventDefault();
    aoAplicar(v);
  }
  return (
    <form className="filtro" onSubmit={enviar} role="search" aria-label={rotulo}>
      {campos.map((c) => (
        <span key={c.nome} className={`filtro__campo${valores[c.nome] ? " filtro__campo--ativo" : ""}`}>
          <label htmlFor={`filtro-${c.nome}`}>{c.rotulo}</label>
          <select id={`filtro-${c.nome}`} value={v[c.nome] ?? ""} onChange={(e) => setV({ ...v, [c.nome]: e.target.value })}>
            <option value="">{c.vazio}</option>
            {c.opcoes.map((o) => (
              <option key={o.valor} value={o.valor}>
                {o.rotulo}
              </option>
            ))}
          </select>
        </span>
      ))}
      <button type="submit" className="botao botao--secundario">
        Aplicar
      </button>
      {algum ? (
        <>
          <span className="filtro__estado">{quantos === 1 ? "1 filtro aplicado" : `${quantos} filtros aplicados`}</span>
          <Link to={hrefLimpar} className="botao botao--secundario botao--p">
            Limpar filtros
          </Link>
        </>
      ) : null}
    </form>
  );
}
