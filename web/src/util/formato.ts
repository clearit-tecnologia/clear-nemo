// Formatação pt-BR no fuso do painel (America/Sao_Paulo, constituição 1.2).
import type { Relevancia, Urgencia } from "../api/modelos";
import { ROTULO_ORIGEM_DECISAO } from "./rotulos";

const FUSO = "America/Sao_Paulo";

const fmtData = new Intl.DateTimeFormat("pt-BR", { timeZone: FUSO, day: "2-digit", month: "2-digit", year: "numeric" });
const fmtDataHora = new Intl.DateTimeFormat("pt-BR", {
  timeZone: FUSO,
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/** "2026-11-30" (data pura) → "30/11/2026", sem passar por fuso. */
export function dataCurta(iso: string | null | undefined): string {
  if (!iso) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (m) return `${m[3]}/${m[2]}/${m[1]}`;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : fmtData.format(d);
}

/** Instante ISO → "07/12/2026 às 11:29". */
export function dataHora(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return fmtDataHora.format(d).replace(", ", " às ");
}

export function plural(n: number, um: string, varios: string): string {
  return `${n.toLocaleString("pt-BR")} ${n === 1 ? um : varios}`;
}

export const ROTULO_RELEVANCIA: Record<Relevancia, string> = {
  alta: "Alta",
  media: "Média",
  baixa: "Baixa",
  nao_se_aplica: "Não se aplica",
};

export const ROTULO_URGENCIA: Record<Urgencia, string> = { alta: "Alta", media: "Média", baixa: "Baixa" };

export const ROTULO_TIPO_FRASE: Record<string, string> = {
  item_novo: "Item novo",
  tramitacao: "Tramitação",
  vigencia: "Vigência",
  revisao: "Revisão",
  acao: "Plano de ação",
  alerta: "Alerta",
  coleta: "Coleta",
};

export const ROTULO_PAPEL: Record<string, string> = {
  oficial: "Oficial (Governo)",
  complementar: "Complementar (Mercado)",
};

export const ROTULO_MARCA: Record<string, string> = {
  trilha_zona_franca: "Zona Franca",
  sinal_buscar_ato: "Notícia: buscar o ato oficial",
  prazo_vencido: "Prazo vencido",
  reavaliacao_diaria: "Subiu na revisão diária",
  em_avaliacao: "Em avaliação",
};

/** Quem decidiu (avaliação, versão): rótulo de negócio do mapa central. */
export const ROTULO_ORIGEM: Record<string, string> = ROTULO_ORIGEM_DECISAO;

export const ROTULO_ATENCAO: Record<string, string> = { prioritaria: "Prioritária", normal: "Normal" };

const ROTULO_TIPO_DATA: Record<string, string> = { vigencia: "vigência", producao: "produção", prazo_acao: "prazo" };

/** "Vigência em 3 dias" | "Vigência em 30/11/2026 · prazo vencido" | "Vigência não identificada". */
export function textoPrazo(data: string | null | undefined, tipo: string | null | undefined, dias: number | null | undefined): {
  texto: string;
  tom: "vencido" | "proximo" | "normal" | "ausente";
} {
  const t = ROTULO_TIPO_DATA[tipo ?? ""] ?? "vigência";
  const T = t.charAt(0).toUpperCase() + t.slice(1);
  if (!data) return { texto: `${T} não identificada`, tom: "ausente" };
  if (dias != null && dias < 0) return { texto: `${T} em ${dataCurta(data)} · prazo vencido`, tom: "vencido" };
  if (dias === 0) return { texto: `${T} hoje (${dataCurta(data)})`, tom: "proximo" };
  if (dias != null && dias <= 30) return { texto: `${T} em ${plural(dias, "dia", "dias")} (${dataCurta(data)})`, tom: "proximo" };
  return { texto: `${T} em ${dataCurta(data)}`, tom: "normal" };
}

export const ROTULO_ESTADO_REVISAO: Record<string, string> = {
  aguardando_revisao: "Aguardando revisão",
  aprovado: "Aprovado",
  ajustado: "Ajustado",
  descartado: "Descartado",
};

export const ROTULO_STATUS_ACAO: Record<string, string> = {
  a_fazer: "A fazer",
  em_andamento: "Em andamento",
  concluida: "Concluída",
  cancelada: "Cancelada",
};

export const ROTULO_SITUACAO_PRAZO: Record<string, string> = {
  no_prazo: "No prazo",
  lembrete_d3: "Vence em até 3 dias",
  vence_hoje: "Vence hoje",
  atrasada: "Atrasada",
  escalar: "Atrasada · escalar",
};

export const ROTULO_ESFORCO: Record<string, string> = { baixo: "Baixo", medio: "Médio", alto: "Alto" };

export const ROTULO_NIVEL: Record<string, string> = { alta: "Alta", media: "Média", baixa: "Baixa" };
