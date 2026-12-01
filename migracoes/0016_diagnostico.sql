-- 0016 — Schema diagnostico (spec 005, plano 005 §5, contrato do plano 006 §6.1; decisões de 30/11/2026).
-- Executada como painel_migracao. Todas as tabelas são imutáveis: corrigir = nova versão (Princípio 7).
-- Não depende da 0015 (relevância): a relevância que originou o pedido é copiada para `pedido.relevancia`.

CREATE SCHEMA diagnostico;
GRANT USAGE ON SCHEMA diagnostico TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA diagnostico GRANT SELECT, INSERT ON TABLES TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA diagnostico GRANT USAGE, SELECT ON SEQUENCES TO painel_app;

-- ---- pedido: um por (item, versão do documento) ou por solicitação humana; carrega o SLA (ADR-49) ------
CREATE TABLE diagnostico.pedido (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_id             uuid NOT NULL REFERENCES coleta.item (id),
  documento_versao_id bigint REFERENCES coleta.documento_versao (id),
  avaliacao_id        text,  -- id da avaliação da 004; sem FK enquanto a 0015 não estiver estável
  relevancia          text NOT NULL CHECK (relevancia IN ('media', 'alta')),
  motivo              text NOT NULL CHECK (motivo IN ('relevancia', 'reclassificacao', 'novo_pedido',
                                                      'linha_de_base_sob_demanda')),
  referencia_sla_em   timestamptz NOT NULL,
  limite_sla_em       timestamptz NOT NULL,
  solicitado_por      text,
  justificativa       text,
  chave_trabalho      text NOT NULL UNIQUE,
  linha_de_base       boolean NOT NULL DEFAULT false,
  criado_em           timestamptz NOT NULL DEFAULT now(),
  CHECK (limite_sla_em > referencia_sla_em),
  CHECK (solicitado_por IS NULL OR length(btrim(coalesce(justificativa, ''))) > 0)
);
CREATE INDEX pedido_item_idx ON diagnostico.pedido (item_id, criado_em DESC);
SELECT nucleo.tornar_imutavel('diagnostico.pedido');

-- DIA-01 / Princípio 1: complementar nunca gera pedido nem serve de fundamento (defesa em profundidade;
-- o serviço já recusa antes).
CREATE FUNCTION diagnostico.exigir_item_oficial() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p text;
BEGIN
  SELECT papel INTO p FROM coleta.item WHERE id = NEW.item_id;
  IF p IS DISTINCT FROM 'oficial' THEN
    RAISE EXCEPTION 'Item % não é de fonte oficial; não gera diagnóstico nem fundamenta (Princípio 1)', NEW.item_id
      USING ERRCODE = 'P0002';
  END IF;
  RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION diagnostico.exigir_item_oficial() FROM PUBLIC;
CREATE TRIGGER pedido_item_oficial BEFORE INSERT ON diagnostico.pedido
  FOR EACH ROW EXECUTE FUNCTION diagnostico.exigir_item_oficial();

