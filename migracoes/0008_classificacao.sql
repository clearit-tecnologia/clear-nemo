-- 0008 — Schema classificacao (spec 002, plano 002 §5.2 + adendo de 25/11/2026). Executada como painel_migracao.

CREATE SCHEMA classificacao;
GRANT USAGE ON SCHEMA classificacao TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA classificacao GRANT SELECT, INSERT ON TABLES TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA classificacao GRANT USAGE, SELECT ON SEQUENCES TO painel_app;

-- ---- extração de texto ----------------------------------------------------------------------
CREATE TABLE classificacao.extracao (
  id                  bigserial PRIMARY KEY,
  item_id             uuid NOT NULL REFERENCES coleta.item (id),
  documento_versao_id bigint REFERENCES coleta.documento_versao (id),
  capitulo_versao_id  bigint REFERENCES coleta.capitulo_versao (id),
  origem_texto        text NOT NULL CHECK (origem_texto IN ('documento', 'capitulo', 'metadados_item')),
  metodo              text NOT NULL CHECK (metodo IN ('html', 'xml_inlabs', 'pdf_texto', 'pdf_ocr', 'texto',
                                                      'tabela_csv', 'tabela_xlsx', 'tabela_pdf')),
  extrator_versao     text NOT NULL,
  resultado           text NOT NULL CHECK (resultado IN ('sucesso', 'falha')),
  tipo_falha          text CHECK (tipo_falha IN ('texto_nao_extraivel', 'pdf_protegido', 'arquivo_corrompido',
                                                 'formato_nao_suportado', 'texto_curto', 'limite_excedido',
                                                 'erro_interno')),
  detalhe             text,
  texto_sha256        text REFERENCES nucleo.arquivo (sha256),  -- JSON {paginas:[{n, texto}]}
  estrutura_sha256    text REFERENCES nucleo.arquivo (sha256),  -- NT: campos/regras/datas; tabela: linhas
  paginas             integer NOT NULL DEFAULT 0 CHECK (paginas >= 0),
  caracteres          integer NOT NULL DEFAULT 0 CHECK (caracteres >= 0),
  criado_em           timestamptz NOT NULL DEFAULT now(),
  CHECK ((resultado = 'falha') = (tipo_falha IS NOT NULL)),
  CHECK (resultado = 'falha' OR texto_sha256 IS NOT NULL)
);
-- revisão (I9): unicidade separada para documento e capítulo; extração idempotente por versão do extrator
CREATE UNIQUE INDEX extracao_documento_unica ON classificacao.extracao (documento_versao_id, extrator_versao)
  WHERE capitulo_versao_id IS NULL AND documento_versao_id IS NOT NULL;
CREATE UNIQUE INDEX extracao_capitulo_unica ON classificacao.extracao (capitulo_versao_id, extrator_versao)
  WHERE capitulo_versao_id IS NOT NULL;
CREATE INDEX extracao_item_idx ON classificacao.extracao (item_id, id DESC);
SELECT nucleo.tornar_imutavel('classificacao.extracao');

-- ---- classificação versionada ---------------------------------------------------------------
CREATE TABLE classificacao.classificacao (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_id         uuid NOT NULL REFERENCES coleta.item (id),
  numero          integer NOT NULL CHECK (numero >= 1),
  anterior_id     uuid REFERENCES classificacao.classificacao (id),
  extracao_id     bigint REFERENCES classificacao.extracao (id),
  tipo            text CHECK (tipo IN ('lei', 'decreto', 'resolucao', 'ato_conjunto', 'ato_tecnico', 'nota_tecnica',
                                       'release', 'noticia', 'tabela', 'proposicao', 'outro')),
  tipo_detalhe    text,       -- D002-01: tipo literal quando `outro` (portaria, instrução normativa...)
  tributos        text[] NOT NULL DEFAULT '{}' CHECK (tributos <@ ARRAY['CBS', 'IBS', 'IS', 'transicao']),
  temas           text[] NOT NULL DEFAULT '{}',
  vigencia_estado text NOT NULL CHECK (vigencia_estado IN ('identificada', 'nao_identificada', 'nao_aplicavel')),
  nt_portal       text,
  nt_numero       text,
  nt_versao       text,
  origem          text NOT NULL CHECK (origem IN ('automatica', 'humano')),
  regras_versao   text NOT NULL,
  perfil_versao   text,
  prompt_versao   integer,
  schema_versao   integer,
  modelo          text,
  adaptador       text,
  ia_chamada_id   bigint REFERENCES nucleo.ia_chamada (id),
  linha_de_base   boolean NOT NULL DEFAULT false,
  ator            text NOT NULL,
  justificativa   text,
  criado_em       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (item_id, numero),
  CHECK (origem <> 'humano' OR coalesce(length(trim(justificativa)), 0) > 0),
  CHECK ((numero = 1) = (anterior_id IS NULL))
);
SELECT nucleo.tornar_imutavel('classificacao.classificacao');

