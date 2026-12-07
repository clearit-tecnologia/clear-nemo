// Apelidos dos esquemas do contrato. Os tipos vêm de `tipos.ts` (gerado por `npm run tipos`); não escreva à mão.
import type { components } from "./tipos";

type E = components["schemas"];

export type Sessao = E["Sessao"];
export type Estado = E["Estado"];
export type ResumoDia = E["ResumoDia"];
export type Frase = E["Frase"];
export type FonteFrase = E["FonteFrase"];
export type Feed = E["Feed"];
export type ItemFeed = E["ItemFeed"];
export type SugestaoIA = E["SugestaoIA"];
export type DetalheItem = E["DetalheItem"];
export type Motivo = E["Motivo"];
export type Sinalizacao = E["Sinalizacao"];
export type Reclassificar = E["Reclassificar"];
export type ConfirmarDescarte = E["ConfirmarDescarte"];
export type ResultadoDecisao = E["ResultadoDecisao"];
export type Presumido = E["Presumido"];
export type CorpoErro = E["Erro"];
export type Relevancia = ItemFeed["relevancia"];
export type Urgencia = Frase["urgencia"];
export type Aba = Feed["aba"];
export type Dashboard = E["Dashboard"];
export type LinhaPrioridade = E["LinhaPrioridade"];
export type CartaoTema = E["CartaoTema"];
export type ResumoFeed = E["ResumoFeed"];
export type FonteSaude = E["FonteSaude"];
export type Pendencias = E["Pendencias"];
export type Descartados = E["Descartados"];
export type ItemDescartado = E["ItemDescartado"];
