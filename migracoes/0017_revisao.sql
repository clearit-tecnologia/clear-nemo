-- 0017 — Schema revisao (spec 006, plano 006 §5 + adendo de 30/11/2026). Executada como painel_migracao.
--
-- Decisão imutável por diagnóstico (D006-02, D006-08), ações com histórico imutável (`acao_versao`), evidências
-- (arquivo com SHA-256 em `nucleo.arquivo` ou link https sem cópia, D006-05/D006-11) e a Sugestão da IA sobre a
-- ordem de início (D006-13: só recomendação). Todas as tabelas são imutáveis: corrigir = nova versão.
-- Redefine `diagnostico.situacao` (0016) só na expressão de `estado_revisao`.

CREATE SCHEMA revisao;
GRANT USAGE ON SCHEMA revisao TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA revisao GRANT SELECT, INSERT ON TABLES TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA revisao GRANT USAGE, SELECT ON SEQUENCES TO painel_app;

-- ---- decisão: no máximo uma por diagnóstico; `aguardando_revisao` = ausência de linha ------------------
CREATE TABLE revisao.decisao (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  diagnostico_id     uuid NOT NULL UNIQUE REFERENCES diagnostico.diagnostico (id),
  versao_decidida_id uuid NOT NULL REFERENCES diagnostico.diagnostico_versao (id),
  item_id            uuid NOT NULL REFERENCES coleta.item (id),
  decisao            text NOT NULL CHECK (decisao IN ('aprovado', 'ajustado', 'descartado')),
  justificativa      text NOT NULL CHECK (length(btrim(justificativa)) >= 10 AND length(justificativa) <= 1000),
  ator               text NOT NULL CHECK (length(btrim(ator)) > 0),
  ator_id            text,
  decidido_em        timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('revisao.decisao');

-- A versão decidida é do próprio diagnóstico; `ajustado` aponta para uma versão humana (ADR-61).
CREATE FUNCTION revisao.validar_decisao() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v record;
BEGIN
  SELECT diagnostico_id, origem INTO v FROM diagnostico.diagnostico_versao WHERE id = NEW.versao_decidida_id;
  IF v.diagnostico_id IS DISTINCT FROM NEW.diagnostico_id THEN
    RAISE EXCEPTION 'A versão decidida não pertence ao diagnóstico' USING ERRCODE = 'P0002';
  END IF;
  IF NEW.decisao = 'ajustado' AND v.origem <> 'humano' THEN
    RAISE EXCEPTION 'Decisão "ajustado" exige a versão humana do ajuste' USING ERRCODE = 'P0002';
  END IF;
  RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION revisao.validar_decisao() FROM PUBLIC;
CREATE TRIGGER decisao_valida BEFORE INSERT ON revisao.decisao
  FOR EACH ROW EXECUTE FUNCTION revisao.validar_decisao();

-- ---- ação (entidade estável) ------------------------------------------------------------------------
CREATE TABLE revisao.acao (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  diagnostico_id        uuid NOT NULL REFERENCES diagnostico.diagnostico (id),
  diagnostico_versao_id uuid NOT NULL REFERENCES diagnostico.diagnostico_versao (id),
  item_id               uuid NOT NULL REFERENCES coleta.item (id),
  origem                text NOT NULL CHECK (origem IN ('ia', 'regra_rn16', 'regra_rn19', 'humano')),
  indice_o_que_fazer    integer CHECK (indice_o_que_fazer >= 0),
  exige_anexo           boolean NOT NULL,
  criada_por            text NOT NULL CHECK (length(btrim(criada_por)) > 0),
  criada_em             timestamptz NOT NULL DEFAULT now(),
  CHECK (exige_anexo = (origem = 'regra_rn16')),           -- RN16: a manifestação do jurídico é arquivo
  CHECK (origem = 'regra_rn16' OR origem = 'humano' OR indice_o_que_fazer IS NOT NULL)
);
CREATE INDEX acao_diagnostico_idx ON revisao.acao (diagnostico_id);
-- Uma ação por regra e por item de `o_que_fazer` em cada diagnóstico (geração repetida ou concorrente → erro).
CREATE UNIQUE INDEX acao_regra_unica ON revisao.acao (diagnostico_id, origem)
  WHERE origem IN ('regra_rn16', 'regra_rn19');
CREATE UNIQUE INDEX acao_indice_unico ON revisao.acao (diagnostico_id, indice_o_que_fazer)
  WHERE indice_o_que_fazer IS NOT NULL;
SELECT nucleo.tornar_imutavel('revisao.acao');

-- RN15 / CA006-05: sem aprovação (aprovado ou ajustado) da versão de origem, não há ação.
CREATE FUNCTION revisao.exigir_aprovacao() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM revisao.decisao d
                  WHERE d.diagnostico_id = NEW.diagnostico_id
                    AND d.decisao IN ('aprovado', 'ajustado')
                    AND d.versao_decidida_id = NEW.diagnostico_versao_id) THEN
    RAISE EXCEPTION 'Ação só pode ser criada a partir de diagnóstico aprovado' USING ERRCODE = 'P0002';
  END IF;
  RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION revisao.exigir_aprovacao() FROM PUBLIC;
