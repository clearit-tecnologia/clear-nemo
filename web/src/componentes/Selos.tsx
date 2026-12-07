import type { Relevancia, Urgencia } from "../api/modelos";
import { ROTULO_MARCA, ROTULO_RELEVANCIA } from "../util/formato";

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

const ROTULO_PILULA: Record<Urgencia, string> = { alta: "Urgente", media: "Atenção", baixa: "Para saber" };

/** Urgência do Início como pílula: ponto com forma própria (não só cor) + rótulo em texto. */
export function PilulaUrgencia({ valor }: { valor: Urgencia }) {
  return (
    <span className={`pilula-urgencia pilula-urgencia--${valor}`}>
      <span className="pilula-urgencia__ponto" aria-hidden="true" />
      <span className="sr-only">Urgência: </span>
      {ROTULO_PILULA[valor] ?? valor}
    </span>
  );
}
