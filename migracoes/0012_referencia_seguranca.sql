-- 0012 — Referências: correções da auditoria de segurança e LGPD da 003 (26/11/2026). Executada como painel_migracao.
-- Mensagens dos gatilhos sem CNPJ, razão social ou município (só o id da carga).

-- ---- Original da carga: guardado só quando a carga não foi rejeitada inteira ----------------------
-- Da carga rejeitada (cabeçalho errado, arquivo sem cabeçalho, grande demais...) ficam só o SHA-256 e o tamanho:
-- o arquivo pode ser qualquer coisa enviada por engano, inclusive com dados pessoais.
ALTER TABLE referencia.carga
  ADD COLUMN conteudo_sha256  text CHECK (conteudo_sha256 ~ '^[0-9a-f]{64}$'),
  ADD COLUMN conteudo_tamanho bigint CHECK (conteudo_tamanho >= 0);

-- `arquivo_sha256` já aceitava NULL; agora só carga rejeitada pode ficar sem o original.
ALTER TABLE referencia.carga
  ADD CONSTRAINT carga_original_so_de_rejeitada_pode_faltar CHECK (resultado = 'rejeitada' OR arquivo_sha256 IS NOT NULL);

-- Daqui em diante: toda carga registra hash e tamanho, a rejeitada não aponta para original e, quando há original,
-- o hash é o dele. NOT VALID: as cargas anteriores a esta migração não têm hash/tamanho próprios e as rejeitadas
-- antigas podem ter o original (as tabelas são imutáveis; a retenção/expurgo é decisão à parte).
ALTER TABLE referencia.carga
  ADD CONSTRAINT carga_hash_e_tamanho_do_conteudo CHECK (
    conteudo_sha256 IS NOT NULL AND conteudo_tamanho IS NOT NULL
    AND (arquivo_sha256 IS NULL OR arquivo_sha256 = conteudo_sha256)
    AND (resultado <> 'rejeitada' OR arquivo_sha256 IS NULL)
  ) NOT VALID;

-- ---- Novo código de erro por linha: caractere de controle ou de formatação invisível -----------------
ALTER TABLE referencia.carga_erro DROP CONSTRAINT carga_erro_codigo_check;
ALTER TABLE referencia.carga_erro ADD CONSTRAINT carga_erro_codigo_check
  CHECK (codigo IN ('cnpj_invalido', 'valor_fora_do_dominio', 'uf_invalida', 'percentual_invalido',
                    'cnpj_duplicado', 'campo_obrigatorio', 'colunas_divergentes', 'caractere_controle'));

-- ---- Linhas só entram em carga aguardando aprovação e ainda sem decisão --------------------------------
-- Defesa em profundidade: `cargas.carregar` grava as linhas na mesma transação que cria a carga; um INSERT
-- direto (inclusive como painel_app) não pode acrescentar linhas a uma carga já aprovada, recusada ou rejeitada.
CREATE FUNCTION referencia.conferir_linha_de_carga() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c referencia.carga%ROWTYPE;
BEGIN
  SELECT * INTO c FROM referencia.carga WHERE id = NEW.carga_id;
  IF NOT FOUND THEN
    RETURN NEW;  -- a FK recusa
  END IF;
  -- mesma trava de `cargas.carregar`/`cargas.decidir` e do gatilho da 0011: a decisão não cruza com a inserção
  PERFORM pg_advisory_xact_lock(727030, hashtext(c.tabela));
  IF c.resultado <> 'aguardando_aprovacao' THEN
    RAISE EXCEPTION 'A carga % não está aguardando aprovação e não recebe linhas', c.id USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM referencia.carga_aprovacao a WHERE a.carga_id = c.id) THEN
    RAISE EXCEPTION 'A carga % já foi decidida e não recebe linhas', c.id USING ERRCODE = 'P0001';
  END IF;
  RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION referencia.conferir_linha_de_carga() FROM PUBLIC;

CREATE TRIGGER conferir_linha_de_carga BEFORE INSERT ON referencia.cliente_publico
  FOR EACH ROW EXECUTE FUNCTION referencia.conferir_linha_de_carga();
CREATE TRIGGER conferir_linha_de_carga BEFORE INSERT ON referencia.fornecedor
  FOR EACH ROW EXECUTE FUNCTION referencia.conferir_linha_de_carga();

-- ---- Views do schema referencia: só leitura para o painel_app --------------------------------------------
-- O ALTER DEFAULT PRIVILEGES da 0010 deu INSERT também às views; as simples são atualizáveis e gravariam na
-- tabela de baixo com os privilégios do dono.
DO $$
DECLARE v record;
BEGIN
  FOR v IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'referencia' AND c.relkind IN ('v', 'm') LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON referencia.%I FROM painel_app', v.relname);
  END LOOP;
END $$;
