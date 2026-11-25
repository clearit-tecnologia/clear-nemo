-- 0004 — Ajustes da coleta pelas respostas de 25/11/2026 (plano 001 §15). Executada como painel_migracao.

-- ---- tipos de falha (D001-16, D001-17) ------------------------------------------------------
ALTER TABLE coleta.captura DROP CONSTRAINT captura_tipo_falha_check;
ALTER TABLE coleta.captura ADD CONSTRAINT captura_tipo_falha_check CHECK (tipo_falha IN (
  'rede', 'timeout', 'http', 'acesso_negado', 'robots', 'robots_indisponivel', 'seletor_ausente',
  'conteudo_curto', 'feed_vazio', 'credencial_ausente', 'credencial_recusada', 'zip_ausente', 'zip_invalido',
  'formato_invalido', 'tamanho_excedido', 'erro_interno',
  'limite_taxa', 'login_exigido', 'bloqueio_desafio', 'lista_reduzida'));
ALTER TABLE coleta.captura ADD COLUMN bloqueio boolean NOT NULL DEFAULT false;
ALTER TABLE coleta.captura ADD COLUMN status_http integer;

-- ---- cópia do robots.txt (D001-17: usar a última cópia válida enquanto o site falha) --------
CREATE TABLE coleta.robots_copia (
  origem       text PRIMARY KEY,          -- esquema://host[:porta]
  conteudo     text,                      -- NULL = robots.txt ausente (4xx): tudo liberado
  obtido_em    timestamptz NOT NULL,
  falha_desde  timestamptz                -- primeira falha (5xx/rede) da sequência atual
);
COMMENT ON TABLE coleta.robots_copia IS 'MUTÁVEL: cache operacional do robots.txt por origem.';
GRANT UPDATE ON coleta.robots_copia TO painel_app;

-- ---- suspensão por bloqueio e retomada manual (D001-17) -------------------------------------
CREATE TABLE coleta.suspensao (
  id           bigserial PRIMARY KEY,
  fonte_codigo text NOT NULL REFERENCES coleta.fonte (codigo),
  tipo_falha   text NOT NULL,
  motivo       text NOT NULL,
  status_http  integer,
  captura_id   bigint NOT NULL REFERENCES coleta.captura (id),
  criada_em    timestamptz NOT NULL
);
CREATE INDEX suspensao_fonte_idx ON coleta.suspensao (fonte_codigo, id DESC);
SELECT nucleo.tornar_imutavel('coleta.suspensao');

CREATE TABLE coleta.retomada (
  suspensao_id  bigint PRIMARY KEY REFERENCES coleta.suspensao (id),
  ator          text NOT NULL CHECK (length(trim(ator)) > 0),
  justificativa text NOT NULL CHECK (length(trim(justificativa)) > 0),
  criada_em     timestamptz NOT NULL
);
SELECT nucleo.tornar_imutavel('coleta.retomada');

CREATE VIEW coleta.suspensao_aberta AS
SELECT s.* FROM coleta.suspensao s
WHERE NOT EXISTS (SELECT 1 FROM coleta.retomada r WHERE r.suspensao_id = s.id);

-- ---- refazer a linha de base (D001-14) ------------------------------------------------------
CREATE TABLE coleta.refazer_linha_de_base (
  id            bigserial PRIMARY KEY,
  fonte_codigo  text NOT NULL REFERENCES coleta.fonte (codigo),
  ator          text NOT NULL CHECK (length(trim(ator)) > 0),
  justificativa text NOT NULL CHECK (length(trim(justificativa)) > 0),
  criado_em     timestamptz NOT NULL
);
SELECT nucleo.tornar_imutavel('coleta.refazer_linha_de_base');

-- ---- edições do DOU arquivadas e contagens do filtro (D001-15) -------------------------------
CREATE TABLE coleta.inlabs_edicao (
  id             bigserial PRIMARY KEY,
  data           date NOT NULL,
  secao          text NOT NULL,
  zip_sha256     text NOT NULL REFERENCES nucleo.arquivo (sha256),
  total_materias integer NOT NULL CHECK (total_materias >= 0),
  etapa1         integer NOT NULL CHECK (etapa1 >= 0),   -- passaram nos metadados (seção, órgão)
  etapa2         integer NOT NULL CHECK (etapa2 >= 0),   -- casaram com os termos (viraram candidatas)
  filtro_versao  text NOT NULL,
  origem         text NOT NULL CHECK (origem IN ('coleta', 'refiltragem')),
  captura_id     bigint REFERENCES coleta.captura (id) DEFERRABLE INITIALLY DEFERRED,
  criado_em      timestamptz NOT NULL
);
CREATE INDEX inlabs_edicao_data_idx ON coleta.inlabs_edicao (data, secao);
SELECT nucleo.tornar_imutavel('coleta.inlabs_edicao');