CREATE TRIGGER acao_exige_aprovacao BEFORE INSERT ON revisao.acao
  FOR EACH ROW EXECUTE FUNCTION revisao.exigir_aprovacao();

-- ---- evidência: arquivo (SHA-256) ou link https sem cópia ---------------------------------------------
CREATE TABLE revisao.evidencia (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  acao_id        uuid NOT NULL REFERENCES revisao.acao (id),
  tipo           text NOT NULL CHECK (tipo IN ('arquivo', 'link')),
  arquivo_sha256 text REFERENCES nucleo.arquivo (sha256),
  nome_original  text CHECK (nome_original IS NULL OR length(nome_original) BETWEEN 1 AND 200),
  tipo_mime      text,
  tamanho        bigint CHECK (tamanho IS NULL OR tamanho > 0),
  url            text CHECK (url IS NULL OR (url ~ '^https://[^[:space:]]+$' AND length(url) <= 2000)),
  copia          text CHECK (copia IS NULL OR copia = 'link_sem_copia'),        -- D006-11 (demo)
  antivirus      text CHECK (antivirus IS NULL OR antivirus = 'sem_verificacao'), -- PRESUMIDO(ti-antivirus)
  descricao      text NOT NULL CHECK (length(btrim(descricao)) > 0 AND length(descricao) <= 1000),
  autor          text NOT NULL CHECK (length(btrim(autor)) > 0),
  autor_id       text,
  anexada_em     timestamptz NOT NULL DEFAULT now(),
  CHECK ((tipo = 'arquivo') = (arquivo_sha256 IS NOT NULL)),
  CHECK ((tipo = 'link') = (url IS NOT NULL)),
  CHECK (tipo <> 'arquivo' OR (nome_original IS NOT NULL AND antivirus IS NOT NULL)),
  CHECK (tipo <> 'link' OR copia IS NOT NULL)
);
CREATE INDEX evidencia_acao_idx ON revisao.evidencia (acao_id, anexada_em);
SELECT nucleo.tornar_imutavel('revisao.evidencia');

