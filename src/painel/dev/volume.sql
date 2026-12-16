-- Semeador de volume (spec 008, T10; CA008-16): N meses de itens fictícios para medir o dashboard.
--
-- Uso: `painel dev semear --meses 12` (só dev/demo). Define `pg_temp.semear_volume(...)` na sessão; o Python chama
-- a função numa transação. Pré-requisitos: fontes (`coleta.fonte_vigente`) e Perfil Fiscal vigente gravados —
-- rode antes `painel demo semear` (ou `painel referencia semear` + as fontes).
--
-- Determinístico: os ids e todas as escolhas vêm de md5 de uma chave estável (dia, posição, etapa); com os mesmos
-- parâmetros, as mesmas fontes e o mesmo perfil, sai o mesmo banco. Rodar de novo não duplica: se já existe item
-- do volume, a função não grava nada e devolve as contagens existentes.
--
-- Marcas de dado fictício (iguais às da demo): URL `https://volume.invalid/...`, capturas com
-- `disparo = 'refiltragem'` (não contam como coleta), IA com `adaptador = 'fixo'` (selo "demo" no diagnóstico),
-- `metadados {"volume": true}`. Itens só em dias úteis (seg–sex), das 08h às 18h de São Paulo.
--
-- Distribuição (volume de referência, D008-14):
--   oficiais: alta 3%, média 12%, baixa 55%, não se aplica 30%; alta e média geram pedido + diagnóstico;
--   diagnóstico com mais de 3 dias: 75% aprovado, 5% ajustado, 8% descartado, o resto aguardando revisão;
--   aprovado/ajustado: 2 ações (fiscal e outra área), status pela idade (concluída com evidência, em andamento,
--   cancelada ou a fazer); 70% de alta/média com vigência identificada (15 a 180 dias depois da publicação);
--   complementares: 70% manchetes (metade com vínculo a um ato oficial anterior), 30% proposições (2 eventos).

CREATE OR REPLACE FUNCTION pg_temp.vol_h(chave text) RETURNS integer
LANGUAGE sql IMMUTABLE AS $$ SELECT (('x' || substr(md5(chave), 1, 8))::bit(32)::bigint % 1000)::integer $$;

CREATE OR REPLACE FUNCTION pg_temp.vol_id(chave text) RETURNS uuid
LANGUAGE sql IMMUTABLE AS $$ SELECT md5('volume:' || chave)::uuid $$;

CREATE OR REPLACE FUNCTION pg_temp.semear_volume(
  p_meses integer,
  p_hoje date,
  p_oficiais_por_dia integer DEFAULT 40,
  p_complementares_por_dia integer DEFAULT 15
) RETURNS jsonb
LANGUAGE plpgsql AS $fn$
DECLARE
  v_inicio date := (p_hoje - make_interval(months => p_meses))::date + 1;
  v_temas text[];
  v_n_ofi integer;
  v_n_com integer;
  v_ator constant text := 'semente-volume';
  v_regras constant text := 'volume-1';
  r jsonb;
