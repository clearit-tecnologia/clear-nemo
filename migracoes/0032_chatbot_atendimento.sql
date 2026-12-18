-- 0032 — Chatbot: atendimento com fila, streaming e cancelamento (spec 007 §5.3; D007-09, D007-10; CA007-07, 09, 11,
-- 12, 13; lote 2 de 18/12/2026). Executada como painel_migracao. Não altera a 0031 (já aplicada em bancos locais).
--
-- Resultados novos (o registro é gravado uma vez, no estado final; a tabela é imutável):
-- * `recusada_fila_cheia`   — fila com o máximo de perguntas aguardando (CA007-11);
-- * `recusada_em_andamento` — a usuária já tem uma pergunta aguardando ou em geração (CA007-12).
--   PRESUMIDO(fis-d007-09-em-andamento): a spec só nomeia "recusada por fila cheia"; a recusa por pergunta em
--   andamento ganhou resultado próprio para a auditoria distinguir as duas.
-- * `cancelada`             — cancelada pela usuária, por desconexão ou no encerramento do processo (CA007-09/13).
--   PRESUMIDO(fis-d007-cancelada-sem-texto): o texto parcial já exibido não é guardado.

ALTER TABLE chatbot.resposta DROP CONSTRAINT resposta_resultado_check;
ALTER TABLE chatbot.resposta
  ADD CONSTRAINT resposta_resultado_check CHECK (resultado IN (
    'respondida', 'sem_base_limiar', 'sem_base_oficial', 'substituida_citacao', 'substituida_calculo',
    'sem_base_modelo', 'tabela_svrs', 'erro', 'recusada_fila_cheia', 'recusada_em_andamento', 'cancelada'));

-- Cancelamento e métricas (D007-10: medidas como referência; nenhuma meta de tempo bloqueia a entrega).
ALTER TABLE chatbot.resposta
  ADD COLUMN cancelada_fase       text CHECK (cancelada_fase IN ('fila', 'busca', 'geracao')),
  ADD COLUMN cancelada_por        text CHECK (cancelada_por IN ('usuaria', 'desconexao', 'encerramento')),
  ADD COLUMN fila_posicao_inicial integer CHECK (fila_posicao_inicial >= 0),
  ADD COLUMN recebida_ms          integer CHECK (recebida_ms >= 0),
  ADD COLUMN espera_fila_ms       integer CHECK (espera_fila_ms >= 0),
  ADD COLUMN documentos_ms        integer CHECK (documentos_ms >= 0),
  ADD COLUMN primeira_frase_ms    integer CHECK (primeira_frase_ms >= 0),
  ADD COLUMN geracao_ms           integer CHECK (geracao_ms >= 0),
  ADD COLUMN modelo_revisao       text,
  ADD CONSTRAINT resposta_cancelada_completa
    CHECK (resultado <> 'cancelada' OR (cancelada_fase IS NOT NULL AND cancelada_por IS NOT NULL)),
  ADD CONSTRAINT resposta_cancelamento_so_cancelada
    CHECK (resultado = 'cancelada' OR (cancelada_fase IS NULL AND cancelada_por IS NULL));

COMMENT ON COLUMN chatbot.resposta.recebida_ms IS 'Da chegada da pergunta à confirmação de recebimento (referência: 2 s).';
COMMENT ON COLUMN chatbot.resposta.espera_fila_ms IS 'Tempo aguardando na fila até a geração começar.';
COMMENT ON COLUMN chatbot.resposta.documentos_ms IS 'Da chegada aos documentos encontrados (busca concluída).';
COMMENT ON COLUMN chatbot.resposta.primeira_frase_ms IS
  'Da chegada à primeira frase validada (referência de 30 s no p90; não bloqueia, D007-10).';
COMMENT ON COLUMN chatbot.resposta.geracao_ms IS 'Duração da geração pelo LLM (do pedido ao último pedaço).';
COMMENT ON COLUMN chatbot.resposta.modelo_revisao IS 'Revisão dos pesos do modelo, vinda da configuração.';

-- ---- histórico (D007-03): colunas novas no fim (CREATE OR REPLACE só aceita colunas no fim) ------------------
CREATE OR REPLACE VIEW chatbot.historico AS
SELECT p.id, p.criado_em, p.origem, p.ator_nome, p.perfil, p.texto AS pergunta, r.resultado,
       (SELECT count(*) FROM chatbot.recuperado x WHERE x.pergunta_id = p.id AND x.citado)::integer AS n_citacoes,
       p.ator_id, p.mascaras, r.mensagens_fixas, r.frases, r.link_svrs, r.modelo, r.prompt_versao, r.schema_versao,
       r.config_sha256, r.geracao_id,
       r.cancelada_fase, r.cancelada_por, r.fila_posicao_inicial, r.total_ms, r.recebida_ms, r.espera_fila_ms,
       r.documentos_ms, r.primeira_frase_ms, r.geracao_ms, r.adaptador, r.modelo_revisao
  FROM chatbot.pergunta p
  LEFT JOIN chatbot.resposta r ON r.pergunta_id = p.id;

GRANT SELECT ON chatbot.historico TO painel_app;

-- O ALTER DEFAULT PRIVILEGES da 0020 dá INSERT também às visões; as simples são atualizáveis.
DO $$
DECLARE v record;
BEGIN
  FOR v IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'chatbot' AND c.relkind IN ('v', 'm') LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON chatbot.%I FROM painel_app', v.relname);
  END LOOP;
END $$;
