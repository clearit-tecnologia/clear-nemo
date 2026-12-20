-- 0033 — Chatbot: texto arquivado nas fontes do histórico (spec 007 + spec 008 CA008-08; 20/12/2026). Executada
-- como painel_migracao. Não altera a 0031 (já aplicada em bancos locais).
--
-- PRESUMIDO(fis-d007-texto-href): cada citação de norma ganha `texto_href` = `/itens/{item}/texto?extracao={id}`
-- (o original HTML baixa como anexo; o usuário precisa de "Ler o texto"). O histórico passa a expor o item do
-- trecho (capítulo da LC 214 → item-capítulo) e a extração. Definição idêntica à da 0031, com as duas colunas
-- novas no fim (CREATE OR REPLACE VIEW só aceita colunas novas depois das existentes). As permissões da visão
-- (GRANT SELECT a painel_app; sem INSERT/UPDATE/DELETE) são mantidas pelo CREATE OR REPLACE.

CREATE OR REPLACE VIEW chatbot.historico_fonte AS
SELECT x.pergunta_id, x.posicao AS n, x.citado, t.origem, t.pagina,
       CASE WHEN t.origem = 'diagnostico' THEN di.titulo ELSE i.titulo END AS titulo,
       CASE WHEN t.origem = 'diagnostico' THEN 'Diagnóstico aprovado' ELSE o.fonte_nome END AS fonte_nome,
       CASE WHEN t.origem = 'diagnostico' THEN '/revisao/' || d.id::text ELSE '/itens/' || t.item_id::text END
         AS item_href,
       dv.id AS documento_versao_id, dv.numero AS versao_numero, dv.sha256 AS versao_sha256,
       doc.item_id AS documento_item_id,
       CASE WHEN t.origem = 'diagnostico' THEN dc.decidido_em ELSE coalesce(dv.capturado_em, o.capturado_em) END
         AS capturado_em,
       d.id AS diagnostico_id, dc.ator AS aprovado_por, dc.decidido_em AS aprovado_em,
       t.item_id, t.extracao_id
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