-- ---- versões da ação: toda mudança é uma nova linha ----------------------------------------------------
CREATE TABLE revisao.acao_versao (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  acao_id            uuid NOT NULL REFERENCES revisao.acao (id),
  numero             integer NOT NULL CHECK (numero >= 1),
  versao_anterior_id uuid REFERENCES revisao.acao_versao (id),
  descricao          text NOT NULL CHECK (length(btrim(descricao)) > 0 AND length(descricao) <= 1000),
  executor_area      text NOT NULL CHECK (executor_area IN ('fiscal', 'fornecedor_sistema', 'juridico',
                                                            'contratos_e_precos', 'comercial', 'ti', 'outra')),
  executor_nome      text CHECK (executor_nome IS NULL OR length(btrim(executor_nome)) BETWEEN 1 AND 200),
  acompanhante       text NOT NULL CHECK (length(btrim(acompanhante)) > 0),  -- PRESUMIDO(fis-d006-01)
  prazo              date NOT NULL,
  esforco            text NOT NULL CHECK (esforco IN ('baixo', 'medio', 'alto')),
  status             text NOT NULL CHECK (status IN ('a_fazer', 'em_andamento', 'concluida', 'cancelada')),
  motivo             text NOT NULL CHECK (motivo IN ('criacao', 'status')),
  justificativa      text CHECK (justificativa IS NULL OR length(justificativa) <= 1000),
  escolha            text CHECK (escolha IN ('regra', 'ia', 'lista')),  -- de onde veio o "começar por esta"
  autor              text NOT NULL CHECK (length(btrim(autor)) > 0),
  autor_id           text,
  criado_em          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (acao_id, numero),
  CHECK ((numero = 1) = (versao_anterior_id IS NULL)),
  CHECK ((numero = 1) = (motivo = 'criacao')),
  CHECK (motivo <> 'criacao' OR status = 'a_fazer'),
  -- D006-08: concluir e cancelar exigem justificativa
  CHECK (status NOT IN ('concluida', 'cancelada') OR length(btrim(coalesce(justificativa, ''))) >= 10)
);
CREATE INDEX acao_versao_acao_idx ON revisao.acao_versao (acao_id, numero DESC);
SELECT nucleo.tornar_imutavel('revisao.acao_versao');

-- RN24, D006-08, D006-11, D006-14: encadeamento, nada depois de terminal, conclusão só com evidência (RN16 só
-- com arquivo). O cancelamento da RN16 NÃO é barrado (D006-14): a ação fica em destaque na visão.
CREATE FUNCTION revisao.validar_versao_acao() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  a revisao.acao;
  ant record;
BEGIN
  SELECT * INTO a FROM revisao.acao WHERE id = NEW.acao_id;
  IF NEW.numero > 1 THEN
    SELECT id, numero, status INTO ant FROM revisao.acao_versao
     WHERE acao_id = NEW.acao_id ORDER BY numero DESC LIMIT 1;
    IF ant.id IS DISTINCT FROM NEW.versao_anterior_id OR ant.numero + 1 <> NEW.numero THEN
      RAISE EXCEPTION 'A versão anterior informada não é a vigente da ação' USING ERRCODE = 'P0002';
    END IF;
    IF ant.status IN ('concluida', 'cancelada') THEN
      RAISE EXCEPTION 'Ação encerrada (%) não aceita nova versão', ant.status USING ERRCODE = 'P0002';
    END IF;
  END IF;
  IF NEW.status = 'concluida' AND NOT EXISTS (
       SELECT 1 FROM revisao.evidencia e
        WHERE e.acao_id = NEW.acao_id AND (e.tipo = 'arquivo' OR NOT a.exige_anexo)) THEN
    RAISE EXCEPTION 'Ação só pode ser concluída com evidência anexada%',
      CASE WHEN a.exige_anexo THEN ' (arquivo, para a ação do jurídico)' ELSE '' END USING ERRCODE = 'P0002';
  END IF;
  RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION revisao.validar_versao_acao() FROM PUBLIC;
CREATE TRIGGER acao_versao_valida BEFORE INSERT ON revisao.acao_versao
  FOR EACH ROW EXECUTE FUNCTION revisao.validar_versao_acao();

-- Evidência só em ação aberta (a conclusão vem depois do anexo, em requisição própria; ADR-64).
CREATE FUNCTION revisao.exigir_acao_aberta() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM revisao.acao_versao v WHERE v.acao_id = NEW.acao_id
                AND v.status IN ('concluida', 'cancelada')) THEN
    RAISE EXCEPTION 'Ação encerrada não aceita evidência nova' USING ERRCODE = 'P0002';
  END IF;
  RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION revisao.exigir_acao_aberta() FROM PUBLIC;
