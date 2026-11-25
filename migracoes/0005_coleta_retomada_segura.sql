-- 0005 — Retomada de fonte suspensa sempre com auditoria (auditoria de segurança de 25/11/2026).
-- painel_app deixa de inserir direto em coleta.retomada: só pela função, que grava retomada e
-- auditoria juntas. Funções do núcleo deixam de ser executáveis por PUBLIC.

REVOKE INSERT ON coleta.retomada FROM painel_app;

CREATE FUNCTION coleta.retomar_fonte(p_fonte text, p_ator text, p_justificativa text, p_agora timestamptz)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, coleta, nucleo AS $$
DECLARE s record;
BEGIN
  IF coalesce(length(trim(p_justificativa)), 0) = 0 OR coalesce(length(trim(p_ator)), 0) = 0 THEN
    RAISE EXCEPTION 'Retomar uma fonte suspensa exige autor e justificativa' USING ERRCODE = 'P0001';
  END IF;
  SELECT * INTO s FROM coleta.suspensao_aberta WHERE fonte_codigo = p_fonte ORDER BY id DESC LIMIT 1;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'A fonte % não está suspensa', p_fonte USING ERRCODE = 'P0001';
  END IF;
  INSERT INTO coleta.retomada (suspensao_id, ator, justificativa, criada_em) VALUES (s.id, p_ator, p_justificativa, p_agora);
  INSERT INTO nucleo.auditoria (ator, tipo_ator, entidade, entidade_id, operacao, antes, depois, justificativa, origem)
  VALUES (trim(p_ator), 'pessoa', 'coleta.fonte', p_fonte, 'retomar',
          jsonb_build_object('suspensa', true, 'motivo', s.motivo, 'suspensao_id', s.id),
          jsonb_build_object('suspensa', false), p_justificativa, 'cli');
  RETURN s.id;
END $$;
REVOKE EXECUTE ON FUNCTION coleta.retomar_fonte(text, text, text, timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coleta.retomar_fonte(text, text, text, timestamptz) TO painel_app;

REVOKE EXECUTE ON FUNCTION nucleo.tornar_imutavel(regclass) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION nucleo.recusar_alteracao() FROM PUBLIC;
