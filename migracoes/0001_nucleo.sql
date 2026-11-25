-- 0001 — Schema nucleo (base de todas as features). Executada como painel_migracao.

ALTER DEFAULT PRIVILEGES IN SCHEMA nucleo GRANT SELECT, INSERT ON TABLES TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA nucleo GRANT USAGE, SELECT ON SEQUENCES TO painel_app;

-- Imutabilidade (ADR-07): gatilhos que valem também para o dono + revogação para painel_app.
CREATE FUNCTION nucleo.recusar_alteracao() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Registro imutável: % em %.% não é permitido; crie uma nova versão',
    TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME USING ERRCODE = 'P0001';
END $$;

CREATE FUNCTION nucleo.tornar_imutavel(tabela regclass) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE format('CREATE TRIGGER imutavel_linha BEFORE UPDATE OR DELETE ON %s '
                 'FOR EACH ROW EXECUTE FUNCTION nucleo.recusar_alteracao()', tabela);
  EXECUTE format('CREATE TRIGGER imutavel_trunc BEFORE TRUNCATE ON %s '
                 'FOR EACH STATEMENT EXECUTE FUNCTION nucleo.recusar_alteracao()', tabela);
  EXECUTE format('REVOKE UPDATE, DELETE, TRUNCATE ON %s FROM painel_app', tabela);
END $$;

-- Tabelas mutáveis são exceção explícita: comentário iniciado por "MUTÁVEL:" com o motivo.
-- O teste de cobertura exige gatilhos em toda tabela sem essa marca.

SELECT nucleo.tornar_imutavel('nucleo.migracao');

CREATE TABLE nucleo.arquivo (
  sha256        text PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  tamanho       bigint NOT NULL CHECK (tamanho >= 0),
  tipo_mime     text,
  nome_original text,
  criado_em     timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('nucleo.arquivo');

CREATE TABLE nucleo.evento (
  id                bigserial PRIMARY KEY,
  tipo              text NOT NULL CHECK (tipo ~ '^[a-z0-9_]+\.[a-z0-9_]+$'),
  categoria         text NOT NULL CHECK (categoria IN ('conteudo', 'operacional', 'seguranca')),
  versao_esquema    integer NOT NULL CHECK (versao_esquema >= 1),
  chave_agrupamento text,
  payload           jsonb NOT NULL,
  origem            text NOT NULL,
  ocorrido_em       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX evento_tipo_idx ON nucleo.evento (tipo, id);
CREATE INDEX evento_agrupamento_idx ON nucleo.evento (chave_agrupamento, id) WHERE chave_agrupamento IS NOT NULL;
SELECT nucleo.tornar_imutavel('nucleo.evento');

CREATE TABLE nucleo.evento_consumo (
  consumidor    text NOT NULL,
  evento_id     bigint NOT NULL REFERENCES nucleo.evento (id),
  processado_em timestamptz NOT NULL DEFAULT now(),
  resultado     text NOT NULL,
  PRIMARY KEY (consumidor, evento_id)
);
SELECT nucleo.tornar_imutavel('nucleo.evento_consumo');

CREATE TABLE nucleo.auditoria (
  id            bigserial PRIMARY KEY,
  ocorrido_em   timestamptz NOT NULL DEFAULT now(),
  ator          text NOT NULL CHECK (length(trim(ator)) > 0),
  tipo_ator     text NOT NULL CHECK (tipo_ator IN ('pessoa', 'sistema')),
  entidade      text NOT NULL,
  entidade_id   text NOT NULL,
  operacao      text NOT NULL,
  antes         jsonb,
  depois        jsonb,
  justificativa text,
  origem        text NOT NULL
);
CREATE INDEX auditoria_entidade_idx ON nucleo.auditoria (entidade, entidade_id, id);
SELECT nucleo.tornar_imutavel('nucleo.auditoria');

CREATE TABLE nucleo.batimento (
  processo  text PRIMARY KEY,
  ultimo_em timestamptz NOT NULL,
  versao    text NOT NULL,
  host      text NOT NULL
);
COMMENT ON TABLE nucleo.batimento IS 'MUTÁVEL: estado operacional do processo (último batimento).';
GRANT UPDATE ON nucleo.batimento TO painel_app;
