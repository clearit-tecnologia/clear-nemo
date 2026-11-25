-- 0000 — Preparo (roda com o administrador do banco; idempotente).
-- Papéis: painel_migracao é dono de todos os objetos (só migrações);
--         painel_app é o usuário dos processos em execução.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'painel_migracao') THEN
    CREATE ROLE painel_migracao NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'painel_app') THEN
    CREATE ROLE painel_app LOGIN;
  END IF;
  EXECUTE format('GRANT painel_migracao TO %I', current_user);
  EXECUTE format('GRANT CREATE, CONNECT ON DATABASE %I TO painel_migracao', current_database());
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO painel_app', current_database());
END $$;

-- Extensão criada já na base para um problema de imagem aparecer cedo (plano 001 §9).
CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS nucleo AUTHORIZATION painel_migracao;
GRANT USAGE ON SCHEMA nucleo TO painel_app;

CREATE TABLE IF NOT EXISTS nucleo.migracao (
  nome        text PRIMARY KEY,
  sha256      text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  aplicada_em timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE nucleo.migracao OWNER TO painel_migracao;
GRANT SELECT ON nucleo.migracao TO painel_app;
