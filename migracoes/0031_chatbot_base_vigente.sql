-- 0031 — Chatbot: base só com a versão vigente, diagnósticos aprovados, histórico próprio (spec 007; D007-02,
-- D007-03, D007-07, D007-21; lote 1 de 18/12/2026). Executada como painel_migracao.
--
-- As visões leem só TABELAS da 005/006 (`diagnostico.diagnostico`, `diagnostico_versao`, `fundamento`,
-- `revisao.decisao`), não as visões `diagnostico.vigente`/`situacao`, que mudam com as specs delas.
-- Números 0024 a 0029 estão reservados à 006; o executor aplica fora de ordem.

-- ---- D007-02: sinais de mercado saíram. A coluna fica (histórico de 5 anos, tabela imutável); daqui em diante só
-- lista vazia. NOT VALID: as linhas antigas da demo não são conferidas.
ALTER TABLE chatbot.resposta
  ADD CONSTRAINT resposta_sem_sinais CHECK (sinais = '[]'::jsonb) NOT VALID;
COMMENT ON COLUMN chatbot.resposta.sinais IS
  'Só histórico da demo de 01/12/2026. D007-02 (15/12/2026): fontes complementares fora; novas respostas gravam [].';

-- ---- trecho de diagnóstico aponta para a versão do diagnóstico (contrato da 006 estável) --------------------
ALTER TABLE chatbot.trecho
  ADD CONSTRAINT trecho_diagnostico_versao_fk
  FOREIGN KEY (diagnostico_versao_id) REFERENCES diagnostico.diagnostico_versao (id);
CREATE INDEX trecho_diagnostico_versao ON chatbot.trecho (diagnostico_versao_id)
  WHERE diagnostico_versao_id IS NOT NULL;
CREATE INDEX trecho_extracao ON chatbot.trecho (extracao_id) WHERE extracao_id IS NOT NULL;

-- ---- histórico próprio (D007-03): filtro por pessoa -------------------------------------------------------
CREATE INDEX pergunta_ator_idx ON chatbot.pergunta (ator_id, criado_em DESC);

