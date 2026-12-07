import type { Relevancia, Urgencia } from "../api/modelos";
import { ROTULO_MARCA, ROTULO_RELEVANCIA, ROTULO_URGENCIA } from "../util/formato";

/** Relevância como cor semântica, sempre com o texto (nunca só cor). */
export function SeloRelevancia({ valor }: { valor: Relevancia }) {
  return (
    <span className={`selo-rel selo-rel--${valor}`}>
      <span className="selo-rel__marca" aria-hidden="true" />
      <span className="sr-only">Relevância: </span>
      {ROTULO_RELEVANCIA[valor] ?? valor}
    </span>
  );
}

export function MarcadorUrgencia({ valor }: { valor: Urgencia }) {
  return (
    <span className={`selo-rel selo-rel--${valor}`}>
      <span className="selo-rel__marca" aria-hidden="true" />
      Urgência {(ROTULO_URGENCIA[valor] ?? valor).toLowerCase()}
    </span>
  );
}

export function SeloPresumido({ id }: { id?: string }) {
  return (
    <span className="selo-neutro selo-presumido" data-presumido={id}>
      Presumido · aguardando validação fiscal
    </span>
  );
}

export function SeloMarca({ marca }: { marca: string }) {
  return <span className={`selo-neutro selo-marca selo-marca--${marca}`}>{ROTULO_MARCA[marca] ?? marca}</span>;
}