-- ---- saúde: 24 h fixas (RNF02 ao pé da letra, D001-16) e estado `suspensa` ------------------
DROP VIEW coleta.ultima_atualizacao;
DROP VIEW coleta.fonte_saude;
DROP FUNCTION coleta.saude_em(timestamptz);

CREATE FUNCTION coleta.saude_em(p_agora timestamptz)
RETURNS TABLE (
  codigo text, nome text, papel text, trilha text, tipo_coletor text, ativa boolean,
  ativada_em timestamptz, ultimo_sucesso_em timestamptz, ultima_captura_em timestamptz,
  estado text, tipo_falha_atual text, falhas_consecutivas integer, limiar_vigilancia interval,
  limiar_estourado boolean, suspensa_desde timestamptz, ultimo_item_novo_em timestamptz
) LANGUAGE sql STABLE AS $$
  WITH fv AS (SELECT * FROM coleta.fonte_vigente),
  ativacao AS (
    SELECT v.fonte_codigo, min(v.criado_em) AS ativada_em
    FROM coleta.fonte_versao v
    WHERE v.ativa AND v.numero > coalesce((SELECT max(x.numero) FROM coleta.fonte_versao x
                                           WHERE x.fonte_codigo = v.fonte_codigo AND NOT x.ativa), 0)
    GROUP BY v.fonte_codigo
  ),
  sucesso AS (
    SELECT fonte_codigo, max(capturada_em) AS ultimo_sucesso_em, max(id) AS ultimo_sucesso_id,
           max(capturada_em) FILTER (WHERE itens_novos > 0) AS ultimo_item_novo_em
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
  ),
  susp AS (SELECT fonte_codigo, min(criada_em) AS desde FROM coleta.suspensao_aberta GROUP BY fonte_codigo)
  SELECT
    fv.fonte_codigo, fv.nome, fv.papel, fv.trilha, fv.tipo_coletor, fv.ativa,
    a.ativada_em, s.ultimo_sucesso_em, u.capturada_em,
    CASE
      WHEN NOT fv.ativa THEN 'inativa'
      WHEN sp.desde IS NOT NULL THEN 'suspensa'
      WHEN u.resultado = 'falha' THEN 'com_falha'
      WHEN p_agora - coalesce(s.ultimo_sucesso_em, a.ativada_em) > interval '24 hours' THEN 'com_falha'
      WHEN u.id IS NULL THEN 'nunca_coletada'
      ELSE 'ok'
    END,
    CASE WHEN u.resultado = 'falha' THEN u.tipo_falha END,
    coalesce(f.n, 0),
    interval '24 hours',
    fv.ativa AND sp.desde IS NULL
      AND p_agora - coalesce(s.ultimo_sucesso_em, a.ativada_em) > interval '24 hours',
    sp.desde,
    s.ultimo_item_novo_em
  FROM fv
  LEFT JOIN ativacao a ON a.fonte_codigo = fv.fonte_codigo
  LEFT JOIN sucesso s ON s.fonte_codigo = fv.fonte_codigo
  LEFT JOIN ultima u ON u.fonte_codigo = fv.fonte_codigo
  LEFT JOIN falhas f ON f.fonte_codigo = fv.fonte_codigo
  LEFT JOIN susp sp ON sp.fonte_codigo = fv.fonte_codigo
$$;

CREATE VIEW coleta.fonte_saude AS SELECT * FROM coleta.saude_em(now());

CREATE VIEW coleta.ultima_atualizacao AS
SELECT max(ultimo_sucesso_em) FILTER (WHERE ativa) AS atualizado_em,
       coalesce(bool_or(estado IN ('com_falha', 'suspensa')), false) AS ha_fonte_com_falha,
       count(*) FILTER (WHERE estado IN ('com_falha', 'suspensa'))::integer AS fontes_com_falha
FROM coleta.fonte_saude;

GRANT SELECT ON ALL TABLES IN SCHEMA coleta TO painel_app;
