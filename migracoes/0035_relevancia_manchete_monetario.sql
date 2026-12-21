-- 0035 — Relevância: manchete/impacto da IA sem valor monetário (RN10; spec 004; 21/12/2026). Executada como
-- painel_migracao. Não altera a 0034 (já aplicada em bancos locais).
--
-- RN10: "R$" só aparece dentro de citação literal da fonte (.trecho-fonte). Manchete e impacto são texto da IA, não
-- citação; campo com valor monetário ("R$", "reais", "65 bilhões") é gravado como NULL com o motivo
-- `valor_monetario`. Só amplia a lista de motivos aceitos.

ALTER TABLE relevancia.manchete_ia DROP CONSTRAINT manchete_ia_manchete_descarte_check;
ALTER TABLE relevancia.manchete_ia ADD CONSTRAINT manchete_ia_manchete_descarte_check
  CHECK (manchete_descarte IN ('numero_ausente', 'longa_demais', 'trecho_nao_encontrado', 'valor_monetario'));
ALTER TABLE relevancia.manchete_ia DROP CONSTRAINT manchete_ia_impacto_descarte_check;
ALTER TABLE relevancia.manchete_ia ADD CONSTRAINT manchete_ia_impacto_descarte_check
  CHECK (impacto_descarte IN ('numero_ausente', 'longa_demais', 'trecho_nao_encontrado', 'valor_monetario'));
