-- 0015 — Schema relevancia (spec 004, plano 004 §5 + decisões de 30/11/2026). Executada como painel_migracao.
--
-- Avaliação imutável e numerada por item (mesmo desenho da classificacao da 002): corrigir = versão N+1.
-- A Sugestão da IA (D004-13) fica em tabela própria e nunca altera relevância nem ordem.

CREATE SCHEMA relevancia;
GRANT USAGE ON SCHEMA relevancia TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA relevancia GRANT SELECT, INSERT ON TABLES TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA relevancia GRANT USAGE, SELECT ON SEQUENCES TO painel_app;

-- ---- avaliação versionada --------------------------------------------------------------------
CREATE TABLE relevancia.avaliacao (
  id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_id              uuid NOT NULL REFERENCES coleta.item (id),
  numero               integer NOT NULL CHECK (numero >= 1),
  anterior_id          uuid REFERENCES relevancia.avaliacao (id),
  papel                text NOT NULL CHECK (papel IN ('oficial', 'complementar')),
  linha_de_base        boolean NOT NULL DEFAULT false,
  -- origem: quem decidiu esta versão; camada: de onde veio a relevância de base
  origem               text NOT NULL CHECK (origem IN ('regra', 'ia', 'humano')),
  gatilho              text NOT NULL CHECK (gatilho IN ('classificacao', 'diff', 'reavaliacao_diaria', 'reclassificacao',
                                                        'reprocessamento')),
  camada               text NOT NULL CHECK (camada IN ('1', '2', 'humano')),
  relevancia_camada    text NOT NULL CHECK (relevancia_camada IN ('alta', 'media', 'baixa', 'nao_se_aplica')),
  relevancia_final     text NOT NULL CHECK (relevancia_final IN ('alta', 'media', 'baixa', 'nao_se_aplica')),
  motivo_principal     text NOT NULL,
  justificativa        text,  -- texto da camada 2 ou da pessoa
  -- datas (D004-04/09/10/14): vigência (produção para NT), a futura mais próxima; contagem a partir da avaliação
  data_referencia      date,
  tipo_data_referencia text CHECK (tipo_data_referencia IN ('vigencia', 'producao')),
  trecho_data          text,
  pagina_data          integer,
  dias_ate_data        integer,
  data_avaliacao       date NOT NULL,  -- "hoje" em São Paulo no momento da avaliação
  estrutural           boolean NOT NULL DEFAULT false,  -- alteração estrutural (camada 2 validada ou diff)
  -- vínculos
  classificacao_id     uuid NOT NULL REFERENCES classificacao.classificacao (id),
  extracao_id          bigint REFERENCES classificacao.extracao (id),
  diff_nt_id           bigint REFERENCES classificacao.diff_nt (id),
  diff_tabela_id       bigint REFERENCES classificacao.diff_tabela (id),
  camada2_origem_id    uuid REFERENCES relevancia.avaliacao (id),  -- avaliação cuja camada 2 foi reaproveitada
  ia_chamada_id        bigint REFERENCES nucleo.ia_chamada (id),
  -- versões
  prompt_versao        integer,
  schema_versao        integer,
  modelo               text,
  adaptador            text,
  regras_versao        text NOT NULL,
  perfil_versao        text,
  -- autoria
  ator                 text NOT NULL CHECK (length(btrim(ator)) > 0),
  criado_em            timestamptz NOT NULL DEFAULT now(),
  UNIQUE (item_id, numero),
  CHECK ((numero = 1) = (anterior_id IS NULL)),
  CHECK (origem <> 'humano' OR coalesce(length(btrim(justificativa)), 0) > 0),
  CHECK (origem <> 'humano' OR camada = 'humano'),
  CHECK ((data_referencia IS NULL) = (tipo_data_referencia IS NULL)),
  -- elevação nunca rebaixa; só a pessoa rebaixa (D004-11)
  CHECK (origem = 'humano'
         OR array_position(ARRAY['nao_se_aplica', 'baixa', 'media', 'alta'], relevancia_final)
            >= array_position(ARRAY['nao_se_aplica', 'baixa', 'media', 'alta'], relevancia_camada)),
  -- item `nao_se_aplica` nunca sobe sozinho (D004-08): a regra de prazo só sinaliza
  CHECK (relevancia_camada <> 'nao_se_aplica' OR camada = 'humano' OR relevancia_final = 'nao_se_aplica')
);
CREATE INDEX avaliacao_data_idx ON relevancia.avaliacao (data_referencia) WHERE data_referencia IS NOT NULL;
SELECT nucleo.tornar_imutavel('relevancia.avaliacao');