BEGIN
  IF p_meses < 1 OR p_meses > 24 THEN
    RAISE EXCEPTION 'meses fora do intervalo (1 a 24): %', p_meses USING ERRCODE = 'P0001';
  END IF;
  IF p_oficiais_por_dia < 1 OR p_oficiais_por_dia > 500 OR p_complementares_por_dia < 0
     OR p_complementares_por_dia > 500 THEN
    RAISE EXCEPTION 'itens por dia fora do intervalo (oficiais 1 a 500; complementares 0 a 500)'
      USING ERRCODE = 'P0001';
  END IF;

  IF EXISTS (SELECT 1 FROM coleta.ocorrencia WHERE url LIKE 'https://volume.invalid/%' LIMIT 1) THEN
    SELECT jsonb_build_object(
             'ja_semeado', true,
             'itens', count(DISTINCT o.item_id),
             'diagnosticos', (SELECT count(*) FROM diagnostico.diagnostico d
                               JOIN coleta.ocorrencia x ON x.item_id = d.item_id
                              WHERE x.url LIKE 'https://volume.invalid/%'))
      INTO r FROM coleta.ocorrencia o WHERE o.url LIKE 'https://volume.invalid/%';
    RETURN r;
  END IF;

  SELECT array_agg(t->>'codigo' ORDER BY t->>'codigo') INTO v_temas
    FROM referencia.perfil_vigente p CROSS JOIN LATERAL jsonb_array_elements(p.conteudo->'temas') t;
  IF v_temas IS NULL OR cardinality(v_temas) = 0 THEN
    RAISE EXCEPTION 'Perfil Fiscal ausente: rode `painel demo semear` (ou `painel referencia semear`) antes'
      USING ERRCODE = 'P0001';
  END IF;

  CREATE TEMP TABLE vol_fonte ON COMMIT DROP AS
    SELECT row_number() OVER (PARTITION BY papel ORDER BY fonte_codigo) - 1 AS pos, fonte_codigo, id AS fonte_versao_id,
           papel, trilha, tipo_coletor
      FROM coleta.fonte_vigente;
  SELECT count(*) FILTER (WHERE papel = 'oficial'), count(*) FILTER (WHERE papel = 'complementar')
    INTO v_n_ofi, v_n_com FROM vol_fonte;
  IF v_n_ofi = 0 OR (v_n_com = 0 AND p_complementares_por_dia > 0) THEN
    RAISE EXCEPTION 'Fontes ausentes (oficiais: %, complementares: %): rode `painel demo semear` antes',
      v_n_ofi, v_n_com USING ERRCODE = 'P0001';
  END IF;

  -- 1. Itens: tudo o que se decide por item fica nesta tabela (as etapas seguintes só leem dela).
  CREATE TEMP TABLE vol_item ON COMMIT DROP AS
  WITH dias AS (
    SELECT d::date AS dia FROM generate_series(v_inicio, p_hoje, interval '1 day') d
     WHERE extract(isodow FROM d) < 6
  ), base AS (
    SELECT dia, 'oficial'::text AS papel, n FROM dias, generate_series(1, p_oficiais_por_dia) n
    UNION ALL
    SELECT dia, 'complementar', n FROM dias, generate_series(1, p_complementares_por_dia) n
  ), k AS (
    SELECT b.*, b.dia::text || ':' || b.papel || ':' || b.n AS chave FROM base b
  )
  SELECT k.chave, k.dia, k.papel, k.n,
         pg_temp.vol_id('item:' || k.chave) AS item_id,
         f.fonte_codigo, f.fonte_versao_id, f.trilha,
         CASE WHEN k.papel = 'oficial' THEN 'documento'
              WHEN pg_temp.vol_h('natureza:' || k.chave) < 700 THEN 'manchete' ELSE 'proposicao' END AS natureza,
         ((k.dia + time '08:00' + make_interval(mins => pg_temp.vol_h('hora:' || k.chave) * 600 / 1000))
            AT TIME ZONE 'America/Sao_Paulo') AS publicado_em,
         CASE WHEN pg_temp.vol_h('rel:' || k.chave) < 30 THEN 'alta'
              WHEN pg_temp.vol_h('rel:' || k.chave) < 150 THEN 'media'
              WHEN pg_temp.vol_h('rel:' || k.chave) < 700 THEN 'baixa'
              ELSE 'nao_se_aplica' END AS relevancia,
         ARRAY(SELECT DISTINCT v_temas[1 + (pg_temp.vol_h('tema' || j || ':' || k.chave) % cardinality(v_temas))]
                 FROM generate_series(1, 1 + pg_temp.vol_h('ntemas:' || k.chave) % 2) j) AS temas,
         pg_temp.vol_h('vig:' || k.chave) AS h_vig,
         pg_temp.vol_h('rev:' || k.chave) AS h_rev,
         pg_temp.vol_h('efeito:' || k.chave) AS h_efeito
    FROM k
    JOIN vol_fonte f ON f.papel = k.papel
     AND f.pos = pg_temp.vol_h('fonte:' || k.chave)
                 % CASE WHEN k.papel = 'oficial' THEN v_n_ofi ELSE greatest(v_n_com, 1) END;

  ALTER TABLE vol_item ADD COLUMN vigencia date, ADD COLUMN tipo text, ADD COLUMN captura_id bigint,
    ADD COLUMN ocorrencia_id bigint, ADD COLUMN classificacao_id uuid, ADD COLUMN avaliacao_id uuid;
  UPDATE vol_item SET
    vigencia = CASE WHEN papel = 'oficial' AND relevancia IN ('alta', 'media') AND h_vig < 700
                    THEN (publicado_em AT TIME ZONE 'America/Sao_Paulo')::date + 15 + (h_vig % 166) END,
    tipo = CASE WHEN natureza = 'manchete' THEN 'noticia' WHEN natureza = 'proposicao' THEN 'proposicao'
                ELSE (ARRAY['lei', 'decreto', 'resolucao', 'ato_conjunto', 'ato_tecnico', 'nota_tecnica', 'outro'])
                     [1 + pg_temp.vol_h('tipo:' || chave) % 7] END,
    classificacao_id = pg_temp.vol_id('classificacao:' || chave),
    avaliacao_id = pg_temp.vol_id('avaliacao:' || chave);
  CREATE INDEX ON vol_item (item_id);
  ANALYZE vol_item;

  -- 2. Coleta: uma captura por fonte e dia (refiltragem: não conta como coleta), item e ocorrência.
  CREATE TEMP TABLE vol_captura (fonte_codigo text, dia date, id bigint) ON COMMIT DROP;
  WITH ins AS (
    INSERT INTO coleta.captura (fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em, resultado,
                                duracao_ms, hash_normalizado, versao_normalizacao, itens_novos, metadados)
    SELECT DISTINCT ON (fonte_codigo, dia) fonte_versao_id, fonte_codigo,
           'https://volume.invalid/' || fonte_codigo || '/' || dia, 'refiltragem',
           (dia + time '07:00') AT TIME ZONE 'America/Sao_Paulo', (dia + time '07:00') AT TIME ZONE 'America/Sao_Paulo',
           'sucesso', 0, md5('h1:' || fonte_codigo || dia) || md5('h2:' || fonte_codigo || dia), v_regras, 0,
           jsonb_build_object('volume', true, 'dia', dia)
      FROM vol_item ORDER BY fonte_codigo, dia
    RETURNING id, fonte_codigo, (metadados->>'dia')::date AS dia
  )
  INSERT INTO vol_captura SELECT fonte_codigo, dia, id FROM ins;
  UPDATE vol_item i SET captura_id = c.id FROM vol_captura c WHERE c.fonte_codigo = i.fonte_codigo AND c.dia = i.dia;

  INSERT INTO coleta.item (id, papel, natureza, trilha, titulo, publicado_em, linha_de_base, captura_id, criado_em)
  SELECT item_id, papel, natureza, trilha,
         CASE natureza
           WHEN 'documento' THEN initcap(replace(tipo, '_', ' ')) || ' fictício nº ' || n || '/' || to_char(dia, 'YYYYMMDD')
                                 || ' — ' || array_to_string(temas, ', ')
           WHEN 'manchete' THEN 'Notícia fictícia ' || n || ' de ' || to_char(dia, 'DD/MM/YYYY') || ' sobre '
                                 || array_to_string(temas, ' e ')
           ELSE 'PLP fictício ' || n || '/' || to_char(dia, 'YYYYMMDD') || ' (' || array_to_string(temas, ', ') || ')'
         END,
         publicado_em, false, captura_id, publicado_em + interval '20 minutes'
    FROM vol_item;

  WITH ins AS (
    INSERT INTO coleta.ocorrencia (item_id, fonte_versao_id, fonte_codigo, captura_id, url, titulo_na_fonte,
                                   publicado_em, capturado_em, metadados)
    SELECT i.item_id, i.fonte_versao_id, i.fonte_codigo, i.captura_id,
           'https://volume.invalid/' || i.fonte_codigo || '/' || i.item_id, x.titulo, i.publicado_em,
           i.publicado_em + interval '20 minutes', '{"volume": true}'::jsonb
      FROM vol_item i JOIN coleta.item x ON x.id = i.item_id
    RETURNING id, item_id
  )
  UPDATE vol_item i SET ocorrencia_id = ins.id FROM ins WHERE ins.item_id = i.item_id;

  -- 2b. Fila já processada: os trabalhos concluídos que a operação deixa em `nucleo.trabalho` (não há expurgo).
  -- Sem eles a medição sairia otimista: o feed consulta a fila para marcar "em avaliação".
  INSERT INTO nucleo.trabalho (fila, tipo, chave, payload, estado, tentativas, disponivel_em, criado_em, atualizado_em)
  SELECT t.fila, t.tipo,
         t.tipo || ':' || i.item_id || ':volume', jsonb_build_object('item_id', i.item_id, 'volume', true),
         'concluido', 1, i.publicado_em, i.publicado_em, i.publicado_em + t.depois
    FROM vol_item i
    CROSS JOIN (VALUES ('geral', 'classificacao.extrair', interval '22 minutes'),
                       ('geral', 'classificacao.classificar_regras', interval '30 minutes'),
                       ('geral', 'relevancia.avaliar', interval '40 minutes')) t(fila, tipo, depois);

  -- 3. Classificação (regra, sem IA) e datas de vigência.
  INSERT INTO classificacao.classificacao (id, item_id, numero, tipo, tributos, temas, vigencia_estado, origem,
                                           regras_versao, ator, criado_em)
  SELECT classificacao_id, item_id, 1, tipo,
         string_to_array((ARRAY['CBS,IBS', 'IBS', 'CBS', 'CBS,IBS,IS', 'transicao'])
                           [1 + pg_temp.vol_h('trib:' || chave) % 5], ','),
         temas,
         CASE WHEN vigencia IS NOT NULL THEN 'identificada'
              WHEN papel = 'oficial' AND relevancia IN ('alta', 'media') THEN 'nao_identificada'
              ELSE 'nao_aplicavel' END,
         'automatica', v_regras, v_ator, publicado_em + interval '30 minutes'
    FROM vol_item;

  INSERT INTO classificacao.data (classificacao_id, tipo_data, data, trecho, origem, regra)
  SELECT classificacao_id, 'vigencia', vigencia, 'Este ato entra em vigor em ' || to_char(vigencia, 'DD/MM/YYYY') || '.',
         'regra', v_regras
    FROM vol_item WHERE vigencia IS NOT NULL;

  -- 4. Relevância (camada 1, por regra) e o motivo principal.
  INSERT INTO relevancia.avaliacao (id, item_id, numero, papel, origem, gatilho, camada, relevancia_camada,
                                    relevancia_final, motivo_principal, justificativa, data_referencia,
                                    tipo_data_referencia, trecho_data, dias_ate_data, data_avaliacao,
                                    classificacao_id, regras_versao, ator, criado_em)
  SELECT avaliacao_id, item_id, 1, papel, 'regra', 'classificacao', '1', relevancia, relevancia,
         CASE WHEN trilha = 'zona_franca' THEN 'trilha_zona_franca'
              WHEN relevancia = 'nao_se_aplica' THEN 'sem_termos_da_reforma'
              WHEN vigencia IS NOT NULL AND vigencia - dia <= 90 THEN 'vigencia_proxima'
              ELSE 'vigencia_365d' END,
         'Avaliação fictícia do semeador de volume.',
         vigencia, CASE WHEN vigencia IS NOT NULL THEN 'vigencia' END,
         CASE WHEN vigencia IS NOT NULL THEN 'Este ato entra em vigor em ' || to_char(vigencia, 'DD/MM/YYYY') || '.' END,
         vigencia - dia, dia, classificacao_id, v_regras, v_ator, publicado_em + interval '40 minutes'
    FROM vol_item;

  INSERT INTO relevancia.motivo (avaliacao_id, ordem, codigo, detalhe, regra, data)
  SELECT a.id, 1, a.motivo_principal, 'Motivo fictício (semeador de volume).', v_regras, a.data_referencia
    FROM relevancia.avaliacao a JOIN vol_item i ON i.avaliacao_id = a.id;

  -- 5. Complementares: vínculo com um ato oficial anterior (metade das manchetes) e tramitação das proposições.
  INSERT INTO coleta.vinculo (item_origem_id, item_destino_id, motivo, captura_id, criado_em)
  SELECT m.item_id, o.item_id, 'mesma_chave', m.captura_id, m.publicado_em + interval '25 minutes'
    FROM vol_item m
    JOIN LATERAL (SELECT x.item_id FROM vol_item x
                   WHERE x.papel = 'oficial' AND x.dia < m.dia
                     AND x.n = 1 + pg_temp.vol_h('vinculo:' || m.chave) % p_oficiais_por_dia
                   ORDER BY x.dia DESC LIMIT 1) o ON true
   WHERE m.natureza = 'manchete' AND pg_temp.vol_h('temvinculo:' || m.chave) < 500;

  INSERT INTO coleta.evento_tramitacao (item_id, ocorrencia_id, id_externo, ocorrido_em, situacao, descricao,
                                        relevante, regra_versao, captura_id)
  SELECT i.item_id, i.ocorrencia_id, 'volume-' || e, i.publicado_em + make_interval(days => 2 * e),
         (ARRAY['Aguardando parecer', 'Pronta para pauta', 'Aprovada em plenário'])[e + pg_temp.vol_h('sit:' || i.chave) % 2],
         (ARRAY['Apresentação', 'Parecer do relator na comissão', 'Aprovação em plenário'])[e + pg_temp.vol_h('sit:' || i.chave) % 2],
         e = 2, v_regras, i.captura_id
    FROM vol_item i CROSS JOIN generate_series(1, 2) e
   WHERE i.natureza = 'proposicao';

  -- 6. Diagnóstico das oficiais alta/média: pedido, chamada de IA (fixa), diagnóstico, versão 1 e fundamento.
  CREATE TEMP TABLE vol_diag ON COMMIT DROP AS
  SELECT i.*, pg_temp.vol_id('pedido:' || i.chave) AS pedido_id, pg_temp.vol_id('diagnostico:' || i.chave) AS diag_id,
         pg_temp.vol_id('versao1:' || i.chave) AS versao1_id, pg_temp.vol_id('versao2:' || i.chave) AS versao2_id,
         i.publicado_em + interval '1 hour' AS pedido_em, i.publicado_em + interval '90 minutes' AS diag_em,
         (ARRAY['negativo', 'negativo', 'positivo', 'misto', 'neutro', 'a_avaliar'])[1 + i.h_efeito % 6] AS efeito,
         CASE WHEN i.vigencia IS NOT NULL AND i.vigencia - p_hoje <= 30 THEN 'alta'
              WHEN i.vigencia IS NOT NULL AND i.vigencia - p_hoje <= 90 THEN 'media' ELSE 'baixa' END AS urgencia,
         (ARRAY['baixo', 'medio', 'alto'])[1 + pg_temp.vol_h('esforco:' || i.chave) % 3] AS esforco,
         round(0.45 + (pg_temp.vol_h('conf:' || i.chave) % 50) / 100.0, 2) AS confianca,
         NULL::bigint AS chamada_id,
         CASE WHEN p_hoje - i.dia <= 3 THEN NULL
              WHEN i.h_rev < 750 THEN 'aprovado'
              WHEN i.h_rev < 800 THEN 'ajustado'
              WHEN i.h_rev < 880 THEN 'descartado' END AS decisao
    FROM vol_item i
   WHERE i.papel = 'oficial' AND i.relevancia IN ('alta', 'media');
  CREATE INDEX ON vol_diag (diag_id);

  INSERT INTO diagnostico.pedido (id, item_id, avaliacao_id, relevancia, motivo, referencia_sla_em, limite_sla_em,
                                  chave_trabalho, criado_em)
  SELECT pedido_id, item_id, avaliacao_id::text, relevancia, 'relevancia', pedido_em, pedido_em + interval '1 hour',
         'diagnostico:' || item_id || ':volume', pedido_em
    FROM vol_diag;

  WITH ins AS (
    INSERT INTO nucleo.ia_chamada (tarefa, adaptador, modelo, duracao_ms, resultado, parametros, criado_em)
    SELECT 'diagnostico', 'fixo', 'volume', 1200 + pg_temp.vol_h('dur:' || chave) * 20, 'valida',
           jsonb_build_object('volume', true, 'item_id', item_id), diag_em
      FROM vol_diag
    RETURNING id, parametros->>'item_id' AS item_id
  )
  UPDATE vol_diag d SET chamada_id = ins.id FROM ins WHERE ins.item_id = d.item_id::text;

  INSERT INTO nucleo.trabalho (fila, tipo, chave, payload, estado, tentativas, disponivel_em, criado_em, atualizado_em)
  SELECT 'ia', 'diagnostico.gerar', 'diagnostico:' || item_id || ':volume',
         jsonb_build_object('pedido_id', pedido_id, 'volume', true), 'concluido', 1, pedido_em, pedido_em, diag_em
    FROM vol_diag;

  INSERT INTO diagnostico.diagnostico (id, item_id, pedido_id, criado_em)
  SELECT diag_id, item_id, pedido_id, diag_em FROM vol_diag;

  INSERT INTO diagnostico.diagnostico_versao (
    id, diagnostico_id, numero, origem, conteudo, efeito, nivel, urgencia, esforco, confianca, baixa_confianca,
    requer_juridico, destaque_contrato, vigencia_pendente, data_referencia, rn19_aplicada, rn19_prazo_esgotado,
    tem_briefing, briefing_prazo_pendente, modelo, adaptador, ia_chamada_id, regras_versao, duracao_ms, tentativas,
    criado_em)
  SELECT d.versao1_id, d.diag_id, 1, 'ia',
         jsonb_build_object(
           'versao_registro', 1, 'efeito', d.efeito,
           'pendencias_avaliacao', CASE WHEN d.efeito = 'a_avaliar'
                                        THEN jsonb_build_array('Confirmar a aplicação às operações da empresa')
                                        ELSE '[]'::jsonb END,
           'como_afeta', 'Diagnóstico fictício do semeador de volume para medir o dashboard.',
           'o_que_fazer', jsonb_build_array(
             jsonb_build_object('acao', 'Revisar o impacto nos cadastros fiscais', 'area_sugerida', 'fiscal',
                                'esforco', d.esforco, 'prazo_sugerido_dias_da_vigencia', -15,
                                'prazo_sugerido_data', d.vigencia - 15, 'origem', 'ia', 'prazo_esgotado', false),
             jsonb_build_object('acao', 'Alinhar o ajuste com a área responsável', 'area_sugerida',
                                (ARRAY['fornecedor_sistema', 'contratos_e_precos', 'comercial', 'ti'])
                                  [1 + d.h_efeito % 4],
                                'esforco', d.esforco, 'prazo_sugerido_dias_da_vigencia', -5,
                                'prazo_sugerido_data', d.vigencia - 5, 'origem', 'ia', 'prazo_esgotado', false)),
           'como_contornar', '[]'::jsonb,
           'prioridade', jsonb_build_object('nivel', d.relevancia, 'urgencia', d.urgencia, 'esforco', d.esforco,
                                            'justificativa', 'Prioridade fictícia (semeador de volume).',
                                            'data_referencia', d.vigencia,
                                            'data_referencia_tipo', CASE WHEN d.vigencia IS NOT NULL THEN 'vigencia' END,
                                            'dias', d.vigencia - p_hoje),
           'fundamento', jsonb_build_array(jsonb_build_object('ordem', 1, 'item_id', d.item_id,
                                                              'trecho', 'Trecho fictício do ato.', 'pagina', NULL,
                                                              'fonte', d.fonte_codigo, 'documento_versao_id', NULL)),
           'confianca', d.confianca, 'baixa_confianca', d.confianca < 0.6, 'requer_juridico', false,
           'juridico', jsonb_build_object('origem', NULL, 'motivos', '[]'::jsonb, 'termos', '[]'::jsonb,
                                          'sugestao_ia', false, 'justificativa_ia', NULL, 'termos_versao', v_regras),
           'destaque_contrato', false, 'vigencia_pendente', d.vigencia IS NULL, 'briefing', NULL,
           'beneficios_afetados', '[]'::jsonb,
           'rn19', jsonb_build_object('aplicada', false, 'prazo_esgotado', false)),
         d.efeito, d.relevancia, d.urgencia, d.esforco, d.confianca, d.confianca < 0.6,
         false, false, d.vigencia IS NULL, d.vigencia, false, false, false, false,
         'volume', 'fixo', d.chamada_id, v_regras, 1200, 1, d.diag_em
    FROM vol_diag d;

  INSERT INTO diagnostico.fundamento (versao_id, ordem, item_id, fonte_codigo, papel, trecho)
  SELECT versao1_id, 1, item_id, fonte_codigo, 'oficial', 'Trecho fictício do ato.' FROM vol_diag;

  -- 7. Revisão: ajuste humano (versão 2) e decisão.
  INSERT INTO diagnostico.diagnostico_versao (
    id, diagnostico_id, numero, versao_anterior_id, origem, autor, justificativa, conteudo, efeito, nivel, urgencia,
    esforco, confianca, baixa_confianca, requer_juridico, destaque_contrato, vigencia_pendente, data_referencia,
    rn19_aplicada, rn19_prazo_esgotado, tem_briefing, briefing_prazo_pendente, regras_versao, criado_em)
  SELECT d.versao2_id, d.diag_id, 2, d.versao1_id, 'humano', 'admin.demo',
         'Ajuste fictício do semeador de volume.', v.conteudo, v.efeito, v.nivel, v.urgencia, v.esforco,
         v.confianca, v.baixa_confianca, false, false, v.vigencia_pendente, v.data_referencia, false, false, false,
         false, v_regras, d.diag_em + interval '2 days'
    FROM vol_diag d JOIN diagnostico.diagnostico_versao v ON v.id = d.versao1_id
   WHERE d.decisao = 'ajustado';

  INSERT INTO revisao.decisao (diagnostico_id, versao_decidida_id, item_id, decisao, justificativa, ator, decidido_em)
  SELECT diag_id, CASE WHEN decisao = 'ajustado' THEN versao2_id ELSE versao1_id END, item_id, decisao,
         'Decisão fictícia do semeador de volume.', 'admin.demo', diag_em + interval '2 days 1 hour'
    FROM vol_diag WHERE decisao IS NOT NULL;

  -- 8. Plano de ação: 2 ações por aprovado/ajustado; o status vem da idade e do prazo.
  CREATE TEMP TABLE vol_acao ON COMMIT DROP AS
  SELECT d.chave, j - 1 AS indice, pg_temp.vol_id('acao' || j || ':' || d.chave) AS acao_id,
         pg_temp.vol_id('acao' || j || 'v1:' || d.chave) AS v1_id, pg_temp.vol_id('acao' || j || 'v2:' || d.chave) AS v2_id,
         d.diag_id, CASE WHEN d.decisao = 'ajustado' THEN d.versao2_id ELSE d.versao1_id END AS versao_id, d.item_id,
         d.diag_em + interval '2 days 2 hours' AS criada_em,
         CASE WHEN j = 1 THEN 'fiscal'
              ELSE (ARRAY['fornecedor_sistema', 'contratos_e_precos', 'comercial', 'ti'])[1 + d.h_efeito % 4] END AS area,
         (ARRAY['admin.demo', 'fiscal.a', 'fiscal.b'])[1 + pg_temp.vol_h('acomp' || j || ':' || d.chave) % 3]
           AS acompanhante,
         d.dia + 10 + pg_temp.vol_h('prazo' || j || ':' || d.chave) % 50 AS prazo,
         d.esforco,
         pg_temp.vol_h('status' || j || ':' || d.chave) AS h_status
    FROM vol_diag d CROSS JOIN generate_series(1, 2) j
   WHERE d.decisao IN ('aprovado', 'ajustado');
  ALTER TABLE vol_acao ADD COLUMN status text;
  UPDATE vol_acao SET status = CASE
    WHEN prazo < p_hoje AND h_status < 850 THEN 'concluida'
    WHEN prazo < p_hoje AND h_status < 920 THEN 'cancelada'
    WHEN prazo < p_hoje THEN 'em_andamento'          -- atrasada: o prazo passou e não terminou
    WHEN p_hoje - criada_em::date > 7 AND h_status < 500 THEN 'em_andamento'
    ELSE 'a_fazer' END;

  INSERT INTO revisao.acao (id, diagnostico_id, diagnostico_versao_id, item_id, origem, indice_o_que_fazer,
                            exige_anexo, criada_por, criada_em)
  SELECT acao_id, diag_id, versao_id, item_id, 'ia', indice, false, 'admin.demo', criada_em FROM vol_acao;

  INSERT INTO revisao.acao_versao (id, acao_id, numero, descricao, executor_area, acompanhante, prazo, esforco, status,
                                   motivo, escolha, autor, criado_em)
  SELECT v1_id, acao_id, 1,
         CASE WHEN indice = 0 THEN 'Revisar o impacto nos cadastros fiscais' ELSE 'Alinhar o ajuste com a área responsável' END,
         area, acompanhante, prazo, esforco, 'a_fazer', 'criacao', 'ia', 'admin.demo', criada_em
    FROM vol_acao;

  INSERT INTO revisao.evidencia (acao_id, tipo, url, copia, descricao, autor, anexada_em)
  SELECT acao_id, 'link', 'https://volume.invalid/evidencia/' || acao_id, 'link_sem_copia',
         'Evidência fictícia do semeador de volume.', acompanhante, (least(prazo, p_hoje - 1) + time '12:00') AT TIME ZONE 'America/Sao_Paulo'
    FROM vol_acao WHERE status = 'concluida';

  INSERT INTO revisao.acao_versao (id, acao_id, numero, versao_anterior_id, descricao, executor_area, acompanhante,
                                   prazo, esforco, status, motivo, justificativa, escolha, autor, criado_em)
  SELECT v2_id, acao_id, 2, v1_id,
         CASE WHEN indice = 0 THEN 'Revisar o impacto nos cadastros fiscais' ELSE 'Alinhar o ajuste com a área responsável' END,
         area, acompanhante, prazo, esforco, status, 'status',
         CASE WHEN status IN ('concluida', 'cancelada') THEN 'Encerramento fictício do semeador de volume.' END,
         'ia', acompanhante, (least(prazo, p_hoje - 1) + time '12:00') AT TIME ZONE 'America/Sao_Paulo'
    FROM vol_acao WHERE status <> 'a_fazer';

  SELECT jsonb_build_object(
           'ja_semeado', false, 'desde', v_inicio, 'ate', p_hoje,
           'itens', (SELECT count(*) FROM vol_item),
           'oficiais', (SELECT count(*) FROM vol_item WHERE papel = 'oficial'),
           'complementares', (SELECT count(*) FROM vol_item WHERE papel = 'complementar'),
           'diagnosticos', (SELECT count(*) FROM vol_diag),
           'decisoes', (SELECT count(*) FROM vol_diag WHERE decisao IS NOT NULL),
           'acoes', (SELECT count(*) FROM vol_acao),
           'vigencias', (SELECT count(*) FROM vol_item WHERE vigencia IS NOT NULL))
    INTO r;
  RETURN r;
END
$fn$;
