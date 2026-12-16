-- 0021 — Marca de substituição de diagnóstico (spec 005; D006-28, D006-29, D008-12; plano 009 §6.2).
-- Formato combinado com o Kaike e a Ágatha em 15/12/2026: `substitui_diagnostico_id` (uuid, opcional) aponta para o
-- diagnóstico anterior do mesmo item, em qualquer estado. Quem decide o que fazer com isso é quem lê: a 006 prioriza
-- e avisa só quando o anterior estava aprovado ou ajustado (D006-28); a 008 e a 009 seguem a mesma regra; a 007 tira
-- o substituído da base.
--
-- O preenchimento fica no banco (gatilho BEFORE INSERT), para valer em qualquer caminho de gravação (serviço da 005,
-- semente da demo). Diagnósticos gravados antes desta migração ficam com o campo nulo: as tabelas são imutáveis e,
-- até aqui, só há dados de demonstração.

ALTER TABLE diagnostico.diagnostico
  ADD COLUMN substitui_diagnostico_id uuid REFERENCES diagnostico.diagnostico (id),
  ADD CONSTRAINT diagnostico_nao_substitui_a_si CHECK (substitui_diagnostico_id IS DISTINCT FROM id);

CREATE INDEX diagnostico_substitui_idx ON diagnostico.diagnostico (substitui_diagnostico_id)
  WHERE substitui_diagnostico_id IS NOT NULL;

-- Sem valor informado: o diagnóstico mais recente do mesmo item. Com valor: tem de ser de um diagnóstico do mesmo
-- item. O lock por item evita que dois diagnósticos simultâneos apontem para o mesmo anterior.
CREATE FUNCTION diagnostico.preencher_substituicao() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE item_anterior uuid;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('diagnostico.substituicao:' || NEW.item_id::text, 0));
  IF NEW.substitui_diagnostico_id IS NULL THEN
    SELECT d.id INTO NEW.substitui_diagnostico_id
      FROM diagnostico.diagnostico d
     WHERE d.item_id = NEW.item_id
     ORDER BY d.criado_em DESC, d.id DESC
     LIMIT 1;
  ELSE
    SELECT d.item_id INTO item_anterior FROM diagnostico.diagnostico d WHERE d.id = NEW.substitui_diagnostico_id;
    IF item_anterior IS DISTINCT FROM NEW.item_id THEN
      RAISE EXCEPTION 'O diagnóstico % não é do item %; só substitui diagnóstico do mesmo item',
        NEW.substitui_diagnostico_id, NEW.item_id
        USING ERRCODE = 'P0002';
    END IF;
  END IF;
  RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION diagnostico.preencher_substituicao() FROM PUBLIC;
CREATE TRIGGER diagnostico_substituicao BEFORE INSERT ON diagnostico.diagnostico
  FOR EACH ROW EXECUTE FUNCTION diagnostico.preencher_substituicao();

-- Visões: mesma definição (0016 e 0017), com a coluna nova no fim (CREATE OR REPLACE só aceita colunas no fim).
CREATE OR REPLACE VIEW diagnostico.vigente AS
SELECT DISTINCT ON (d.item_id)
  d.item_id, d.pedido_id, p.relevancia, p.linha_de_base, v.*,
  EXISTS (SELECT 1 FROM diagnostico.diagnostico_versao x
           WHERE x.diagnostico_id = d.id AND x.adaptador = 'fixo') AS demo,
  d.substitui_diagnostico_id
FROM diagnostico.diagnostico d
JOIN diagnostico.pedido p ON p.id = d.pedido_id
JOIN diagnostico.diagnostico_versao v ON v.diagnostico_id = d.id
ORDER BY d.item_id, d.criado_em DESC, v.numero DESC;

CREATE OR REPLACE VIEW diagnostico.situacao AS
SELECT p.id AS pedido_id, p.item_id, p.relevancia, p.motivo, p.criado_em, p.referencia_sla_em, p.limite_sla_em,
       d.id AS diagnostico_id,
       CASE
         WHEN d.id IS NOT NULL THEN 'gerado'
         WHEN t.estado = 'falhou' THEN 'falhou'
         WHEN t.estado = 'em_execucao' THEN 'em_execucao'
         ELSE 'na_fila'
       END AS etapa,
       CASE WHEN d.id IS NOT NULL THEN
         coalesce((SELECT r.decisao FROM revisao.decisao r WHERE r.diagnostico_id = d.id), 'aguardando_revisao')
       END AS estado_revisao,
       (SELECT count(*) FROM diagnostico.descarte x WHERE x.pedido_id = p.id AND x.escopo = 'saida')::integer
         AS descartes,
       d.substitui_diagnostico_id
FROM diagnostico.pedido p
LEFT JOIN diagnostico.diagnostico d ON d.pedido_id = p.id
LEFT JOIN nucleo.trabalho t ON t.chave = p.chave_trabalho;
