-- 0023 — Leitura do dashboard com 12 meses (spec 008, T11; CA008-16; ADR-91: consultas diretas, sem visão
-- materializada). Muda só a FORMA de quatro visões de leitura; as colunas e o resultado são os mesmos.
--
-- Visões de outras features, com OK dos donos em 16/12/2026: relevancia.vigente e relevancia.feed (spec 004,
-- Rachel); classificacao.vigente e classificacao.item_situacao (spec 002, Kaike).
--
-- Medido em 16/12/2026 com `painel dev semear --meses 12` (D008-14: 14.355 itens, 44.675 trabalhos concluídos na
-- fila), 16 vCPU: a página inicial passou de 1,46 s para 0,72 s de banco (42 consultas); /prioridades de 301 para
-- 121 ms; /vigencias de 226 para 106 ms; /zona-franca de 178 para 119 ms. Só com a parte da 004, a página inicial
-- ficaria em 0,96 s. Equivalência conferida linha a linha (md5 das 8 visões afetadas, com itens em avaliação,
-- segunda versão, falha de LLM e trabalho sem item_id) e coberta por tests/integracao/test_leitura_dashboard.py.
--
-- 1. `vigente` por anti-junção em vez de DISTINCT ON: o filtro de quem lê (relevância, papel, data) desce até a
--    tabela e as estatísticas valem. Com DISTINCT ON o planejador estimava ~1 linha e varria coleta.item a cada
--    linha (541 mil linhas descartadas numa consulta das Prioridades).
-- 2. relevancia.feed: fonte, URL, nome da fonte e detalhe do motivo viram subconsultas escalares (só calculadas
--    quando a coluna é lida; o LEFT JOIN LATERAL rodava em toda linha). `em_avaliacao` lê uma vez o conjunto de
--    trabalhos ativos (IN sem correlação) em vez de um EXISTS por linha numa fila que só cresce.
-- 3. classificacao.item_situacao: os agregados da fila ignoram trabalhos concluídos, que não entram em nenhum deles
--    (aguardando = pendente/em execução; falhas = falhou); a leitura deixa de crescer com o histórico.

-- relevancia.vigente: a última avaliação de cada item, por anti-junção (o filtro desce até a tabela).
CREATE OR REPLACE VIEW relevancia.vigente AS
SELECT a.*
  FROM relevancia.avaliacao a
 WHERE NOT EXISTS (SELECT 1 FROM relevancia.avaliacao b WHERE b.item_id = a.item_id AND b.numero > a.numero);

