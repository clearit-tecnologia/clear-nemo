import type { SugestaoIA } from "../api/modelos";
import { ROTULO_ATENCAO } from "../util/formato";
import { ListaTrechos } from "./Citacao";

/** Recomendação discreta da IA: não altera a relevância nem a ordem; quem decide é o time fiscal. */
export function SugestaoIa({ sugestao, aberta = false }: { sugestao: SugestaoIA; aberta?: boolean }) {
  const atencao = ROTULO_ATENCAO[sugestao.atencao] ?? sugestao.atencao;
  return (
    <details className="sugestao-ia" open={aberta}>
      <summary>
        <span className="sugestao-ia__rotulo">Sugestão da IA</span>
        {sugestao.demo ? <span className="sugestao-ia__demo"> (demonstração)</span> : null}
        <span>: atenção {atencao.toLowerCase()}</span>
      </summary>
      <div className="sugestao-ia__corpo">
        <p>{sugestao.justificativa}</p>
        <ListaTrechos trechos={sugestao.trechos} titulo="Trechos citados pela IA" />
        <p className="nota">É uma recomendação: não muda a relevância nem a ordem. Quem decide é o time fiscal.</p>
      </div>
    </details>
  );
}
