import type { Presumido } from "../api/modelos";
import { SeloPresumido } from "./Selos";

/** Selo "Presumido" só quando a página declara o valor presumido (`presumidos` vem da API). */
export function SeloSePresumido({ id, presumidos }: { id: string; presumidos: Presumido[] }) {
  return presumidos.some((p) => p.id === id) ? <SeloPresumido id={id} /> : null;
}

/** Rodapé "Valores presumidos nesta página" (decisão do fiscal pendente). */
export function ListaPresumidos({ presumidos }: { presumidos: Presumido[] }) {
  if (!presumidos.length) return null;
  return (
    <aside className="presumidos" aria-label="Valores presumidos">
      <p className="nota">Valores adotados provisoriamente; aguardam validação do time fiscal.</p>
      <ul>
        {presumidos.map((x) => (
          <li key={x.id}>
            <SeloPresumido id={x.id} /> {x.descricao}
          </li>
        ))}
      </ul>
    </aside>
  );
}

/** Palavras-chave e termos como chips (texto da equipe, nunca HTML). */
export function ListaChips({ itens, rotulo }: { itens: string[]; rotulo: string }) {
  if (!itens.length) return <p className="nota">Nenhum termo cadastrado.</p>;
  return (
    <ul className="lista-chips" aria-label={rotulo}>
      {itens.map((p, i) => (
        <li key={`${p}|${i}`} className="chip">
          {p}
        </li>
      ))}
    </ul>
  );
}