CREATE OR REPLACE VIEW relevancia.feed AS
WITH hoje AS (SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date AS d)
SELECT v.id AS avaliacao_id, v.item_id, v.numero, i.titulo, i.papel, i.natureza, i.trilha, i.publicado_em,
       i.linha_de_base,
       (SELECT o.fonte_codigo FROM coleta.ocorrencia o WHERE o.item_id = i.id ORDER BY o.id LIMIT 1) AS fonte_codigo,
       (SELECT o.url FROM coleta.ocorrencia o WHERE o.item_id = i.id ORDER BY o.id LIMIT 1) AS url_fonte,
       (SELECT fv.nome FROM coleta.fonte_vigente fv
         WHERE fv.fonte_codigo = (SELECT o.fonte_codigo FROM coleta.ocorrencia o WHERE o.item_id = i.id
                                   ORDER BY o.id LIMIT 1)) AS fonte_nome,
       v.relevancia_final AS relevancia, v.relevancia_camada, v.camada, v.origem, v.gatilho, v.motivo_principal,
       (SELECT m.detalhe FROM relevancia.motivo m WHERE m.avaliacao_id = v.id AND m.codigo = v.motivo_principal
         ORDER BY m.ordem LIMIT 1) AS motivo_detalhe,
       (SELECT m.termo FROM relevancia.motivo m WHERE m.avaliacao_id = v.id AND m.codigo = v.motivo_principal
         ORDER BY m.ordem LIMIT 1) AS motivo_termo,
       v.justificativa,
       v.data_referencia, v.tipo_data_referencia AS tipo_data, v.trecho_data, v.estrutural,
       v.data_referencia - h.d AS dias_ate_data,
       c.tipo AS tipo_item, c.temas, c.tributos,
       ARRAY(SELECT x.codigo FROM relevancia.motivo x WHERE x.avaliacao_id = v.id ORDER BY x.ordem) AS motivos,
       (v.data_referencia < h.d
        AND EXISTS (SELECT 1 FROM relevancia.motivo x
                     WHERE x.avaliacao_id = v.id
                       AND x.codigo IN ('vigencia_proxima', 'alteracao_vigencia_90d', 'vigencia_365d')))
         AS prazo_vencido,
       (i.papel = 'complementar' AND v.motivo_principal = 'trilha_zona_franca') AS sinal_buscar_ato,
       (v.gatilho = 'reavaliacao_diaria') AS reavaliacao_diaria,
       -- sem correlação: o conjunto (pequeno) de trabalhos ativos é lido uma vez, pelos índices parciais por estado;
       -- `payload ? 'item_id'` evita NULL no IN (o EXISTS antigo dava false)
       (v.item_id::text IN (SELECT t.payload->>'item_id' FROM nucleo.trabalho t
                             WHERE t.tipo LIKE 'relevancia.%' AND t.estado IN ('pendente', 'em_execucao')
                               AND t.payload ? 'item_id'))
         AS em_avaliacao,
       v.criado_em AS avaliado_em
  FROM relevancia.vigente v
  JOIN coleta.item i ON i.id = v.item_id
  JOIN classificacao.classificacao c ON c.id = v.classificacao_id
 CROSS JOIN hoje h;

CREATE OR REPLACE VIEW classificacao.item_situacao AS
WITH trab AS (
  SELECT (payload->>'item_id')::uuid AS item_id,
         bool_or(estado IN ('pendente', 'em_execucao')) AS aguardando,
         bool_or(estado = 'falhou' AND tipo = 'classificacao.classificar_llm') AS llm_falhou,
         max(ultima_causa) FILTER (WHERE estado = 'falhou') AS ultima_falha
  FROM nucleo.trabalho
 -- concluído não entra em nenhum dos três agregados; sem ele, a leitura não cresce com o histórico da fila
 WHERE estado IN ('pendente', 'em_execucao', 'falhou') AND tipo LIKE 'classificacao.%' AND payload ? 'item_id'
  GROUP BY 1
),
extr AS (
  SELECT DISTINCT ON (item_id) item_id, resultado, tipo_falha FROM classificacao.extracao ORDER BY item_id, id DESC
)
SELECT i.id AS item_id, i.linha_de_base,
  CASE
    WHEN coalesce(t.aguardando, false) THEN 'aguardando'
    WHEN e.resultado = 'falha' THEN 'extracao_falhou'
    WHEN v.id IS NULL AND coalesce(t.llm_falhou, false) THEN 'classificacao_pendente'
    WHEN v.vigencia_estado = 'nao_identificada' THEN 'vigencia_nao_identificada'
    WHEN v.id IS NOT NULL THEN 'classificada'
    ELSE 'aguardando'
  END AS situacao,
  coalesce(t.ultima_falha, e.tipo_falha) AS ultima_falha
FROM coleta.item i
LEFT JOIN classificacao.vigente v ON v.item_id = i.id
LEFT JOIN trab t ON t.item_id = i.id
LEFT JOIN extr e ON e.item_id = i.id;


-- A classificação vigente de cada item, por anti-junção (o filtro desce até a tabela).
CREATE OR REPLACE VIEW classificacao.vigente AS
SELECT c.*
  FROM classificacao.classificacao c
 WHERE NOT EXISTS (SELECT 1 FROM classificacao.classificacao d WHERE d.item_id = c.item_id AND d.numero > c.numero);

-- As `vigente` agora são visões simples (atualizáveis pelo PostgreSQL): o app continua só com leitura.
REVOKE INSERT, UPDATE, DELETE ON relevancia.vigente, classificacao.vigente FROM painel_app;