-- ---- diagnóstico (entidade) e versões (padrão 010 §5.4) -----------------------------------------
CREATE TABLE diagnostico.diagnostico (
  id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_id   uuid NOT NULL REFERENCES coleta.item (id),
  pedido_id uuid NOT NULL UNIQUE REFERENCES diagnostico.pedido (id),
  criado_em timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX diagnostico_item_idx ON diagnostico.diagnostico (item_id, criado_em DESC);
SELECT nucleo.tornar_imutavel('diagnostico.diagnostico');

CREATE TABLE diagnostico.diagnostico_versao (
  id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  diagnostico_id          uuid NOT NULL REFERENCES diagnostico.diagnostico (id),
  numero                  integer NOT NULL CHECK (numero >= 1),
  versao_anterior_id      uuid REFERENCES diagnostico.diagnostico_versao (id),
  origem                  text NOT NULL CHECK (origem IN ('ia', 'humano')),
  autor                   text,
  justificativa           text,
  -- registro `diagnostico_registro` v1: saída validada + campos calculados por código
  conteudo                jsonb NOT NULL,
  efeito                  text NOT NULL CHECK (efeito IN ('positivo', 'negativo', 'neutro', 'misto', 'a_avaliar')),
  nivel                   text NOT NULL CHECK (nivel IN ('alta', 'media', 'baixa')),
  urgencia                text NOT NULL CHECK (urgencia IN ('alta', 'media', 'baixa')),
  esforco                 text NOT NULL CHECK (esforco IN ('baixo', 'medio', 'alto')),
  confianca               numeric(4, 3) NOT NULL CHECK (confianca BETWEEN 0 AND 1),
  baixa_confianca         boolean NOT NULL,
  requer_juridico         boolean NOT NULL,
  requer_juridico_origem  text CHECK (requer_juridico_origem IN ('regra', 'termo', 'ia')),
  destaque_contrato       boolean NOT NULL,
  vigencia_pendente       boolean NOT NULL,
  data_referencia         date,
  rn19_aplicada           boolean NOT NULL,
  rn19_prazo_esgotado     boolean NOT NULL,
  tem_briefing            boolean NOT NULL,
  briefing_prazo_pendente boolean NOT NULL,
  prompt_versao           integer,
  schema_versao           integer,
  modelo                  text,
  adaptador               text,  -- texto livre (local, externo, fixo...); `fixo` marca a demo
  ia_chamada_id           bigint REFERENCES nucleo.ia_chamada (id),
  perfil_versao           text,
  mapa_versao             text,
  regras_versao           text NOT NULL,
  duracao_ms              integer CHECK (duracao_ms >= 0),
  tentativas              integer CHECK (tentativas >= 1),
  criado_em               timestamptz NOT NULL DEFAULT now(),
  UNIQUE (diagnostico_id, numero),
  CHECK ((numero = 1) = (versao_anterior_id IS NULL)),
  CHECK (numero <> 1 OR origem = 'ia'),
  CHECK (origem <> 'humano' OR (length(btrim(coalesce(autor, ''))) > 0
                                AND length(btrim(coalesce(justificativa, ''))) > 0)),
  CHECK (origem <> 'ia' OR ia_chamada_id IS NOT NULL),
  CHECK (requer_juridico = (requer_juridico_origem IS NOT NULL)),
  CHECK (NOT rn19_prazo_esgotado OR rn19_aplicada),
  CHECK (NOT briefing_prazo_pendente OR tem_briefing),
  -- RN13 / Princípio 2: sem fundamento não há diagnóstico (CASE evita erro de jsonb_array_length em não-array)
  CHECK (CASE WHEN jsonb_typeof(conteudo -> 'fundamento') = 'array'
              THEN jsonb_array_length(conteudo -> 'fundamento') >= 1 ELSE false END),
  CHECK (jsonb_typeof(conteudo -> 'o_que_fazer') = 'array')
);
CREATE INDEX diagnostico_versao_diag_idx ON diagnostico.diagnostico_versao (diagnostico_id, numero DESC);
SELECT nucleo.tornar_imutavel('diagnostico.diagnostico_versao');

-- ---- fundamento: só fonte oficial (Princípio 1, RF30) -------------------------------------------
CREATE TABLE diagnostico.fundamento (
  id                  bigserial PRIMARY KEY,
  versao_id           uuid NOT NULL REFERENCES diagnostico.diagnostico_versao (id),
  ordem               integer NOT NULL CHECK (ordem >= 1),
  item_id             uuid NOT NULL REFERENCES coleta.item (id),
  documento_versao_id bigint REFERENCES coleta.documento_versao (id),
  fonte_codigo        text NOT NULL REFERENCES coleta.fonte (codigo),
  papel               text NOT NULL CHECK (papel = 'oficial'),
  trecho              text NOT NULL CHECK (length(btrim(trecho)) > 0),
  pagina              integer CHECK (pagina >= 1),
  UNIQUE (versao_id, ordem)
);
SELECT nucleo.tornar_imutavel('diagnostico.fundamento');
CREATE TRIGGER fundamento_item_oficial BEFORE INSERT ON diagnostico.fundamento
  FOR EACH ROW EXECUTE FUNCTION diagnostico.exigir_item_oficial();

-- ---- divergência entre regra e IA (Princípio 2: vale a regra, a divergência fica registrada) ------
CREATE TABLE diagnostico.divergencia (
  id         bigserial PRIMARY KEY,
  versao_id  uuid NOT NULL REFERENCES diagnostico.diagnostico_versao (id),
  campo      text NOT NULL CHECK (campo IN ('requer_juridico', 'briefing', 'acao_rn19')),
  valor_ia   text,
  valor_regra text,
  regra      text NOT NULL,
  termo      text,
  criado_em  timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('diagnostico.divergencia');

-- ---- descarte: cada saída (ou parte) recusada; conta como tentativa (D005-14) ------------------------
CREATE TABLE diagnostico.descarte (
  id            bigserial PRIMARY KEY,
  pedido_id     uuid NOT NULL REFERENCES diagnostico.pedido (id),
  ia_chamada_id bigint NOT NULL REFERENCES nucleo.ia_chamada (id),
  tentativa     integer NOT NULL CHECK (tentativa >= 1),
  escopo        text NOT NULL CHECK (escopo IN ('saida', 'fundamento', 'beneficio')),
  motivo        text NOT NULL CHECK (motivo IN ('saida_invalida', 'sem_fundamento', 'trecho_inexistente',
                                                'fonte_complementar', 'item_nao_citavel', 'valor_monetario',
                                                'percentual_fora_do_fundamento', 'a_avaliar_sem_pendencia',
                                                'pendencia_sem_a_avaliar', 'beneficio_inexistente')),
  detalhe       text,  -- higienizado; nunca o texto inteiro da saída
  criado_em     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX descarte_pedido_idx ON diagnostico.descarte (pedido_id, tentativa);
SELECT nucleo.tornar_imutavel('diagnostico.descarte');

-- ---- sugestão de benefício: lida pela 003, que é dona da decisão (CA005-14, ADR-58) --------------------
CREATE TABLE diagnostico.sugestao_beneficio (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  versao_id       uuid NOT NULL REFERENCES diagnostico.diagnostico_versao (id),
  beneficio_codigo text NOT NULL REFERENCES referencia.beneficio (codigo),
  status_sugerido text NOT NULL CHECK (status_sugerido IN ('mantido', 'alterado', 'extinto', 'substituido',
                                                           'em_duvida')),
  trecho          text NOT NULL CHECK (length(btrim(trecho)) > 0),
  item_id         uuid NOT NULL REFERENCES coleta.item (id),
  criado_em       timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('diagnostico.sugestao_beneficio');

-- ---- visões (contrato de leitura para 006, 008 e web) ----------------------------------------------
-- Última versão do último diagnóstico por item. `id` é o id da versão. `demo`: alguma versão veio do
-- adaptador `fixo` (selo "demo" na tela).
CREATE VIEW diagnostico.vigente AS
SELECT DISTINCT ON (d.item_id)
  d.item_id, d.pedido_id, p.relevancia, p.linha_de_base, v.*,
  EXISTS (SELECT 1 FROM diagnostico.diagnostico_versao x
           WHERE x.diagnostico_id = d.id AND x.adaptador = 'fixo') AS demo
FROM diagnostico.diagnostico d
JOIN diagnostico.pedido p ON p.id = d.pedido_id
JOIN diagnostico.diagnostico_versao v ON v.diagnostico_id = d.id
ORDER BY d.item_id, d.criado_em DESC, v.numero DESC;

-- Uma linha por ação de `o_que_fazer` da versão vigente. `indice` começa em 0 (posição no array; a ação da
-- RN19, quando existe, é a 0 — D006-09).
CREATE VIEW diagnostico.acao_sugerida_vigente AS
SELECT v.item_id, v.diagnostico_id, v.id AS versao_id,
       (a.ordem - 1)::integer AS indice,
       a.elem ->> 'acao' AS acao,
       a.elem ->> 'area_sugerida' AS area,
       a.elem ->> 'esforco' AS esforco,
       (a.elem ->> 'prazo_sugerido_data')::date AS prazo,
       a.elem ->> 'origem' AS origem,
       coalesce((a.elem ->> 'prazo_esgotado')::boolean, false) AS prazo_esgotado
FROM diagnostico.vigente v
CROSS JOIN LATERAL jsonb_array_elements(v.conteudo -> 'o_que_fazer') WITH ORDINALITY AS a(elem, ordem);

-- Situação por pedido. A 006 redefine esta visão (CREATE OR REPLACE) para incluir as decisões dela.
CREATE VIEW diagnostico.situacao AS
SELECT p.id AS pedido_id, p.item_id, p.relevancia, p.motivo, p.criado_em, p.referencia_sla_em, p.limite_sla_em,
       d.id AS diagnostico_id,
       CASE
         WHEN d.id IS NOT NULL THEN 'gerado'
         WHEN t.estado = 'falhou' THEN 'falhou'
         WHEN t.estado = 'em_execucao' THEN 'em_execucao'
         ELSE 'na_fila'
       END AS etapa,
       CASE WHEN d.id IS NOT NULL THEN 'aguardando_revisao' END AS estado_revisao,
       (SELECT count(*) FROM diagnostico.descarte x WHERE x.pedido_id = p.id AND x.escopo = 'saida')::integer
         AS descartes
FROM diagnostico.pedido p
LEFT JOIN diagnostico.diagnostico d ON d.pedido_id = p.id
LEFT JOIN nucleo.trabalho t ON t.chave = p.chave_trabalho;

GRANT SELECT ON ALL TABLES IN SCHEMA diagnostico TO painel_app;

-- O ALTER DEFAULT PRIVILEGES deu INSERT também às visões; as simples são atualizáveis (como na 0012).
DO $$
DECLARE v record;
BEGIN
  FOR v IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'diagnostico' AND c.relkind IN ('v', 'm') LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON diagnostico.%I FROM painel_app', v.relname);
  END LOOP;
END $$;