-- ---- busca --------------------------------------------------------------------------------------------------
-- Normas (D007-21, CA007-16). A versão vigente é a maior versão COM extração bem-sucedida: versão nova ainda sem
-- texto (extração pendente ou falha) não tira a anterior da busca; a linha sai com `ha_versao_mais_nova_sem_texto`
-- e a busca registra isso no log.
-- * NT: a coleta cria um item por versão (chave `nt-<portal>:<aaaa.nnn>:v<versão>`, coleta/chaves.py). Itens com a
--   mesma chave sem o sufixo formam um grupo; só o de maior versão com texto é buscável. Trecho igual nas duas
--   versões é citado pela vigente.
-- * Documento com várias versões no mesmo item: só a maior versão com texto e, dela, a extração mais recente.
-- * Texto compilado com capítulos (LC 214): só o capítulo alterado é extraído em cada versão. O capítulo é vigente
--   se a última versão do documento tem capítulo com o mesmo rótulo e o mesmo `hash_normalizado`, e é citado com o
--   número dessa última versão. Capítulo removido sai. Capítulo alterado na última versão, mas ainda sem texto:
--   fica o texto anterior mais recente (com o aviso de versão mais nova sem texto).
-- * Texto só de metadados do item: só a extração com sucesso mais recente do item.
-- PRESUMIDO(fis-d007-25-versao-vigente): versão nova é sempre o documento completo; errata (versão que só traz as
-- mudanças) não é tratada.
--
-- Diagnósticos (CA007-05, CA007-08, D007-07): só a versão decidida como aprovado/ajustado; fundamento em item não
-- oficial tira o diagnóstico; descartado e aguardando revisão nunca entram (não há decisão aprovada).
-- PRESUMIDO(fis-d007-07-substituicao): o diagnóstico substituído (outro aponta para ele em
-- `substitui_diagnostico_id`, 0021) só sai da busca quando o substituto for aprovado ou ajustado; enquanto o
-- substituto aguarda revisão, ou se for descartado, o anterior continua.
--
-- `fatiador_versao` sai na visão: a busca filtra pela versão do fatiador da configuração vigente.
DROP VIEW chatbot.trecho_buscavel;
CREATE VIEW chatbot.trecho_buscavel AS
WITH ext_ok AS (
  SELECT e.id, e.item_id, e.capitulo_versao_id, coalesce(e.documento_versao_id, cv.documento_versao_id) AS dv_id
    FROM classificacao.extracao e
    LEFT JOIN coleta.capitulo_versao cv ON cv.id = e.capitulo_versao_id
   WHERE e.resultado = 'sucesso' AND e.texto_sha256 IS NOT NULL
),
nt AS (
  SELECT i.id, regexp_replace(i.chave_canonica, ':v[0-9.]+$', '') AS grupo,
         string_to_array(substring(i.chave_canonica FROM ':v([0-9]+(?:\.[0-9]+)*)$'), '.')::int[] AS versao,
         EXISTS (SELECT 1 FROM ext_ok x WHERE x.item_id = i.id) AS com_texto
    FROM coleta.item i
   WHERE i.papel = 'oficial' AND i.chave_canonica ~ '^nt-[a-z0-9]+:[0-9]{4}\.[0-9]{3}:v[0-9]+(\.[0-9]+)*$'
),
nt_vigente AS (
  SELECT DISTINCT ON (grupo) grupo, id, versao FROM nt WHERE com_texto ORDER BY grupo, versao DESC, id
),
nt_situacao AS (
  SELECT nt.id, nt.id = v.id AS vigente,
         EXISTS (SELECT 1 FROM nt n2 WHERE n2.grupo = nt.grupo AND n2.versao > v.versao AND NOT n2.com_texto)
           AS mais_nova_sem_texto
    FROM nt JOIN nt_vigente v ON v.grupo = nt.grupo
),
doc_vigente AS (
  SELECT DISTINCT ON (dv.documento_id) dv.documento_id, dv.id AS dv_id, dv.numero
    FROM coleta.documento_versao dv
   WHERE EXISTS (SELECT 1 FROM ext_ok x WHERE x.dv_id = dv.id AND x.capitulo_versao_id IS NULL)
   ORDER BY dv.documento_id, dv.numero DESC
),
norma_doc AS (
  SELECT DISTINCT ON (x.item_id, x.dv_id) x.id AS extracao_id, x.dv_id,
         EXISTS (SELECT 1 FROM coleta.documento_versao n
                  WHERE n.documento_id = d.documento_id AND n.numero > d.numero) AS mais_nova_sem_texto
    FROM ext_ok x JOIN doc_vigente d ON d.dv_id = x.dv_id
   WHERE x.capitulo_versao_id IS NULL
   ORDER BY x.item_id, x.dv_id, x.id DESC
),
norma_meta AS (
  SELECT x.id AS extracao_id, NULL::bigint AS dv_id, false AS mais_nova_sem_texto
    FROM ext_ok x
   WHERE x.dv_id IS NULL AND x.capitulo_versao_id IS NULL
     AND NOT EXISTS (SELECT 1 FROM ext_ok y WHERE y.item_id = x.item_id AND y.id > x.id)
),
cap_ultima AS (
  SELECT DISTINCT ON (dv.documento_id) dv.documento_id, dv.id AS dv_id
    FROM coleta.documento_versao dv
   WHERE EXISTS (SELECT 1 FROM coleta.capitulo_versao c WHERE c.documento_versao_id = dv.id)
   ORDER BY dv.documento_id, dv.numero DESC
),
cap_ext AS (
  SELECT DISTINCT ON (dv.documento_id, cv.rotulo, cv.hash_normalizado)
         x.id AS extracao_id, dv.documento_id, cv.rotulo, cv.hash_normalizado
    FROM ext_ok x
    JOIN coleta.capitulo_versao cv ON cv.id = x.capitulo_versao_id
    JOIN coleta.documento_versao dv ON dv.id = cv.documento_versao_id
   ORDER BY dv.documento_id, cv.rotulo, cv.hash_normalizado, x.id DESC
),
cap_situacao AS (
  SELECT ce.extracao_id, ce.documento_id, ce.rotulo, ce.hash_normalizado, u.dv_id AS ultima_dv_id,
         ul.hash_normalizado AS hash_na_ultima,
         EXISTS (SELECT 1 FROM cap_ext o WHERE o.documento_id = ce.documento_id AND o.rotulo = ce.rotulo
                    AND o.hash_normalizado = ul.hash_normalizado) AS ultima_tem_texto,
         (SELECT dv.id FROM coleta.capitulo_versao c JOIN coleta.documento_versao dv ON dv.id = c.documento_versao_id
           WHERE dv.documento_id = ce.documento_id AND c.rotulo = ce.rotulo AND c.hash_normalizado = ce.hash_normalizado
           ORDER BY dv.numero DESC LIMIT 1) AS ultima_aparicao_dv_id
    FROM cap_ext ce
    JOIN cap_ultima u ON u.documento_id = ce.documento_id
    LEFT JOIN coleta.capitulo_versao ul ON ul.documento_versao_id = u.dv_id AND ul.rotulo = ce.rotulo
),
norma_cap AS (
  SELECT extracao_id, ultima_dv_id AS dv_id, false AS mais_nova_sem_texto
    FROM cap_situacao WHERE hash_na_ultima = hash_normalizado
  UNION ALL
  SELECT f.extracao_id, f.ultima_aparicao_dv_id, true
    FROM (SELECT s.extracao_id, s.ultima_aparicao_dv_id,
                 row_number() OVER (PARTITION BY s.documento_id, s.rotulo
                                    ORDER BY dv.numero DESC, s.extracao_id DESC) AS ordem
            FROM cap_situacao s JOIN coleta.documento_versao dv ON dv.id = s.ultima_aparicao_dv_id
           WHERE s.hash_na_ultima IS NOT NULL AND s.hash_na_ultima <> s.hash_normalizado
             AND NOT s.ultima_tem_texto) f
   WHERE f.ordem = 1
),
norma AS (
  SELECT * FROM norma_doc UNION ALL SELECT * FROM norma_meta UNION ALL SELECT * FROM norma_cap
)
SELECT t.id, t.origem, t.item_id, t.extracao_id, dv.id AS documento_versao_id, t.pagina, t.ordem, t.rotulo, t.texto,
       t.texto_sha256, t.tsv, i.titulo, o.fonte_nome, coalesce(dv.capturado_em, o.capturado_em) AS capturado_em,
       '/itens/' || t.item_id::text AS url,
       dv.numero AS versao_numero, dv.sha256 AS versao_sha256, doc.item_id AS documento_item_id,
       NULL::uuid AS diagnostico_id, NULL::uuid AS diagnostico_versao_id,
       NULL::text AS aprovado_por, NULL::timestamptz AS aprovado_em,
       n.mais_nova_sem_texto OR coalesce(ns.mais_nova_sem_texto, false) AS ha_versao_mais_nova_sem_texto,
       t.fatiador_versao
  FROM norma n
  JOIN chatbot.trecho t ON t.extracao_id = n.extracao_id AND t.origem = 'norma'
  JOIN coleta.item i ON i.id = t.item_id AND i.papel = 'oficial'
  LEFT JOIN nt_situacao ns ON ns.id = t.item_id
  LEFT JOIN coleta.documento_versao dv ON dv.id = n.dv_id
  LEFT JOIN coleta.documento doc ON doc.id = dv.documento_id
  LEFT JOIN LATERAL (
    SELECT fv.nome AS fonte_nome, oc.capturado_em
      FROM coleta.ocorrencia oc JOIN coleta.fonte_versao fv ON fv.id = oc.fonte_versao_id
     WHERE oc.item_id = t.item_id
     ORDER BY oc.capturado_em DESC, oc.id DESC
     LIMIT 1) o ON true
 WHERE coalesce(ns.vigente, true)
