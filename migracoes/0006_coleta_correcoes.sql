-- 0006 — Correções da revisão de código de 25/11/2026 (plano 001 §15).

-- robots.txt: só existe cópia válida depois de um download bem-sucedido (antes, a 1ª falha criava uma
-- linha sem conteúdo que a 2ª execução lia como "tudo liberado").
ALTER TABLE coleta.robots_copia ADD COLUMN copia_valida boolean NOT NULL DEFAULT true;

-- Refiltragem do DOU grava captura própria, que não conta como coleta (saúde, agendador, normalização).
ALTER TABLE coleta.captura DROP CONSTRAINT captura_disparo_check;
ALTER TABLE coleta.captura ADD CONSTRAINT captura_disparo_check
  CHECK (disparo IN ('agendado', 'manual', 'refiltragem'));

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
      AND disparo <> 'refiltragem'
    GROUP BY fonte_codigo
  ),
  ultima AS (
    SELECT DISTINCT ON (fonte_codigo) fonte_codigo, id, capturada_em, resultado, tipo_falha
    FROM coleta.captura WHERE capturada_em <= p_agora AND disparo <> 'refiltragem'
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
