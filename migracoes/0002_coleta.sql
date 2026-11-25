-- 0002 — Schema coleta (spec 001, plano 001 §5). Executada como painel_migracao.

CREATE SCHEMA coleta;
GRANT USAGE ON SCHEMA coleta TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA coleta GRANT SELECT, INSERT ON TABLES TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA coleta GRANT USAGE, SELECT ON SEQUENCES TO painel_app;

-- ---- catálogo -------------------------------------------------------------------------------

CREATE TABLE coleta.fonte (
  codigo    text PRIMARY KEY CHECK (codigo ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  criada_em timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('coleta.fonte');

CREATE TABLE coleta.fonte_versao (
  id            bigserial PRIMARY KEY,
  fonte_codigo  text NOT NULL REFERENCES coleta.fonte (codigo),
  numero        integer NOT NULL CHECK (numero >= 1),
  nome          text NOT NULL,
  url           text NOT NULL CHECK (url ~ '^https?://'),
  tipo_coletor  text NOT NULL CHECK (tipo_coletor IN ('html', 'rss', 'inlabs', 'planalto_capitulos',
                                                       'calculadora_versao', 'tabela', 'api_legislativo')),
  papel         text NOT NULL CHECK (papel IN ('oficial', 'complementar')),
  trilha        text NOT NULL CHECK (trilha IN ('geral', 'zona_franca')),
  intervalo     interval,
  diaria_apos   time,  -- horário de São Paulo
  parametros    jsonb NOT NULL DEFAULT '{}',
  ativa         boolean NOT NULL,
  validada_em   date,
  origem        text NOT NULL CHECK (origem IN ('config', 'interface')),
  alterado_por  text NOT NULL,
  justificativa text NOT NULL CHECK (length(trim(justificativa)) > 0),
  criado_em     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (fonte_codigo, numero),
  CHECK (num_nonnulls(intervalo, diaria_apos) = 1),
  CHECK (intervalo IS NULL OR intervalo >= interval '5 minutes'),
  CHECK (NOT ativa OR validada_em IS NOT NULL)
);
SELECT nucleo.tornar_imutavel('coleta.fonte_versao');

CREATE VIEW coleta.fonte_vigente AS
SELECT DISTINCT ON (fonte_codigo) *
FROM coleta.fonte_versao
ORDER BY fonte_codigo, numero DESC;

-- ---- capturas -------------------------------------------------------------------------------

CREATE TABLE coleta.captura (
  id                  bigserial PRIMARY KEY,
  fonte_versao_id     bigint NOT NULL REFERENCES coleta.fonte_versao (id),
  fonte_codigo        text NOT NULL REFERENCES coleta.fonte (codigo),
  url                 text NOT NULL,
  disparo             text NOT NULL CHECK (disparo IN ('agendado', 'manual')),
  iniciada_em         timestamptz NOT NULL,
  capturada_em        timestamptz NOT NULL,
  resultado           text NOT NULL CHECK (resultado IN ('sucesso', 'sem_mudanca', 'falha')),
  tipo_falha          text CHECK (tipo_falha IN (
                        'rede', 'timeout', 'http', 'acesso_negado', 'robots', 'robots_indisponivel',
                        'seletor_ausente', 'conteudo_curto', 'feed_vazio', 'credencial_ausente',
                        'credencial_recusada', 'zip_ausente', 'zip_invalido', 'formato_invalido',
                        'tamanho_excedido', 'erro_interno')),
  detalhe             text,
  tentativas          integer NOT NULL DEFAULT 1 CHECK (tentativas >= 0),
  duracao_ms          integer NOT NULL CHECK (duracao_ms >= 0),
  hash_normalizado    text CHECK (hash_normalizado ~ '^[0-9a-f]{64}$'),
  versao_normalizacao text,
  publicado_em        timestamptz,
  itens_novos         integer NOT NULL DEFAULT 0 CHECK (itens_novos >= 0),
  conteudo_sha256     text REFERENCES nucleo.arquivo (sha256),
  linha_de_base       boolean NOT NULL DEFAULT false,
  metadados           jsonb NOT NULL DEFAULT '{}',
  CHECK ((resultado = 'falha') = (tipo_falha IS NOT NULL)),
  CHECK (resultado = 'falha' OR hash_normalizado IS NOT NULL)
);
CREATE INDEX captura_fonte_idx ON coleta.captura (fonte_codigo, id DESC);
CREATE INDEX captura_tempo_idx ON coleta.captura (capturada_em);
SELECT nucleo.tornar_imutavel('coleta.captura');

-- ---- itens e ocorrências --------------------------------------------------------------------

CREATE TABLE coleta.item (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  papel          text NOT NULL CHECK (papel IN ('oficial', 'complementar')),
  natureza       text NOT NULL CHECK (natureza IN ('documento', 'manchete', 'proposicao',
                                                   'alteracao_capitulo', 'versao_calculadora')),
  trilha         text NOT NULL CHECK (trilha IN ('geral', 'zona_franca')),
  chave_canonica text,
  chave_referida text,
  titulo         text NOT NULL,
  publicado_em   timestamptz,
  linha_de_base  boolean NOT NULL DEFAULT false,
  captura_id     bigint NOT NULL REFERENCES coleta.captura (id) DEFERRABLE INITIALLY DEFERRED,
  criado_em      timestamptz NOT NULL DEFAULT now(),
  -- Princípio 1: complementar só guarda manchete ou proposição; oficial nunca é manchete.
  CHECK ((papel = 'complementar') = (natureza IN ('manchete', 'proposicao')))
);
CREATE UNIQUE INDEX item_oficial_chave ON coleta.item (chave_canonica)
  WHERE papel = 'oficial' AND chave_canonica IS NOT NULL;
CREATE UNIQUE INDEX item_proposicao_chave ON coleta.item (chave_canonica)
  WHERE natureza = 'proposicao';
CREATE INDEX item_referida_idx ON coleta.item (chave_referida) WHERE chave_referida IS NOT NULL;
SELECT nucleo.tornar_imutavel('coleta.item');

-- O papel do item é o papel da fonte que o criou (nenhum código infere papel).
-- Gatilhos e FKs para captura são adiados ao COMMIT: a captura é gravada no fim da transação.
CREATE FUNCTION coleta.conferir_papel_item() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE papel_fonte text;
BEGIN
  SELECT fv.papel INTO papel_fonte
  FROM coleta.captura c JOIN coleta.fonte_versao fv ON fv.id = c.fonte_versao_id
  WHERE c.id = NEW.captura_id;
  IF papel_fonte IS DISTINCT FROM NEW.papel THEN
    RAISE EXCEPTION 'Item com papel % não pode nascer de fonte com papel %', NEW.papel, papel_fonte
      USING ERRCODE = 'P0001';
  END IF;
  RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER conferir_papel AFTER INSERT ON coleta.item
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION coleta.conferir_papel_item();

CREATE TABLE coleta.ocorrencia (
  id              bigserial PRIMARY KEY,
  item_id         uuid NOT NULL REFERENCES coleta.item (id),
  fonte_versao_id bigint NOT NULL REFERENCES coleta.fonte_versao (id),
  fonte_codigo    text NOT NULL REFERENCES coleta.fonte (codigo),
  captura_id      bigint NOT NULL REFERENCES coleta.captura (id) DEFERRABLE INITIALLY DEFERRED,
  url             text NOT NULL,
  titulo_na_fonte text NOT NULL,
  publicado_em    timestamptz,
  capturado_em    timestamptz NOT NULL,
  metadados       jsonb NOT NULL DEFAULT '{}',
  UNIQUE (fonte_codigo, url)
);
CREATE INDEX ocorrencia_item_idx ON coleta.ocorrencia (item_id);
SELECT nucleo.tornar_imutavel('coleta.ocorrencia');

-- Ocorrência só entre item e fonte de mesmo papel (complementar se liga a oficial por vínculo).
CREATE FUNCTION coleta.conferir_papel_ocorrencia() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE papel_fonte text; papel_item text;
BEGIN
  SELECT papel INTO papel_fonte FROM coleta.fonte_versao WHERE id = NEW.fonte_versao_id;
  SELECT papel INTO papel_item FROM coleta.item WHERE id = NEW.item_id;
  IF papel_fonte IS DISTINCT FROM papel_item THEN
    RAISE EXCEPTION 'Ocorrência de fonte % não pode entrar em item %', papel_fonte, papel_item
      USING ERRCODE = 'P0001';
  END IF;
  RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER conferir_papel AFTER INSERT ON coleta.ocorrencia
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION coleta.conferir_papel_ocorrencia();

-- ---- documentos e versões -------------------------------------------------------------------

CREATE TABLE coleta.documento (
  id        bigserial PRIMARY KEY,
  url       text NOT NULL UNIQUE,
  item_id   uuid NOT NULL REFERENCES coleta.item (id),
  criado_em timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('coleta.documento');

CREATE TABLE coleta.documento_versao (
  id           bigserial PRIMARY KEY,
  documento_id bigint NOT NULL REFERENCES coleta.documento (id),
  numero       integer NOT NULL CHECK (numero >= 1),
  sha256       text NOT NULL REFERENCES nucleo.arquivo (sha256),
  captura_id   bigint NOT NULL REFERENCES coleta.captura (id) DEFERRABLE INITIALLY DEFERRED,
  capturado_em timestamptz NOT NULL,
  metadados    jsonb NOT NULL DEFAULT '{}',
  UNIQUE (documento_id, numero)
);
SELECT nucleo.tornar_imutavel('coleta.documento_versao');

CREATE TABLE coleta.documento_verificacao (
  documento_id  bigint PRIMARY KEY REFERENCES coleta.documento (id),
  verificado_em timestamptz NOT NULL,
  etag          text,
  last_modified text
);
COMMENT ON TABLE coleta.documento_verificacao IS
  'MUTÁVEL: estado da revalidação de anexos (GET condicional ou diária); não é registro normativo.';
GRANT UPDATE ON coleta.documento_verificacao TO painel_app;

CREATE TABLE coleta.capitulo_versao (
  id                  bigserial PRIMARY KEY,
  documento_versao_id bigint NOT NULL REFERENCES coleta.documento_versao (id),
  ordem               integer NOT NULL,
  rotulo              text NOT NULL,
  titulo              text NOT NULL,
  hash_normalizado    text NOT NULL CHECK (hash_normalizado ~ '^[0-9a-f]{64}$'),
  texto_sha256        text NOT NULL REFERENCES nucleo.arquivo (sha256),
  trilha              text NOT NULL CHECK (trilha IN ('geral', 'zona_franca')),
  UNIQUE (documento_versao_id, ordem)
);
SELECT nucleo.tornar_imutavel('coleta.capitulo_versao');

CREATE TABLE coleta.item_capitulo (
  item_id              uuid PRIMARY KEY REFERENCES coleta.item (id),
  capitulo_anterior_id bigint REFERENCES coleta.capitulo_versao (id),
  capitulo_novo_id     bigint REFERENCES coleta.capitulo_versao (id),
  CHECK (num_nonnulls(capitulo_anterior_id, capitulo_novo_id) >= 1)
);
SELECT nucleo.tornar_imutavel('coleta.item_capitulo');

-- ---- legislativo ----------------------------------------------------------------------------

CREATE TABLE coleta.evento_tramitacao (
  id            bigserial PRIMARY KEY,
  item_id       uuid NOT NULL REFERENCES coleta.item (id),
  ocorrencia_id bigint NOT NULL REFERENCES coleta.ocorrencia (id),
  id_externo    text NOT NULL,
  ocorrido_em   timestamptz NOT NULL,
  situacao      text,
  descricao     text NOT NULL,
  relevante     boolean NOT NULL,
  regra_versao  text NOT NULL,
  captura_id    bigint NOT NULL REFERENCES coleta.captura (id) DEFERRABLE INITIALLY DEFERRED,
  UNIQUE (ocorrencia_id, id_externo)
);
CREATE INDEX evento_tramitacao_item_idx ON coleta.evento_tramitacao (item_id, ocorrido_em);
SELECT nucleo.tornar_imutavel('coleta.evento_tramitacao');

-- Norma gerada informada depois (sanção): o item é imutável, então a referência entra aqui.
CREATE TABLE coleta.referencia_proposicao (
  item_id        uuid NOT NULL REFERENCES coleta.item (id),
  chave_referida text NOT NULL,
  captura_id     bigint NOT NULL REFERENCES coleta.captura (id) DEFERRABLE INITIALLY DEFERRED,
  criado_em      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (item_id, chave_referida)
);
CREATE INDEX referencia_proposicao_chave_idx ON coleta.referencia_proposicao (chave_referida);
SELECT nucleo.tornar_imutavel('coleta.referencia_proposicao');

CREATE TABLE coleta.vinculo (
  id              bigserial PRIMARY KEY,
  item_origem_id  uuid NOT NULL REFERENCES coleta.item (id),
  item_destino_id uuid NOT NULL REFERENCES coleta.item (id),
  motivo          text NOT NULL CHECK (motivo IN ('mesma_chave', 'sancao', 'correspondencia_casa')),
  captura_id      bigint NOT NULL REFERENCES coleta.captura (id) DEFERRABLE INITIALLY DEFERRED,
  criado_em       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (item_origem_id, item_destino_id),
  CHECK (item_origem_id <> item_destino_id)
);
SELECT nucleo.tornar_imutavel('coleta.vinculo');

-- ---- ritmo por domínio (ADR-09) -------------------------------------------------------------

CREATE TABLE coleta.dominio_ritmo (
  dominio           text PRIMARY KEY,
  proxima_liberacao timestamptz NOT NULL
);
COMMENT ON TABLE coleta.dominio_ritmo IS 'MUTÁVEL: reserva de vez por domínio (1 requisição a cada 2 s).';
GRANT UPDATE ON coleta.dominio_ritmo TO painel_app;

-- ---- saúde, atualização e métricas (contrato de leitura da 008 e da 009) --------------------

-- Limite da vigilância por fonte (suposição D001-16): max(24 h, frequência) + 1 h.
CREATE FUNCTION coleta.limiar_vigilancia(p_intervalo interval) RETURNS interval
LANGUAGE sql IMMUTABLE AS $$
  SELECT greatest(interval '24 hours', coalesce(p_intervalo, interval '24 hours')) + interval '1 hour'
$$;

CREATE FUNCTION coleta.saude_em(p_agora timestamptz)
RETURNS TABLE (
  codigo text, nome text, papel text, trilha text, tipo_coletor text, ativa boolean,
  ativada_em timestamptz, ultimo_sucesso_em timestamptz, ultima_captura_em timestamptz,
  estado text, tipo_falha_atual text, falhas_consecutivas integer, limiar_vigilancia interval,
  limiar_estourado boolean
) LANGUAGE sql STABLE AS $$
  WITH fv AS (SELECT * FROM coleta.fonte_vigente),
  ativacao AS (
    -- início da sequência atual de versões ativas
    SELECT v.fonte_codigo, min(v.criado_em) AS ativada_em
    FROM coleta.fonte_versao v
    WHERE v.ativa AND v.numero > coalesce((SELECT max(x.numero) FROM coleta.fonte_versao x
                                           WHERE x.fonte_codigo = v.fonte_codigo AND NOT x.ativa), 0)
    GROUP BY v.fonte_codigo
  ),
  sucesso AS (
    SELECT fonte_codigo, max(capturada_em) AS ultimo_sucesso_em, max(id) AS ultimo_sucesso_id
    FROM coleta.captura WHERE resultado IN ('sucesso', 'sem_mudanca') AND capturada_em <= p_agora
    GROUP BY fonte_codigo
  ),
  ultima AS (
    SELECT DISTINCT ON (fonte_codigo) fonte_codigo, id, capturada_em, resultado, tipo_falha
    FROM coleta.captura WHERE capturada_em <= p_agora
    ORDER BY fonte_codigo, id DESC
  ),
  falhas AS (
    SELECT c.fonte_codigo, count(*)::integer AS n
    FROM coleta.captura c LEFT JOIN sucesso s USING (fonte_codigo)
    WHERE c.resultado = 'falha' AND c.id > coalesce(s.ultimo_sucesso_id, 0) AND c.capturada_em <= p_agora
    GROUP BY c.fonte_codigo
  )
  SELECT
    fv.fonte_codigo, fv.nome, fv.papel, fv.trilha, fv.tipo_coletor, fv.ativa,
    a.ativada_em, s.ultimo_sucesso_em, u.capturada_em,
    CASE
      WHEN NOT fv.ativa THEN 'inativa'
      WHEN u.resultado = 'falha' THEN 'com_falha'
      WHEN p_agora - coalesce(s.ultimo_sucesso_em, a.ativada_em)
           > coleta.limiar_vigilancia(coalesce(fv.intervalo, interval '24 hours')) THEN 'com_falha'
      WHEN u.id IS NULL THEN 'nunca_coletada'
      ELSE 'ok'
    END,
    CASE WHEN u.resultado = 'falha' THEN u.tipo_falha END,
    coalesce(f.n, 0),
    coleta.limiar_vigilancia(coalesce(fv.intervalo, interval '24 hours')),
    fv.ativa AND p_agora - coalesce(s.ultimo_sucesso_em, a.ativada_em)
                  > coleta.limiar_vigilancia(coalesce(fv.intervalo, interval '24 hours'))
  FROM fv
  LEFT JOIN ativacao a ON a.fonte_codigo = fv.fonte_codigo
  LEFT JOIN sucesso s ON s.fonte_codigo = fv.fonte_codigo
  LEFT JOIN ultima u ON u.fonte_codigo = fv.fonte_codigo
  LEFT JOIN falhas f ON f.fonte_codigo = fv.fonte_codigo
$$;

CREATE VIEW coleta.fonte_saude AS SELECT * FROM coleta.saude_em(now());

CREATE VIEW coleta.ultima_atualizacao AS
SELECT max(ultimo_sucesso_em) FILTER (WHERE ativa) AS atualizado_em,
       coalesce(bool_or(estado = 'com_falha'), false) AS ha_fonte_com_falha,
       count(*) FILTER (WHERE estado = 'com_falha')::integer AS fontes_com_falha
FROM coleta.fonte_saude;

CREATE VIEW coleta.item_pendente_ato_oficial AS
SELECT i.*
FROM coleta.item i
WHERE i.papel = 'complementar'
  AND NOT EXISTS (
    SELECT 1 FROM coleta.vinculo v JOIN coleta.item d ON d.id = v.item_destino_id
    WHERE v.item_origem_id = i.id AND d.papel = 'oficial');

CREATE FUNCTION coleta.metricas_em(p_agora timestamptz)
RETURNS TABLE (
  janela text, fonte_codigo text, tipo_coletor text, sucessos integer, sem_mudanca integer, falhas integer,
  falhas_por_tipo jsonb, duracao_p50_ms integer, duracao_p95_ms integer, itens_novos integer
) LANGUAGE sql STABLE AS $$
  SELECT j.janela, c.fonte_codigo, fv.tipo_coletor,
         count(*) FILTER (WHERE c.resultado = 'sucesso')::integer,
         count(*) FILTER (WHERE c.resultado = 'sem_mudanca')::integer,
         count(*) FILTER (WHERE c.resultado = 'falha')::integer,
         coalesce((SELECT jsonb_object_agg(t.tipo_falha, t.n) FROM (
                    SELECT c2.tipo_falha, count(*) AS n FROM coleta.captura c2
                    WHERE c2.fonte_codigo = c.fonte_codigo AND c2.resultado = 'falha'
                      AND c2.capturada_em > p_agora - j.duracao AND c2.capturada_em <= p_agora
                    GROUP BY c2.tipo_falha) t), '{}'::jsonb),
         percentile_disc(0.5) WITHIN GROUP (ORDER BY c.duracao_ms),
         percentile_disc(0.95) WITHIN GROUP (ORDER BY c.duracao_ms),
         sum(c.itens_novos)::integer
  FROM (VALUES ('24h', interval '24 hours'), ('7d', interval '7 days')) AS j (janela, duracao)
  JOIN coleta.captura c ON c.capturada_em > p_agora - j.duracao AND c.capturada_em <= p_agora
  JOIN coleta.fonte_versao fv ON fv.id = c.fonte_versao_id
  GROUP BY j.janela, j.duracao, c.fonte_codigo, fv.tipo_coletor
$$;

CREATE VIEW coleta.metrica_coletor AS SELECT * FROM coleta.metricas_em(now());

GRANT SELECT ON ALL TABLES IN SCHEMA coleta TO painel_app;
