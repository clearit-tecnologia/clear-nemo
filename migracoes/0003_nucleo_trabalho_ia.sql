-- 0003 — Fila de trabalho assíncrono e registro de IA (plano 002 §5.1). Executada como painel_migracao.

-- ---- fila -----------------------------------------------------------------------------------
CREATE TABLE nucleo.trabalho (
  id               bigserial PRIMARY KEY,
  fila             text NOT NULL CHECK (fila IN ('ia', 'geral')),
  tipo             text NOT NULL CHECK (tipo ~ '^[a-z0-9_]+\.[a-z0-9_]+$'),
  chave            text NOT NULL UNIQUE,
  payload          jsonb NOT NULL DEFAULT '{}',
  prioridade       smallint NOT NULL DEFAULT 50,
  estado           text NOT NULL DEFAULT 'pendente'
                     CHECK (estado IN ('pendente', 'em_execucao', 'concluido', 'falhou')),
  tentativas       integer NOT NULL DEFAULT 0 CHECK (tentativas >= 0),
  max_tentativas   integer NOT NULL DEFAULT 3 CHECK (max_tentativas >= 1),
  timeout_s        integer NOT NULL DEFAULT 300 CHECK (timeout_s > 0),
  disponivel_em    timestamptz NOT NULL DEFAULT clock_timestamp(),
  arrendado_ate    timestamptz,
  evento_origem_id bigint REFERENCES nucleo.evento (id),
  linha_de_base    boolean NOT NULL DEFAULT false,
  ultima_causa     text,
  criado_em        timestamptz NOT NULL DEFAULT clock_timestamp(),
  atualizado_em    timestamptz NOT NULL DEFAULT clock_timestamp()
);
COMMENT ON TABLE nucleo.trabalho IS
  'MUTÁVEL: estado da fila de trabalho; o histórico imutável fica em nucleo.trabalho_tentativa.';
CREATE INDEX trabalho_pendente ON nucleo.trabalho (fila, prioridade, disponivel_em, id) WHERE estado = 'pendente';
CREATE INDEX trabalho_arrendado ON nucleo.trabalho (arrendado_ate) WHERE estado = 'em_execucao';
GRANT UPDATE ON nucleo.trabalho TO painel_app;

CREATE TABLE nucleo.trabalho_tentativa (
  id            bigserial PRIMARY KEY,
  trabalho_id   bigint NOT NULL REFERENCES nucleo.trabalho (id),
  numero        integer NOT NULL CHECK (numero >= 1),
  iniciada_em   timestamptz NOT NULL,
  terminada_em  timestamptz NOT NULL,
  resultado     text NOT NULL CHECK (resultado IN ('sucesso', 'timeout', 'saida_invalida', 'indisponivel',
                                                  'erro_interno', 'falha_definitiva', 'arrendamento_vencido')),
  detalhe       text,
  duracao_ms    integer NOT NULL CHECK (duracao_ms >= 0),
  ia_chamada_id bigint,
  host          text NOT NULL,
  UNIQUE (trabalho_id, numero)
);
SELECT nucleo.tornar_imutavel('nucleo.trabalho_tentativa');

-- ---- IA ------------------------------------------------------------------------------------
CREATE TABLE nucleo.ia_artefato (
  id            bigserial PRIMARY KEY,
  tipo          text NOT NULL CHECK (tipo IN ('prompt', 'schema')),
  nome          text NOT NULL,
  versao        integer NOT NULL CHECK (versao >= 1),
  sha256        text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  conteudo      text NOT NULL,
  registrado_em timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tipo, nome, versao)
);
SELECT nucleo.tornar_imutavel('nucleo.ia_artefato');