UNION ALL
SELECT t.id, t.origem, t.item_id, NULL::bigint, NULL::bigint, t.pagina, t.ordem, t.rotulo, t.texto,
       t.texto_sha256, t.tsv, i.titulo, 'Diagnóstico aprovado'::text, dc.decidido_em,
       '/revisao/' || d.id::text,
       NULL::integer, NULL::text, NULL::uuid,
       d.id, v.id, dc.ator, dc.decidido_em, false, t.fatiador_versao
  FROM chatbot.trecho t
  JOIN diagnostico.diagnostico_versao v ON v.id = t.diagnostico_versao_id
  JOIN diagnostico.diagnostico d ON d.id = v.diagnostico_id
  JOIN revisao.decisao dc ON dc.diagnostico_id = d.id AND dc.versao_decidida_id = v.id
                         AND dc.decisao IN ('aprovado', 'ajustado')
  JOIN coleta.item i ON i.id = d.item_id AND i.papel = 'oficial'
 WHERE t.origem = 'diagnostico'
   AND NOT EXISTS (SELECT 1 FROM diagnostico.diagnostico n
                     JOIN revisao.decisao nd ON nd.diagnostico_id = n.id AND nd.decisao IN ('aprovado', 'ajustado')
                    WHERE n.substitui_diagnostico_id = d.id)
   AND NOT EXISTS (SELECT 1 FROM diagnostico.fundamento f JOIN coleta.item fi ON fi.id = f.item_id
                    WHERE f.versao_id = v.id AND (f.papel <> 'oficial' OR fi.papel <> 'oficial'));

