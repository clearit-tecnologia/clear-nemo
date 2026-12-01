-- 0014 — Acesso web (spec 010, fase A; plano 010 §5.1 e §5.2). Executada como painel_migracao.

-- ---- Extensão de nucleo.auditoria ------------------------------------------------------------------
-- ADD COLUMN é DDL e não dispara os gatilhos de linha (imutavel_linha/imutavel_trunc continuam valendo,
-- assim como o REVOKE de UPDATE/DELETE/TRUNCATE para painel_app). Linhas antigas ficam com NULL e o INSERT
-- sem as colunas novas continua válido.
ALTER TABLE nucleo.auditoria
  ADD COLUMN ator_id   text NULL,  -- id estável do provedor (Entra ID: oid; teste: "teste:<usuario>"); NULL para sistema/CLI
  ADD COLUMN perfil    text NULL CHECK (perfil IN ('administradora', 'leitura')),
  ADD COLUMN ip        inet NULL,
  ADD COLUMN sessao_id uuid NULL,  -- acesso.sessao.id (nunca o token)
  ADD COLUMN item_id   uuid NULL;  -- item normativo relacionado (RF39: histórico de um item)

CREATE INDEX auditoria_em       ON nucleo.auditoria (ocorrido_em DESC);
CREATE INDEX auditoria_ator     ON nucleo.auditoria (ator, ocorrido_em DESC);
CREATE INDEX auditoria_entidade ON nucleo.auditoria (entidade, entidade_id, ocorrido_em DESC);
CREATE INDEX auditoria_item     ON nucleo.auditoria (item_id, ocorrido_em DESC) WHERE item_id IS NOT NULL;

-- ---- Schema acesso ----------------------------------------------------------------------------------
-- Sem ALTER DEFAULT PRIVILEGES: cada tabela declara os próprios grants.
CREATE SCHEMA acesso;
GRANT USAGE ON SCHEMA acesso TO painel_app;

CREATE TABLE acesso.sessao (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  token_sha256        bytea NOT NULL UNIQUE CHECK (length(token_sha256) = 32),  -- o token em si nunca é gravado
  ator                text NOT NULL CHECK (length(btrim(ator)) > 0),
  ator_id             text NOT NULL CHECK (length(btrim(ator_id)) > 0),
  nome                text NOT NULL,
  perfil              text NOT NULL CHECK (perfil IN ('administradora', 'leitura')),
  ip                  inet,
  user_agent          text CHECK (length(user_agent) <= 512),
  criada_em           timestamptz NOT NULL,
  ultimo_uso_em       timestamptz NOT NULL,
  expira_em           timestamptz NOT NULL,
  encerrada_em        timestamptz,
  motivo_encerramento text CHECK (motivo_encerramento IN ('logout', 'inatividade', 'expirada', 'perfil_alterado')),
  CHECK (expira_em > criada_em),
  CHECK (ultimo_uso_em >= criada_em),
  CHECK ((encerrada_em IS NULL) = (motivo_encerramento IS NULL))
);
COMMENT ON TABLE acesso.sessao IS
  'MUTÁVEL: sessão web (plano 010 §5.2, exceção declarada). Só mudam ultimo_uso_em, encerrada_em e '
  'motivo_encerramento; sessão encerrada não reabre. O histórico de entradas e saídas fica em nucleo.auditoria.';
CREATE INDEX sessao_ator_id ON acesso.sessao (ator_id, criada_em DESC);

-- Sessão encerrada não volta: defesa além do grant por coluna (vale também para o dono).
CREATE FUNCTION acesso.sessao_encerrada_nao_reabre() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.encerrada_em IS NOT NULL THEN
    RAISE EXCEPTION 'Sessão % já encerrada; não se altera', OLD.id USING ERRCODE = 'P0001';
  END IF;
  RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION acesso.sessao_encerrada_nao_reabre() FROM PUBLIC;
CREATE TRIGGER sessao_encerrada_nao_reabre BEFORE UPDATE ON acesso.sessao
  FOR EACH ROW EXECUTE FUNCTION acesso.sessao_encerrada_nao_reabre();

GRANT SELECT, INSERT ON acesso.sessao TO painel_app;
GRANT UPDATE (ultimo_uso_em, encerrada_em, motivo_encerramento) ON acesso.sessao TO painel_app;