CREATE TABLE relevancia.motivo (
  id           bigserial PRIMARY KEY,
  avaliacao_id uuid NOT NULL REFERENCES relevancia.avaliacao (id),
  ordem        integer NOT NULL CHECK (ordem >= 1),
  codigo       text NOT NULL CHECK (codigo IN ('trilha_zona_franca', 'exclusao', 'sem_termos_da_reforma', 'camada2',
                                               'vigencia_proxima', 'alteracao_vigencia_90d', 'vigencia_365d',
                                               'reclassificacao_humana', 'reforco_zona_franca')),
  detalhe      text,  -- ex.: combustiveis, fonte:suframa-resolucoes-cas, 20 dias
  regra        text NOT NULL,  -- nome da regra + versão
  termo        text,
  trecho       text,
  pagina       integer,
  data         date,
  UNIQUE (avaliacao_id, ordem)
);
SELECT nucleo.tornar_imutavel('relevancia.motivo');

CREATE TABLE relevancia.trecho_ia (
  id           bigserial PRIMARY KEY,
  avaliacao_id uuid NOT NULL REFERENCES relevancia.avaliacao (id),
  tipo         text NOT NULL CHECK (tipo IN ('justificativa', 'tema', 'alteracao')),
  valor        text,  -- código do tema ou tipo da alteração
  trecho       text NOT NULL CHECK (length(btrim(trecho)) > 0),
  pagina       integer
);
CREATE INDEX trecho_ia_avaliacao_idx ON relevancia.trecho_ia (avaliacao_id);
SELECT nucleo.tornar_imutavel('relevancia.trecho_ia');

