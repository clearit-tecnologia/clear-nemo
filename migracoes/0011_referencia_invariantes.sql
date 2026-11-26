-- 0011 — Invariantes das cargas de referência no banco (revisão de código da 003, 26/11/2026).
-- Defesa em profundidade: `cargas.decidir` já recusa estes casos; o gatilho garante o mesmo para qualquer
-- INSERT direto em `referencia.carga_aprovacao` (inclusive como painel_app). Mensagens sem CNPJ.

CREATE FUNCTION referencia.conferir_carga_aprovacao() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c referencia.carga%ROWTYPE;
BEGIN
  IF NEW.decisao <> 'aprovada' THEN
    RETURN NEW;
  END IF;
  SELECT * INTO c FROM referencia.carga WHERE id = NEW.carga_id;
  IF NOT FOUND THEN
    RETURN NEW;  -- a FK recusa
  END IF;
  -- mesma trava de `cargas.decidir`: duas aprovações concorrentes da mesma tabela não se cruzam
  PERFORM pg_advisory_xact_lock(727030, hashtext(c.tabela));
  IF c.resultado = 'rejeitada' THEN
    RAISE EXCEPTION 'A carga % foi rejeitada na validação e não pode ser aprovada', c.id
      USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM referencia.carga o JOIN referencia.carga_aprovacao a ON a.carga_id = o.id
             WHERE o.tabela = c.tabela AND o.numero > c.numero AND a.decisao = 'aprovada') THEN
    RAISE EXCEPTION 'Já existe carga mais recente de % aprovada; a carga % não pode ser aprovada', c.tabela, c.id
      USING ERRCODE = 'P0001';
  END IF;
  RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION referencia.conferir_carga_aprovacao() FROM PUBLIC;

CREATE TRIGGER conferir_aprovacao BEFORE INSERT ON referencia.carga_aprovacao
  FOR EACH ROW EXECUTE FUNCTION referencia.conferir_carga_aprovacao();
