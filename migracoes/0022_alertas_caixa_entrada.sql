-- 0022 — Escalonamento de ação na caixa de entrada da aplicação (spec 009 CA009-16, plano 009 §6.4 e T17;
-- spec 006 D006-03, D006-16, D006-19).
-- Tipo de alerta `escalonamento_acao` e canal interno `caixa_entrada` (grava para identidades do painel, por
-- `ator_id`; não depende de Graph nem de Teams). A migração `alertas_v2` da T01 redefine estes CHECKs com os demais
-- tipos novos e tem de manter os dois valores daqui.

ALTER TABLE alertas.alerta DROP CONSTRAINT alerta_tipo_alerta_check;
ALTER TABLE alertas.alerta ADD CONSTRAINT alerta_tipo_alerta_check CHECK (tipo_alerta IN (
  'relevancia_alta', 'continuacao_diagnostico', 'resumo_diario', 'resumo_semanal',
  'falha_coleta', 'normalizacao', 'seguranca', 'falha_processamento', 'lembrete_acao',
  'escalonamento_acao'));

-- Aviso pessoal: o escalonamento sempre tem destinatária (uma linha por administradora, D006-16).
ALTER TABLE alertas.alerta ADD CONSTRAINT alerta_escalonamento_pessoal
  CHECK (tipo_alerta <> 'escalonamento_acao' OR para_ator IS NOT NULL);

ALTER TABLE alertas.entrega DROP CONSTRAINT entrega_canal_check;
ALTER TABLE alertas.entrega ADD CONSTRAINT entrega_canal_check
  CHECK (canal IN ('arquivo', 'email_graph', 'teams_workflows', 'caixa_entrada'));
