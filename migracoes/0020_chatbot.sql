-- 0020 — Schema chatbot (spec 007, plano 007 §5; versão da demo de 01/12/2026). Executada como painel_migracao.
--
-- Base de conhecimento (trechos de itens OFICIAIS, tsvector + vetor), perguntas já mascaradas (D007-08), respostas e
-- trechos recuperados (D007-03: histórico guardado, imutável). Não depende da 0017, 0018 nem 0019.
--
-- Busca textual sem acento: a extensão `unaccent` não existe em todas as instalações (o PostgreSQL local dos testes e
-- da demo não a traz, e criá-la exigiria superusuário fora da imagem pgvector). O efeito é obtido por
-- `chatbot.sem_acento` (translate, IMMUTABLE), aplicada ao texto antes do `to_tsvector`, igual na indexação e na
-- consulta. Trocar por `unaccent` depois exige nova migração (as colunas geradas são recalculadas).

CREATE SCHEMA chatbot;
GRANT USAGE ON SCHEMA chatbot TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA chatbot GRANT SELECT, INSERT ON TABLES TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA chatbot GRANT USAGE, SELECT ON SEQUENCES TO painel_app;

CREATE FUNCTION chatbot.sem_acento(texto text) RETURNS text
  LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
  SELECT translate(texto, 'áàâãäéèêëíìîïóòôõöúùûüçñÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇÑºª',
                          'aaaaaeeeeiiiiooooouuuucnAAAAAEEEEIIIIOOOOOUUUUCNoa')
$$;
GRANT EXECUTE ON FUNCTION chatbot.sem_acento(text) TO painel_app;

CREATE TEXT SEARCH CONFIGURATION chatbot.painel_pt (COPY = pg_catalog.portuguese);

-- ---- geração de embeddings: modelo + fatiador; a ativa é a que casa com a configuração vigente ----------------
CREATE TABLE chatbot.geracao (
  id               bigserial PRIMARY KEY,
  modelo_embedding text NOT NULL,
  modelo_sha256    text NOT NULL CHECK (modelo_sha256 ~ '^[0-9a-f]{64}$'),
  dimensao         integer NOT NULL CHECK (dimensao = 1024),
  fatiador_versao  integer NOT NULL CHECK (fatiador_versao >= 1),
  criado_em        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (modelo_sha256, fatiador_versao)
);
SELECT nucleo.tornar_imutavel('chatbot.geracao');

-- ---- trecho: pedaço do texto extraído (norma) ou do diagnóstico aprovado ---------------------------------------
CREATE TABLE chatbot.trecho (
  id                    bigserial PRIMARY KEY,
  origem                text NOT NULL CHECK (origem IN ('norma', 'diagnostico')),
  item_id               uuid NOT NULL REFERENCES coleta.item (id),
  extracao_id           bigint REFERENCES classificacao.extracao (id),
  documento_versao_id   bigint REFERENCES coleta.documento_versao (id),
  diagnostico_versao_id uuid,  -- sem FK: o contrato da 006 (diagnóstico aprovado vigente) ainda não está estável
  pagina                integer CHECK (pagina >= 1),
  ordem                 integer NOT NULL CHECK (ordem >= 0),
  rotulo                text,
  texto                 text NOT NULL CHECK (length(btrim(texto)) > 0),
  texto_sha256          text NOT NULL CHECK (texto_sha256 ~ '^[0-9a-f]{64}$'),
  tokens_aprox          integer NOT NULL CHECK (tokens_aprox >= 1),
  fatiador_versao       integer NOT NULL CHECK (fatiador_versao >= 1),
  tsv                   tsvector GENERATED ALWAYS AS (to_tsvector('chatbot.painel_pt', chatbot.sem_acento(texto))) STORED,
  criado_em             timestamptz NOT NULL DEFAULT now(),
  CHECK (origem <> 'norma' OR extracao_id IS NOT NULL),
  CHECK (origem <> 'diagnostico' OR diagnostico_versao_id IS NOT NULL),
  UNIQUE (extracao_id, fatiador_versao, ordem),
  UNIQUE (diagnostico_versao_id, fatiador_versao, ordem)
);
CREATE INDEX trecho_tsv ON chatbot.trecho USING gin (tsv);
CREATE INDEX trecho_item ON chatbot.trecho (item_id);
SELECT nucleo.tornar_imutavel('chatbot.trecho');

-- Princípio 1 (defesa em profundidade; o indexador já recusa): trecho de norma só de item oficial.
CREATE FUNCTION chatbot.exigir_item_oficial() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p text;
BEGIN
  IF NEW.origem = 'norma' THEN
    SELECT papel INTO p FROM coleta.item WHERE id = NEW.item_id;
    IF p IS DISTINCT FROM 'oficial' THEN
      RAISE EXCEPTION 'Item % não é de fonte oficial; não entra na base do chatbot (Princípio 1)', NEW.item_id
        USING ERRCODE = 'P0002';
    END IF;
  END IF;
  RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION chatbot.exigir_item_oficial() FROM PUBLIC;
CREATE TRIGGER trecho_item_oficial BEFORE INSERT ON chatbot.trecho
  FOR EACH ROW EXECUTE FUNCTION chatbot.exigir_item_oficial();