CREATE TABLE relevancia.descarte_ia (
  id            bigserial PRIMARY KEY,
  ia_chamada_id bigint REFERENCES nucleo.ia_chamada (id),
  item_id       uuid NOT NULL REFERENCES coleta.item (id),
  campo         text NOT NULL CHECK (campo IN ('trechos', 'temas', 'alteracoes')),
  valor         text,
  trecho        text,
  motivo        text NOT NULL CHECK (motivo IN ('trecho_nao_encontrado', 'tema_inexistente',
                                                'alteracao_resolvida_por_regra')),
  criado_em     timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('relevancia.descarte_ia');

-- ---- sinalização de prazo (só na tela; nunca vira evento, CA004-16) -------------------------
CREATE TABLE relevancia.sinalizacao (
  avaliacao_id        uuid PRIMARY KEY REFERENCES relevancia.avaliacao (id),
  regra               text NOT NULL CHECK (regra IN ('RN22', 'RN10_90d')),
  relevancia_indicada text NOT NULL CHECK (relevancia_indicada = 'alta'),
  data_referencia     date NOT NULL,
  tipo_data           text NOT NULL CHECK (tipo_data IN ('vigencia', 'producao')),
  trecho_data         text,
  pagina              integer,
  dias                integer NOT NULL CHECK (dias >= 0),
  motivo_descarte     text NOT NULL  -- ex.: exclusao:combustiveis
);
SELECT nucleo.tornar_imutavel('relevancia.sinalizacao');

CREATE TABLE relevancia.decisao_sinalizacao (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_id           uuid NOT NULL REFERENCES coleta.item (id),
  avaliacao_id      uuid NOT NULL REFERENCES relevancia.sinalizacao (avaliacao_id),
  data_referencia   date NOT NULL,
  decisao           text NOT NULL CHECK (decisao IN ('confirmar_descarte', 'reclassificar')),
  nova_avaliacao_id uuid REFERENCES relevancia.avaliacao (id),
  ator              text NOT NULL CHECK (length(btrim(ator)) > 0),
  justificativa     text NOT NULL CHECK (length(btrim(justificativa)) > 0),
  criado_em         timestamptz NOT NULL DEFAULT now(),
  CHECK ((decisao = 'reclassificar') = (nova_avaliacao_id IS NOT NULL))
);
CREATE INDEX decisao_sinalizacao_item_idx ON relevancia.decisao_sinalizacao (item_id, data_referencia);
SELECT nucleo.tornar_imutavel('relevancia.decisao_sinalizacao');

-- ---- Sugestão da IA (D004-13): recomendação, nunca regra ------------------------------------
CREATE TABLE relevancia.sugestao_ia (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_id       uuid NOT NULL REFERENCES coleta.item (id),
  avaliacao_id  uuid NOT NULL REFERENCES relevancia.avaliacao (id),
  resultado     text NOT NULL CHECK (resultado IN ('ok', 'falha')),
  atencao       text CHECK (atencao IN ('prioritaria', 'normal')),
  justificativa text,
  trechos       text[] NOT NULL DEFAULT '{}',
  ia_chamada_id bigint REFERENCES nucleo.ia_chamada (id),
  prompt_versao integer,
  schema_versao integer,
  modelo        text,
  adaptador     text NOT NULL,
  criado_em     timestamptz NOT NULL DEFAULT now(),
  CHECK ((resultado = 'ok') = (atencao IS NOT NULL)),
  CHECK (resultado <> 'ok' OR (coalesce(length(btrim(justificativa)), 0) > 0 AND cardinality(trechos) >= 1))
);
CREATE INDEX sugestao_ia_item_idx ON relevancia.sugestao_ia (item_id, criado_em DESC);
SELECT nucleo.tornar_imutavel('relevancia.sugestao_ia');

-- ---- visões (contrato de leitura para as telas, 005, 008 e 009) -----------------------------
CREATE VIEW relevancia.vigente AS
SELECT DISTINCT ON (item_id) * FROM relevancia.avaliacao ORDER BY item_id, numero DESC;

-- Descarte confirmado não volta enquanto a data não mudar (CA004-18).
CREATE VIEW relevancia.sinalizacao_pendente AS
SELECT s.*, v.item_id
  FROM relevancia.vigente v JOIN relevancia.sinalizacao s ON s.avaliacao_id = v.id
 WHERE NOT EXISTS (SELECT 1 FROM relevancia.decisao_sinalizacao d
                    WHERE d.item_id = v.item_id AND d.data_referencia = s.data_referencia
                      AND d.decisao = 'confirmar_descarte');

-- D004-02: só `nao_se_aplica` (a `baixa` fica recolhida no feed).
CREATE VIEW relevancia.descartados AS
SELECT v.id AS avaliacao_id, v.item_id, v.numero, v.camada, v.origem, v.gatilho, v.motivo_principal,
       v.justificativa, v.data_referencia, v.tipo_data_referencia, v.linha_de_base, v.criado_em AS avaliado_em,
       v.data_avaliacao, i.titulo, i.papel, i.trilha, i.publicado_em, o.fonte_codigo, o.url AS url_fonte,
       fv.nome AS fonte_nome,
       m.detalhe AS motivo_detalhe, m.regra AS motivo_regra, m.termo AS motivo_termo, m.trecho AS motivo_trecho,
       m.pagina AS motivo_pagina,
       (sp.avaliacao_id IS NOT NULL) AS sinalizado,
       sp.regra AS sinalizacao_regra, sp.relevancia_indicada, sp.data_referencia AS sinalizacao_data,
       sp.tipo_data AS sinalizacao_tipo_data, sp.trecho_data AS sinalizacao_trecho, sp.pagina AS sinalizacao_pagina,
       sp.dias AS sinalizacao_dias, sp.motivo_descarte
  FROM relevancia.vigente v
  JOIN coleta.item i ON i.id = v.item_id
  LEFT JOIN LATERAL (SELECT fonte_codigo, url FROM coleta.ocorrencia WHERE item_id = i.id ORDER BY id LIMIT 1) o ON true
  LEFT JOIN coleta.fonte_vigente fv ON fv.fonte_codigo = o.fonte_codigo
  LEFT JOIN LATERAL (SELECT detalhe, regra, termo, trecho, pagina FROM relevancia.motivo
                      WHERE avaliacao_id = v.id AND codigo = v.motivo_principal ORDER BY ordem LIMIT 1) m ON true
  LEFT JOIN relevancia.sinalizacao_pendente sp ON sp.avaliacao_id = v.id
 WHERE v.relevancia_final = 'nao_se_aplica';

CREATE VIEW relevancia.sugestao_vigente AS
SELECT DISTINCT ON (item_id) * FROM relevancia.sugestao_ia ORDER BY item_id, criado_em DESC, id DESC;

-- Feed: marcas calculadas na leitura com o "hoje" de São Paulo (D004-04, D004-11). A ordem é do código.
CREATE VIEW relevancia.feed AS
WITH hoje AS (SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date AS d)
SELECT v.id AS avaliacao_id, v.item_id, v.numero, i.titulo, i.papel, i.natureza, i.trilha, i.publicado_em,
       i.linha_de_base, o.fonte_codigo, o.url AS url_fonte, fv.nome AS fonte_nome,
       v.relevancia_final AS relevancia, v.relevancia_camada, v.camada, v.origem, v.gatilho, v.motivo_principal,
       m.detalhe AS motivo_detalhe, m.termo AS motivo_termo, v.justificativa,
       v.data_referencia, v.tipo_data_referencia AS tipo_data, v.trecho_data, v.estrutural,
       v.data_referencia - h.d AS dias_ate_data,
       c.tipo AS tipo_item, c.temas, c.tributos,
       ARRAY(SELECT x.codigo FROM relevancia.motivo x WHERE x.avaliacao_id = v.id ORDER BY x.ordem) AS motivos,
       (v.data_referencia < h.d
        AND EXISTS (SELECT 1 FROM relevancia.motivo x
                     WHERE x.avaliacao_id = v.id
                       AND x.codigo IN ('vigencia_proxima', 'alteracao_vigencia_90d', 'vigencia_365d'))) AS prazo_vencido,
       (i.papel = 'complementar' AND v.motivo_principal = 'trilha_zona_franca') AS sinal_buscar_ato,
       (v.gatilho = 'reavaliacao_diaria') AS reavaliacao_diaria,
       EXISTS (SELECT 1 FROM nucleo.trabalho t
                WHERE t.tipo LIKE 'relevancia.%' AND t.estado IN ('pendente', 'em_execucao')
                  AND t.payload->>'item_id' = v.item_id::text) AS em_avaliacao,
       v.criado_em AS avaliado_em
  FROM relevancia.vigente v
  JOIN coleta.item i ON i.id = v.item_id
  JOIN classificacao.classificacao c ON c.id = v.classificacao_id
 CROSS JOIN hoje h
  LEFT JOIN LATERAL (SELECT fonte_codigo, url FROM coleta.ocorrencia WHERE item_id = i.id ORDER BY id LIMIT 1) o ON true
  LEFT JOIN coleta.fonte_vigente fv ON fv.fonte_codigo = o.fonte_codigo
  LEFT JOIN LATERAL (SELECT detalhe, termo FROM relevancia.motivo
                      WHERE avaliacao_id = v.id AND codigo = v.motivo_principal ORDER BY ordem LIMIT 1) m ON true;

GRANT SELECT ON ALL TABLES IN SCHEMA relevancia TO painel_app;

-- O ALTER DEFAULT PRIVILEGES acima deu INSERT também às views; as simples são atualizáveis e gravariam na
-- tabela de baixo com os privilégios do dono (mesma correção da 0012).
DO $$
DECLARE v record;
BEGIN
  FOR v IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'relevancia' AND c.relkind IN ('v', 'm') LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON relevancia.%I FROM painel_app', v.relname);
  END LOOP;
END $$;
