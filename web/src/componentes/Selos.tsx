import type { Relevancia, Tom, Urgencia } from "../api/modelos";
import { ROTULO_MARCA, ROTULO_RELEVANCIA, textoPrazo } from "../util/formato";

/*
 * Escala única de selos (rodada de UI de 21/12/2026): mesma altura, raio, tipo e espaçamento para relevância,
 * urgência, PRESUMIDO, IA, prazo, origem e status. A cor só reforça; o significado está sempre no texto.
 * Classes: .pilula (relevância/urgência, com ponto de forma própria) e .etiqueta (os demais); ver componentes.css.
 */

/**
 * Pílula semântica (alta/média/baixa/não se aplica): fundo tingido, ponto com forma própria
 * (quadrado, círculo, anel, anel quadrado) e sempre texto. Base comum de relevância e urgência.
 */
export function Pilula({ nivel, prefixo, rotulo }: { nivel: Relevancia; prefixo: string; rotulo: string }) {
  return (
    <span className={`pilula pilula--${nivel}`}>
      <span className="pilula__ponto" aria-hidden="true" />
      <span className="sr-only">{prefixo}: </span>
      {rotulo}
    </span>
  );
}

export function SeloRelevancia({ valor }: { valor: Relevancia }) {
  return <Pilula nivel={valor} prefixo="Relevância" rotulo={ROTULO_RELEVANCIA[valor] ?? valor} />;
}

const ROTULO_PILULA: Record<Urgencia, string> = { alta: "Urgente", media: "Atenção", baixa: "Para saber" };

export function PilulaUrgencia({ valor }: { valor: Urgencia }) {
  return <Pilula nivel={valor} prefixo="Urgência" rotulo={ROTULO_PILULA[valor] ?? valor} />;
}

export function SeloPresumido({ id }: { id?: string }) {
  return (
    <span className="etiqueta etiqueta--presumido" data-presumido={id}>
      Presumido · aguardando validação fiscal
    </span>
  );
}

/** Selo da IA (violeta): marca o que foi escrito pela IA. */
export function SeloIa({ rotulo = "Resumo gerado pela IA", id }: { rotulo?: string; id?: string }) {
  return (
    <span className="etiqueta etiqueta--ia" id={id}>
      <span className="ponto-ia" aria-hidden="true" />
      {rotulo}
    </span>
  );
}

/** Prazo/vigência como selo: vencido (tom de alerta), próximo (aviso), demais (neutro). */
export function SeloPrazo({ data, tipo, dias }: { data?: string | null; tipo?: string | null; dias?: number | null }) {
  const prazo = textoPrazo(data, tipo, dias);
  return <span className={`etiqueta etiqueta--prazo prazo prazo--${prazo.tom}`}>{prazo.texto}</span>;
}

/** Origem da fonte: só a complementar (Mercado) ganha selo, porque não fundamenta diagnóstico. */
export function SeloOrigem({ papel }: { papel?: string | null }) {
  if (papel !== "complementar") return null;
  return <span className="etiqueta etiqueta--origem">Fonte complementar</span>;
}

export function SeloMarca({ marca }: { marca: string }) {
  return <span className={`etiqueta etiqueta--${marca}`}>{ROTULO_MARCA[marca] ?? marca}</span>;
}

/**
 * Selo com tom (ok, aviso, erro, info, neutro) da 003: status do benefício, resultado e decisão da carga.
 * O tom só reforça; o significado está sempre no texto. `prefixo` vai só para leitor de tela ("Status: ").
 */
export function SeloTom({ rotulo, tom, prefixo }: { rotulo: string; tom: Tom; prefixo?: string }) {
  return (
    <span className={`etiqueta etiqueta--tom etiqueta--${tom}`}>
      {prefixo ? <span className="sr-only">{prefixo}: </span> : null}
      {rotulo}
    </span>
  );
}