-- ---- histórico (D007-03): colunas novas no fim (CREATE OR REPLACE só aceita colunas no fim) ------------------
CREATE OR REPLACE VIEW chatbot.historico AS
SELECT p.id, p.criado_em, p.origem, p.ator_nome, p.perfil, p.texto AS pergunta, r.resultado,
       (SELECT count(*) FROM chatbot.recuperado x WHERE x.pergunta_id = p.id AND x.citado)::integer AS n_citacoes,
       p.ator_id, p.mascaras, r.mensagens_fixas, r.frases, r.link_svrs, r.modelo, r.prompt_versao, r.schema_versao,
       r.config_sha256, r.geracao_id
  FROM chatbot.pergunta p
  LEFT JOIN chatbot.resposta r ON r.pergunta_id = p.id;

-- Fontes de cada pergunta, lidas das tabelas (não de `trecho_buscavel`): a versão antiga da norma e o diagnóstico
-- substituído continuam no histórico e na auditoria (D007-07). Sem o texto do trecho.
CREATE VIEW chatbot.historico_fonte AS
SELECT x.pergunta_id, x.posicao AS n, x.citado, t.origem, t.pagina,
       CASE WHEN t.origem = 'diagnostico' THEN di.titulo ELSE i.titulo END AS titulo,
       CASE WHEN t.origem = 'diagnostico' THEN 'Diagnóstico aprovado' ELSE o.fonte_nome END AS fonte_nome,
       CASE WHEN t.origem = 'diagnostico' THEN '/revisao/' || d.id::text ELSE '/itens/' || t.item_id::text END
         AS item_href,
       dv.id AS documento_versao_id, dv.numero AS versao_numero, dv.sha256 AS versao_sha256,
       doc.item_id AS documento_item_id,
       CASE WHEN t.origem = 'diagnostico' THEN dc.decidido_em ELSE coalesce(dv.capturado_em, o.capturado_em) END
         AS capturado_em,
       d.id AS diagnostico_id, dc.ator AS aprovado_por, dc.decidido_em AS aprovado_em
  FROM chatbot.recuperado x
  JOIN chatbot.trecho t ON t.id = x.trecho_id
  JOIN coleta.item i ON i.id = t.item_id
  LEFT JOIN classificacao.extracao e ON e.id = t.extracao_id
  LEFT JOIN coleta.capitulo_versao cv ON cv.id = e.capitulo_versao_id
  LEFT JOIN coleta.documento_versao dv ON dv.id = coalesce(e.documento_versao_id, cv.documento_versao_id)
  LEFT JOIN coleta.documento doc ON doc.id = dv.documento_id
  LEFT JOIN diagnostico.diagnostico_versao v ON v.id = t.diagnostico_versao_id
  LEFT JOIN diagnostico.diagnostico d ON d.id = v.diagnostico_id
  LEFT JOIN coleta.item di ON di.id = d.item_id
  LEFT JOIN revisao.decisao dc ON dc.diagnostico_id = d.id AND dc.versao_decidida_id = v.id
  LEFT JOIN LATERAL (
    SELECT fv.nome AS fonte_nome, oc.capturado_em
      FROM coleta.ocorrencia oc JOIN coleta.fonte_versao fv ON fv.id = oc.fonte_versao_id
     WHERE oc.item_id = t.item_id
     ORDER BY oc.capturado_em DESC, oc.id DESC
     LIMIT 1) o ON t.origem = 'norma';

GRANT SELECT ON chatbot.trecho_buscavel, chatbot.historico, chatbot.historico_fonte TO painel_app;

-- O ALTER DEFAULT PRIVILEGES da 0020 dá INSERT também às visões novas; as simples são atualizáveis.
DO $$
DECLARE v record;
BEGIN
  FOR v IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'chatbot' AND c.relkind IN ('v', 'm') LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON chatbot.%I FROM painel_app', v.relname);
  END LOOP;
END $$;
