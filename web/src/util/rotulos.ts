// Mapa central de rótulos da interface (linguagem de negócio do time fiscal; decisão de 21/12/2026).
// Nomes de tela valem para o menu, o título da página (h1) e o título da aba do navegador, sempre iguais.
// Termos técnicos (hash, extrator, camada, código de regra) só aparecem em texto secundário e recolhível,
// quando servem à auditoria; o rótulo visível é o de negócio.

export const NOMES_TELA = {
  inicio: "Início",
  painel: "Painel",
  novidades: "Novidades",
  descartados: "Descartados",
  revisao: "Revisão fiscal",
  acoes: "Plano de ação",
  alertas: "Alertas",
  chat: "Pergunte ao Nemo",
  configuracao: "Configuração fiscal",
  perfil: "Perfil Fiscal",
  mapa: "Mapa de Benefícios",
  referencias: "Tabelas de referência",
} as const;

/** Rótulos de negócio para os detalhes técnicos que ficam só no bloco "Dados para auditoria". */
export const ROTULOS_AUDITORIA = {
  /** Título do bloco recolhível com os dados técnicos (identificadores, impressões digitais, versões). */
  titulo: "Dados para auditoria",
  /** Hash SHA-256 do arquivo arquivado: prova de que o documento não mudou. */
  impressao: "Impressão digital do arquivo (SHA-256)",
  /** Versão do programa que extraiu o texto do documento. */
  extrator: "Programa de leitura",
  /** Código interno da regra que justificou a relevância. */
  regra: "Código da regra",
  /** Configuração de limiares usada numa resposta do Nemo. */
  configuracao: "Configuração usada",
} as const;

/** Quem decidiu a relevância/versão, em linguagem de negócio (substitui "IA (camada 2)", "Regra determinística"). */
export const ROTULO_ORIGEM_DECISAO: Record<string, string> = {
  regra: "Regras do Perfil Fiscal",
  ia: "Análise da IA",
  humano: "Decisão do time fiscal",
  sistema: "Sistema",
};

/** Etapa da triagem: "camada 1" (regras) e "camada 2" (IA) viram o que acontece em cada uma. */
export function rotuloEtapa(camada: number | string | null | undefined): string {
  camada = camada == null ? camada : Number(camada);
  if (camada === 1) return "triagem pelas regras";
  if (camada === 2) return "análise da IA";
  return camada == null ? "triagem" : `etapa ${camada}`;
}
