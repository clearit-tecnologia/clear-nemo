-- 0007 — Fila `alertas` (plano 009) aceita desde já em nucleo.trabalho (revisão do plano 002, I12).
ALTER TABLE nucleo.trabalho DROP CONSTRAINT trabalho_fila_check;
ALTER TABLE nucleo.trabalho ADD CONSTRAINT trabalho_fila_check CHECK (fila IN ('ia', 'geral', 'alertas'));