-- ---- vetor: embedding do trecho numa geração ----------------------------------------------------------------
CREATE TABLE chatbot.vetor (
  trecho_id  bigint NOT NULL REFERENCES chatbot.trecho (id),
  geracao_id bigint NOT NULL REFERENCES chatbot.geracao (id),
  embedding  vector(1024) NOT NULL,
  criado_em  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (trecho_id, geracao_id)
);
CREATE INDEX vetor_hnsw ON chatbot.vetor USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
SELECT nucleo.tornar_imutavel('chatbot.vetor');

-- ---- pergunta: só o texto JÁ MASCARADO (D007-08); sem e-mail nem identificador de login --------------------------
CREATE TABLE chatbot.pergunta (
  id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  origem    text NOT NULL CHECK (origem IN ('web', 'semente')),
  sessao_id uuid,
  ator_id   text NOT NULL CHECK (length(btrim(ator_id)) > 0),
  ator_nome text NOT NULL CHECK (length(btrim(ator_nome)) > 0),
  perfil    text NOT NULL CHECK (perfil IN ('administradora', 'leitura')),
  texto     text NOT NULL CHECK (length(btrim(texto)) > 0 AND length(texto) <= 1000),
  mascaras  jsonb NOT NULL DEFAULT '{}',
  criado_em timestamptz NOT NULL DEFAULT now(),
  CHECK (origem <> 'web' OR sessao_id IS NOT NULL)
);
CREATE INDEX pergunta_criado_idx ON chatbot.pergunta (criado_em DESC);
SELECT nucleo.tornar_imutavel('chatbot.pergunta');

CREATE TABLE chatbot.resposta (
  pergunta_id         uuid PRIMARY KEY REFERENCES chatbot.pergunta (id),
  resultado           text NOT NULL CHECK (resultado IN ('respondida', 'sem_base_limiar', 'sem_base_oficial',
                                                         'substituida_citacao', 'substituida_calculo',
                                                         'sem_base_modelo', 'tabela_svrs', 'erro')),
  pedido_calculo      boolean NOT NULL,
  mensagens_fixas     jsonb NOT NULL DEFAULT '[]',
  frases              jsonb NOT NULL DEFAULT '[]',  -- validadas: [{texto, citacoes[]}]
  sinais              jsonb NOT NULL DEFAULT '[]',  -- D007-02: nunca citação
  link_svrs           text,
  motivo_substituicao text,
  ia_chamada_id       bigint REFERENCES nucleo.ia_chamada (id),
  geracao_id          bigint REFERENCES chatbot.geracao (id),
  adaptador           text,
  modelo              text,
  prompt_versao       integer,
  schema_versao       integer,
  config_sha256       text NOT NULL CHECK (config_sha256 ~ '^[0-9a-f]{64}$'),
  total_ms            integer NOT NULL CHECK (total_ms >= 0),
  criado_em           timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('chatbot.resposta');

CREATE TABLE chatbot.recuperado (
  pergunta_id      uuid NOT NULL REFERENCES chatbot.resposta (pergunta_id),
  posicao          integer NOT NULL CHECK (posicao >= 1),
  trecho_id        bigint NOT NULL REFERENCES chatbot.trecho (id),
  cobertura        real NOT NULL,
  similaridade     real,
  rank_vetor       integer,
  rank_texto       integer,
  rrf              double precision NOT NULL,
  acima_limiar     boolean NOT NULL,
  numero_no_prompt integer,
  citado           boolean NOT NULL DEFAULT false,
  PRIMARY KEY (pergunta_id, posicao)
);
SELECT nucleo.tornar_imutavel('chatbot.recuperado');

-- ---- visões ------------------------------------------------------------------------------------------------
-- Só trechos de norma de itens oficiais são buscáveis (Princípio 1; CA007-04). Diagnósticos aprovados entram quando o
-- contrato da 006 estiver estável (nova migração).
CREATE VIEW chatbot.trecho_buscavel AS
SELECT t.id, t.origem, t.item_id, t.extracao_id, t.documento_versao_id, t.pagina, t.ordem, t.rotulo, t.texto,
       t.texto_sha256, t.tsv, i.titulo, o.fonte_nome, o.capturado_em, '/itens/' || t.item_id::text AS url
  FROM chatbot.trecho t
  JOIN coleta.item i ON i.id = t.item_id AND i.papel = 'oficial'
  LEFT JOIN LATERAL (
    SELECT fv.nome AS fonte_nome, oc.capturado_em
      FROM coleta.ocorrencia oc JOIN coleta.fonte_versao fv ON fv.id = oc.fonte_versao_id
     WHERE oc.item_id = t.item_id
     ORDER BY oc.capturado_em DESC, oc.id DESC
     LIMIT 1) o ON true
 WHERE t.origem = 'norma';

-- Histórico (D007-03): uma linha por pergunta, com o resultado e o número de citações.
CREATE VIEW chatbot.historico AS
SELECT p.id, p.criado_em, p.origem, p.ator_nome, p.perfil, p.texto AS pergunta, r.resultado,
       (SELECT count(*) FROM chatbot.recuperado x WHERE x.pergunta_id = p.id AND x.citado)::integer AS n_citacoes
  FROM chatbot.pergunta p
  LEFT JOIN chatbot.resposta r ON r.pergunta_id = p.id;

GRANT SELECT ON ALL TABLES IN SCHEMA chatbot TO painel_app;

-- O ALTER DEFAULT PRIVILEGES deu INSERT também às visões; as simples são atualizáveis (como na 0012 e na 0016).
DO $$
DECLARE v record;
BEGIN
  FOR v IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'chatbot' AND c.relkind IN ('v', 'm') LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON chatbot.%I FROM painel_app', v.relname);
  END LOOP;
END $$;