CREATE TABLE classificacao.atributo (
  id               bigserial PRIMARY KEY,
  classificacao_id uuid NOT NULL REFERENCES classificacao.classificacao (id),
  campo            text NOT NULL CHECK (campo IN ('tipo', 'tributo', 'tema')),
  valor            text NOT NULL,
  origem           text NOT NULL CHECK (origem IN ('regra', 'llm', 'humano')),
  regra            text,
  trecho           text,
  pagina           integer,
  CHECK (origem <> 'llm' OR trecho IS NOT NULL),
  CHECK (origem <> 'regra' OR regra IS NOT NULL)
);
CREATE INDEX atributo_classificacao_idx ON classificacao.atributo (classificacao_id);
SELECT nucleo.tornar_imutavel('classificacao.atributo');

CREATE TABLE classificacao.data (
  id                 bigserial PRIMARY KEY,
  classificacao_id   uuid NOT NULL REFERENCES classificacao.classificacao (id),
  tipo_data          text NOT NULL CHECK (tipo_data IN ('vigencia', 'homologacao', 'producao', 'prazo')),
  data               date NOT NULL,
  trecho             text NOT NULL,  -- D002-15: obrigatório também na correção humana
  pagina             integer,
  expressao_relativa text,
  origem             text NOT NULL CHECK (origem IN ('regra', 'llm', 'humano')),
  regra              text,
  observacao         text,
  CHECK (length(trim(trecho)) > 0)
);
CREATE INDEX data_classificacao_idx ON classificacao.data (classificacao_id);
SELECT nucleo.tornar_imutavel('classificacao.data');

CREATE TABLE classificacao.divergencia (
  id               bigserial PRIMARY KEY,
  classificacao_id uuid NOT NULL REFERENCES classificacao.classificacao (id),
  campo            text NOT NULL,
  valor_regra      text,
  valor_llm        text,
  trecho_llm       text
);
SELECT nucleo.tornar_imutavel('classificacao.divergencia');

