-- 0034 — Relevância: manchete e impacto da IA no feed e motivo `lei_da_reforma` (spec 004; 20/12/2026). Executada
-- como painel_migracao.
--
-- 1. PRESUMIDO(fis-d004-manchete-ia): antes de abrir o item, o feed mostra por que ele importa. A manchete (até 110
--    caracteres) e o impacto (1 ou 2 frases) vêm da camada 2 (schema `relevancia` v2) ou, para os itens que a
--    camada 1 decide sozinha, do trabalho `relevancia_manchete.gerar`, que nunca muda a relevância. Campo cujo número
--    não está no título nem nos trechos citados é gravado como NULL, com o motivo do descarte. Tabela própria e
--    imutável (como `sugestao_ia`): a avaliação não muda; a leitura junta pela classificação da avaliação vigente.
-- 2. PRESUMIDO(fis-d004-trilha-com-termo): o texto compilado da LC 214 (fonte da trilha no catálogo) passa a ter o
--    motivo `lei_da_reforma` em vez de `trilha_zona_franca`. Só amplia a lista de códigos aceitos.

ALTER TABLE relevancia.motivo DROP CONSTRAINT motivo_codigo_check;
ALTER TABLE relevancia.motivo ADD CONSTRAINT motivo_codigo_check
  CHECK (codigo IN ('trilha_zona_franca', 'exclusao', 'sem_termos_da_reforma', 'camada2', 'vigencia_proxima',
                    'alteracao_vigencia_90d', 'vigencia_365d', 'reclassificacao_humana', 'reforco_zona_franca',
                    'lei_da_reforma'));

CREATE TABLE relevancia.manchete_ia (
  id                bigserial PRIMARY KEY,
  item_id           uuid NOT NULL REFERENCES coleta.item (id),
  avaliacao_id      uuid NOT NULL REFERENCES relevancia.avaliacao (id),
  classificacao_id  uuid NOT NULL REFERENCES classificacao.classificacao (id),
  origem            text NOT NULL CHECK (origem IN ('camada2', 'lote')),
  manchete          text CHECK (length(btrim(manchete)) BETWEEN 1 AND 110),
  impacto           text CHECK (length(btrim(impacto)) BETWEEN 1 AND 400),
  -- por que o campo ficou NULL (NULL aqui + campo NULL = o modelo não escreveu)
  manchete_descarte text CHECK (manchete_descarte IN ('numero_ausente', 'longa_demais', 'trecho_nao_encontrado')),
  impacto_descarte  text CHECK (impacto_descarte IN ('numero_ausente', 'longa_demais', 'trecho_nao_encontrado')),
  ia_chamada_id     bigint REFERENCES nucleo.ia_chamada (id),
  prompt_versao     integer,
  schema_versao     integer,
  modelo            text,
  adaptador         text NOT NULL,
  criado_em         timestamptz NOT NULL DEFAULT now(),
  CHECK (manchete IS NULL OR manchete_descarte IS NULL),
  CHECK (impacto IS NULL OR impacto_descarte IS NULL)
);
CREATE INDEX manchete_ia_item_idx ON relevancia.manchete_ia (item_id, classificacao_id, criado_em DESC);
SELECT nucleo.tornar_imutavel('relevancia.manchete_ia');

GRANT SELECT, INSERT ON relevancia.manchete_ia TO painel_app;
GRANT USAGE, SELECT ON SEQUENCE relevancia.manchete_ia_id_seq TO painel_app;