CREATE TRIGGER evidencia_acao_aberta BEFORE INSERT ON revisao.evidencia
  FOR EACH ROW EXECUTE FUNCTION revisao.exigir_acao_aberta();

-- ---- Sugestão da IA sobre a ordem de início (D006-13): recomendação, nunca altera a ordem da regra -------
CREATE TABLE revisao.sugestao_ordem (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  ordem         uuid[] NOT NULL CHECK (cardinality(ordem) >= 1),
  justificativa text NOT NULL CHECK (length(btrim(justificativa)) > 0 AND length(justificativa) <= 2000),
  adaptador     text NOT NULL,  -- `fixo` marca a demo
  modelo        text,
  demo          boolean NOT NULL,
  regra_versao  text NOT NULL,  -- versão da regra de ordem vigente quando a sugestão foi gerada
  gerada_em     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sugestao_ordem_gerada_idx ON revisao.sugestao_ordem (gerada_em DESC);
SELECT nucleo.tornar_imutavel('revisao.sugestao_ordem');

-- ---- visões (contrato de leitura para 006, 008 e 009) -------------------------------------------------
-- Última versão de cada ação. Atraso e situação do prazo dependem de "hoje" (São Paulo): calculados no Python
-- (`revisao.prazos`). `destaque`: a ação do jurídico (RN16) foi cancelada (D006-14).
CREATE VIEW revisao.acao_vigente AS
SELECT a.id, a.diagnostico_id, a.diagnostico_versao_id, a.item_id, a.origem, a.indice_o_que_fazer,
       a.exige_anexo, a.criada_por, a.criada_em,
       v.id AS versao_id, v.numero, v.descricao, v.executor_area, v.executor_nome, v.acompanhante, v.prazo,
       v.esforco, v.status, v.motivo, v.justificativa, v.escolha, v.autor, v.criado_em AS atualizada_em,
       (SELECT count(*) FROM revisao.evidencia e WHERE e.acao_id = a.id)::integer AS qtd_evidencias,
       (SELECT count(*) FROM revisao.evidencia e WHERE e.acao_id = a.id AND e.tipo = 'arquivo')::integer
         AS qtd_arquivos,
       (a.origem = 'regra_rn16' AND v.status = 'cancelada') AS destaque
FROM revisao.acao a
JOIN LATERAL (SELECT * FROM revisao.acao_versao x WHERE x.acao_id = a.id ORDER BY x.numero DESC LIMIT 1) v ON true;

-- CA006-14: diagnósticos com a ação do jurídico ainda não concluída (cancelada entra, com destaque).
CREATE VIEW revisao.juridico_pendente AS
SELECT av.diagnostico_id, av.item_id, av.id AS acao_id, av.status, av.prazo, av.destaque
FROM revisao.acao_vigente av
WHERE av.origem = 'regra_rn16' AND av.status <> 'concluida';

-- A 0016 deixou esta visão para a 006 redefinir: mesmas colunas, ordem e tipos; só `estado_revisao` muda.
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
         AS descartes
FROM diagnostico.pedido p
LEFT JOIN diagnostico.diagnostico d ON d.pedido_id = p.id
LEFT JOIN nucleo.trabalho t ON t.chave = p.chave_trabalho;

GRANT SELECT ON ALL TABLES IN SCHEMA revisao TO painel_app;

-- O ALTER DEFAULT PRIVILEGES deu INSERT também às visões; as simples são atualizáveis (como na 0012 e na 0015).
DO $$
DECLARE v record;
BEGIN
  FOR v IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'revisao' AND c.relkind IN ('v', 'm') LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON revisao.%I FROM painel_app', v.relname);
  END LOOP;
END $$;