CREATE TABLE classificacao.descarte_ia (
  id            bigserial PRIMARY KEY,
  ia_chamada_id bigint REFERENCES nucleo.ia_chamada (id),
  item_id       uuid NOT NULL REFERENCES coleta.item (id),
  campo         text NOT NULL,
  valor         text,
  motivo        text NOT NULL CHECK (motivo IN ('tema_inexistente', 'trecho_nao_encontrado', 'data_nao_literal',
                                                'campo_resolvido_por_regra')),
  criado_em     timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('classificacao.descarte_ia');

-- ---- diffs ----------------------------------------------------------------------------------
CREATE TABLE classificacao.diff_nt (
  id                       bigserial PRIMARY KEY,
  item_id                  uuid NOT NULL REFERENCES coleta.item (id),
  item_anterior_id         uuid NOT NULL REFERENCES coleta.item (id),
  extracao_anterior_id     bigint NOT NULL REFERENCES classificacao.extracao (id),
  extracao_nova_id         bigint NOT NULL REFERENCES classificacao.extracao (id),
  nt_portal                text NOT NULL,
  nt_numero                text NOT NULL,
  versao_anterior          text,
  versao_nova              text,
  diff_versao              text NOT NULL,
  qtd_campos               integer NOT NULL DEFAULT 0,
  qtd_regras               integer NOT NULL DEFAULT 0,
  qtd_datas                integer NOT NULL DEFAULT 0,
  sem_alteracao_estrutural boolean NOT NULL,
  estrutura_parcial        boolean NOT NULL DEFAULT false,
  diff_textual_sha256      text REFERENCES nucleo.arquivo (sha256),
  linha_de_base            boolean NOT NULL DEFAULT false,
  criado_em                timestamptz NOT NULL DEFAULT now(),
  UNIQUE (extracao_anterior_id, extracao_nova_id, diff_versao)
);
SELECT nucleo.tornar_imutavel('classificacao.diff_nt');

CREATE TABLE classificacao.diff_nt_entrada (
  id              bigserial PRIMARY KEY,
  diff_id         bigint NOT NULL REFERENCES classificacao.diff_nt (id),
  secao           text NOT NULL CHECK (secao IN ('campo', 'regra', 'data')),
  operacao        text NOT NULL CHECK (operacao IN ('incluido', 'removido', 'alterado')),
  chave           text NOT NULL,
  atributo        text,
  valor_anterior  text,
  valor_novo      text,
  pagina_anterior integer,
  pagina_nova     integer,
  trecho_anterior text,
  trecho_novo     text,
  origem          text NOT NULL CHECK (origem IN ('regra', 'llm'))
);
SELECT nucleo.tornar_imutavel('classificacao.diff_nt_entrada');

CREATE TABLE classificacao.diff_tabela (
  id                           bigserial PRIMARY KEY,
  item_id                      uuid NOT NULL REFERENCES coleta.item (id),
  documento_versao_anterior_id bigint NOT NULL REFERENCES coleta.documento_versao (id),
  documento_versao_nova_id     bigint NOT NULL REFERENCES coleta.documento_versao (id),
  qtd_incluidos                integer NOT NULL DEFAULT 0,
  qtd_removidos                integer NOT NULL DEFAULT 0,
  qtd_alterados                integer NOT NULL DEFAULT 0,
  diff_versao                  text NOT NULL,
  criado_em                    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (documento_versao_anterior_id, documento_versao_nova_id, diff_versao)
);
SELECT nucleo.tornar_imutavel('classificacao.diff_tabela');

CREATE TABLE classificacao.diff_tabela_entrada (
  id             bigserial PRIMARY KEY,
  diff_id        bigint NOT NULL REFERENCES classificacao.diff_tabela (id),
  codigo         text NOT NULL,
  operacao       text NOT NULL CHECK (operacao IN ('incluido', 'removido', 'alterado')),
  coluna         text,
  valor_anterior text,
  valor_novo     text
);
SELECT nucleo.tornar_imutavel('classificacao.diff_tabela_entrada');

-- ---- visões (contrato de leitura para 004, 005, 007 e 008) ----------------------------------
CREATE VIEW classificacao.vigente AS
SELECT DISTINCT ON (item_id) * FROM classificacao.classificacao ORDER BY item_id, numero DESC;

CREATE VIEW classificacao.datas_vigentes AS
SELECT v.item_id, d.tipo_data, d.data, d.trecho, d.pagina, d.origem, d.classificacao_id
FROM classificacao.vigente v JOIN classificacao.data d ON d.classificacao_id = v.id;

CREATE VIEW classificacao.item_situacao AS
WITH trab AS (
  SELECT (payload->>'item_id')::uuid AS item_id,
         bool_or(estado IN ('pendente', 'em_execucao')) AS aguardando,
         bool_or(estado = 'falhou' AND tipo = 'classificacao.classificar_llm') AS llm_falhou,
         max(ultima_causa) FILTER (WHERE estado = 'falhou') AS ultima_falha
  FROM nucleo.trabalho WHERE tipo LIKE 'classificacao.%' AND payload ? 'item_id'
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

-- Fila de revisão da administradora: vigência não identificada, classificação pendente e tipo `outro`
-- (D002-01), sem correção humana posterior. A 008 agrupa a linha de base (D002-10).
CREATE VIEW classificacao.fila_revisao AS
SELECT s.item_id, s.situacao AS motivo, s.linha_de_base, i.titulo, v.id AS classificacao_id
FROM classificacao.item_situacao s
JOIN coleta.item i ON i.id = s.item_id
LEFT JOIN classificacao.vigente v ON v.item_id = s.item_id
WHERE s.situacao IN ('vigencia_nao_identificada', 'classificacao_pendente')
UNION ALL
SELECT v.item_id, 'tipo_outro', v.linha_de_base, i.titulo, v.id
FROM classificacao.vigente v JOIN coleta.item i ON i.id = v.item_id
WHERE v.tipo = 'outro' AND v.origem <> 'humano';

CREATE VIEW classificacao.ultimo_diff_nt AS
SELECT DISTINCT ON (item_id) * FROM classificacao.diff_nt ORDER BY item_id, id DESC;

CREATE VIEW classificacao.ultimo_diff_tabela AS
SELECT DISTINCT ON (item_id) * FROM classificacao.diff_tabela ORDER BY item_id, id DESC;

GRANT SELECT ON ALL TABLES IN SCHEMA classificacao TO painel_app;