CREATE TABLE nucleo.ia_chamada (
  id                          bigserial PRIMARY KEY,
  tarefa                      text NOT NULL,
  adaptador                   text NOT NULL CHECK (adaptador IN ('local', 'externo', 'fixo', 'espiao')),
  modelo                      text,
  modelo_sha256               text,
  prompt_id                   bigint REFERENCES nucleo.ia_artefato (id),
  schema_id                   bigint REFERENCES nucleo.ia_artefato (id),
  schema_especializado_sha256 text,
  entrada_sha256              text REFERENCES nucleo.arquivo (sha256),
  saida_sha256                text REFERENCES nucleo.arquivo (sha256),
  tokens_entrada              integer,
  tokens_saida                integer,
  duracao_ms                  integer NOT NULL CHECK (duracao_ms >= 0),
  resultado                   text NOT NULL CHECK (resultado IN ('valida', 'invalida', 'timeout', 'indisponivel',
                                                                 'erro', 'cancelada')),
  parametros                  jsonb NOT NULL DEFAULT '{}',
  criado_em                   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ia_chamada_tarefa_idx ON nucleo.ia_chamada (tarefa, criado_em);
SELECT nucleo.tornar_imutavel('nucleo.ia_chamada');

ALTER TABLE nucleo.trabalho_tentativa
  ADD CONSTRAINT trabalho_tentativa_ia_chamada_fk FOREIGN KEY (ia_chamada_id) REFERENCES nucleo.ia_chamada (id);

-- ---- métricas da fila (janelas com instante explícito, como coleta.metricas_em) -------------
CREATE FUNCTION nucleo.metricas_trabalho_em(p_agora timestamptz)
RETURNS TABLE (
  janela text, fila text, tipo text, pendentes integer, idade_mais_antigo_min numeric,
  concluidos integer, falhos integer, duracao_p50_ms integer, duracao_p95_ms integer,
  tentativas_por_resultado jsonb
) LANGUAGE sql STABLE AS $$
  WITH j(janela, duracao) AS (VALUES ('24h', interval '24 hours'), ('7d', interval '7 days')),
  tipos AS (SELECT DISTINCT fila, tipo FROM nucleo.trabalho)
  SELECT j.janela, t.fila, t.tipo,
    (SELECT count(*) FROM nucleo.trabalho x WHERE x.fila = t.fila AND x.tipo = t.tipo
       AND x.estado = 'pendente')::integer,
    (SELECT round(extract(epoch FROM p_agora - min(x.criado_em)) / 60, 1) FROM nucleo.trabalho x
       WHERE x.fila = t.fila AND x.tipo = t.tipo AND x.estado IN ('pendente', 'em_execucao')
         AND NOT x.linha_de_base),
    (SELECT count(*) FROM nucleo.trabalho x WHERE x.fila = t.fila AND x.tipo = t.tipo AND x.estado = 'concluido'
       AND x.atualizado_em > p_agora - j.duracao)::integer,
    (SELECT count(*) FROM nucleo.trabalho x WHERE x.fila = t.fila AND x.tipo = t.tipo AND x.estado = 'falhou'
       AND x.atualizado_em > p_agora - j.duracao)::integer,
    (SELECT percentile_disc(0.5) WITHIN GROUP (ORDER BY a.duracao_ms) FROM nucleo.trabalho_tentativa a
       JOIN nucleo.trabalho x ON x.id = a.trabalho_id
       WHERE x.fila = t.fila AND x.tipo = t.tipo AND a.terminada_em > p_agora - j.duracao),
    (SELECT percentile_disc(0.95) WITHIN GROUP (ORDER BY a.duracao_ms) FROM nucleo.trabalho_tentativa a
       JOIN nucleo.trabalho x ON x.id = a.trabalho_id
       WHERE x.fila = t.fila AND x.tipo = t.tipo AND a.terminada_em > p_agora - j.duracao),
    coalesce((SELECT jsonb_object_agg(r.resultado, r.n) FROM (
       SELECT a.resultado, count(*) AS n FROM nucleo.trabalho_tentativa a
       JOIN nucleo.trabalho x ON x.id = a.trabalho_id
       WHERE x.fila = t.fila AND x.tipo = t.tipo AND a.terminada_em > p_agora - j.duracao
       GROUP BY a.resultado) r), '{}'::jsonb)
  FROM j CROSS JOIN tipos t
$$;

CREATE VIEW nucleo.metrica_trabalho AS SELECT * FROM nucleo.metricas_trabalho_em(now());
GRANT SELECT ON nucleo.metrica_trabalho TO painel_app;
