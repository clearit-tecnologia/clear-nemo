-- 0009 — Correções das revisões da 002 (26/11/2026).

-- Falha transitória de extração não pode bloquear a reextração da mesma versão (revisão de código).
DROP INDEX classificacao.extracao_documento_unica;
DROP INDEX classificacao.extracao_capitulo_unica;
CREATE UNIQUE INDEX extracao_documento_unica ON classificacao.extracao (documento_versao_id, extrator_versao)
  WHERE capitulo_versao_id IS NULL AND documento_versao_id IS NOT NULL AND resultado = 'sucesso';
CREATE UNIQUE INDEX extracao_capitulo_unica ON classificacao.extracao (capitulo_versao_id, extrator_versao)
  WHERE capitulo_versao_id IS NOT NULL AND resultado = 'sucesso';

-- painel_app só altera as colunas de estado da fila, nunca tipo, chave nem payload (auditoria de segurança).
REVOKE UPDATE ON nucleo.trabalho FROM painel_app;
GRANT UPDATE (estado, tentativas, arrendado_ate, disponivel_em, ultima_causa, atualizado_em, prioridade)
  ON nucleo.trabalho TO painel_app;
