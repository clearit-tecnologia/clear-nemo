-- 0010 — Schema referencia (spec 003, plano 003 §5 + adendo de 26/11/2026). Executada como painel_migracao.

CREATE SCHEMA referencia;
GRANT USAGE ON SCHEMA referencia TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA referencia GRANT SELECT, INSERT ON TABLES TO painel_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA referencia GRANT USAGE, SELECT ON SEQUENCES TO painel_app;

-- ---- Perfil Fiscal (RF14) --------------------------------------------------------------------
CREATE TABLE referencia.perfil_versao (
  id                 bigserial PRIMARY KEY,
  numero             integer NOT NULL UNIQUE CHECK (numero >= 0),
  versao_anterior_id bigint REFERENCES referencia.perfil_versao (id),
  formato_versao     smallint NOT NULL,
  conteudo           jsonb NOT NULL,
  conteudo_sha256    text NOT NULL CHECK (conteudo_sha256 ~ '^[0-9a-f]{64}$'),
  origem             text NOT NULL CHECK (origem IN ('semente', 'humano')),
  autor              text NOT NULL CHECK (length(btrim(autor)) > 0),
  justificativa      text NOT NULL CHECK (length(btrim(justificativa)) > 0),
  criado_em          timestamptz NOT NULL DEFAULT now(),
  CHECK ((numero = 0) = (versao_anterior_id IS NULL))
);
SELECT nucleo.tornar_imutavel('referencia.perfil_versao');
CREATE VIEW referencia.perfil_vigente AS
SELECT * FROM referencia.perfil_versao ORDER BY numero DESC LIMIT 1;

-- ---- Mapa de Benefícios (MAP-01) -------------------------------------------------------------
CREATE TABLE referencia.beneficio (
  id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  codigo    text NOT NULL UNIQUE CHECK (codigo ~ '^[a-z][a-z0-9_]*$'),
  origem    text NOT NULL CHECK (origem IN ('semente', 'substituto', 'cadastro')),
  criado_em timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('referencia.beneficio');

CREATE TABLE referencia.sugestao_beneficio (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  beneficio_id    uuid NOT NULL REFERENCES referencia.beneficio (id),
  status_sugerido text NOT NULL CHECK (status_sugerido IN ('mantido', 'alterado', 'extinto', 'substituido', 'em_duvida')),
  trecho          text NOT NULL,
  diagnostico_id  uuid,
  item_id         uuid REFERENCES coleta.item (id),
  criado_em       timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('referencia.sugestao_beneficio');

CREATE TABLE referencia.beneficio_versao (
  id                   bigserial PRIMARY KEY,
  beneficio_id         uuid NOT NULL REFERENCES referencia.beneficio (id),
  numero               integer NOT NULL CHECK (numero >= 1),
  versao_anterior_id   bigint REFERENCES referencia.beneficio_versao (id),
  nome                 text NOT NULL,
  tributo              text NOT NULL,
  operacao             text NOT NULL,
  regiao               text[] NOT NULL,
  base_legal           text NOT NULL,
  status               text NOT NULL CHECK (status IN ('mantido', 'alterado', 'extinto', 'substituido', 'em_duvida')),
  substituido_por_id   uuid REFERENCES referencia.beneficio (id),
  evidencia_item_id    uuid REFERENCES coleta.item (id),
  evidencia_trecho     text,
  evidencia_verificada text CHECK (evidencia_verificada IN ('sim', 'sem_extracao')),
  sugestao_id          uuid REFERENCES referencia.sugestao_beneficio (id),
  origem               text NOT NULL CHECK (origem IN ('semente', 'humano')),
  autor                text NOT NULL CHECK (length(btrim(autor)) > 0),
  justificativa        text NOT NULL CHECK (length(btrim(justificativa)) > 0),
  criado_em            timestamptz NOT NULL DEFAULT now(),
  UNIQUE (beneficio_id, numero),
  CHECK ((status = 'substituido') = (substituido_por_id IS NOT NULL)),
  CHECK (substituido_por_id IS DISTINCT FROM beneficio_id),
  CHECK (status = 'em_duvida' OR evidencia_item_id IS NOT NULL),
  CHECK ((evidencia_item_id IS NULL) = (evidencia_trecho IS NULL))
);
SELECT nucleo.tornar_imutavel('referencia.beneficio_versao');

CREATE TABLE referencia.decisao_sugestao (
  sugestao_id         uuid PRIMARY KEY REFERENCES referencia.sugestao_beneficio (id),
  decisao             text NOT NULL CHECK (decisao IN ('aceita', 'recusada')),
  beneficio_versao_id bigint REFERENCES referencia.beneficio_versao (id),
  autor               text NOT NULL CHECK (length(btrim(autor)) > 0),
  justificativa       text NOT NULL CHECK (length(btrim(justificativa)) > 0),
  criado_em           timestamptz NOT NULL DEFAULT now(),
  CHECK ((decisao = 'aceita') = (beneficio_versao_id IS NOT NULL))
);
SELECT nucleo.tornar_imutavel('referencia.decisao_sugestao');

CREATE VIEW referencia.beneficio_vigente AS
SELECT DISTINCT ON (v.beneficio_id) b.codigo, b.origem AS origem_beneficio, v.*, s.codigo AS substituido_por_codigo
FROM referencia.beneficio_versao v
JOIN referencia.beneficio b ON b.id = v.beneficio_id
LEFT JOIN referencia.beneficio s ON s.id = v.substituido_por_id
ORDER BY v.beneficio_id, v.numero DESC;

CREATE VIEW referencia.sugestao_pendente AS
SELECT s.*, b.codigo AS beneficio_codigo FROM referencia.sugestao_beneficio s
JOIN referencia.beneficio b ON b.id = s.beneficio_id
WHERE NOT EXISTS (SELECT 1 FROM referencia.decisao_sugestao d WHERE d.sugestao_id = s.id);

CREATE VIEW referencia.mapa_revisao AS
SELECT count(*)::integer AS revisao FROM referencia.beneficio_versao;

-- ---- Tabelas de referência: carga = proposta + aprovação; vigente = mesclagem (D003-01) -------
CREATE TABLE referencia.carga (
  id              bigserial PRIMARY KEY,
  tabela          text NOT NULL CHECK (tabela IN ('clientes_publicos', 'fornecedores')),
  numero          integer NOT NULL CHECK (numero >= 1),
  origem          text NOT NULL CHECK (origem IN ('csv', 'erp')),
  arquivo_sha256  text REFERENCES nucleo.arquivo (sha256),
  nome_arquivo    text,
  codificacao     text,
  separador       text,
  resultado       text NOT NULL CHECK (resultado IN ('aguardando_aprovacao', 'rejeitada')),
  motivo_rejeicao text,
  linhas_lidas    integer NOT NULL DEFAULT 0,
  aceitas         integer NOT NULL DEFAULT 0,
  rejeitadas      integer NOT NULL DEFAULT 0,
  pendencias      integer NOT NULL DEFAULT 0,
  avisos          jsonb NOT NULL DEFAULT '[]',
  comparacao      jsonb NOT NULL DEFAULT '{}',  -- incluídos/alterados/ausentes (contagens) e resumo agregado da diferença
  autor           text NOT NULL CHECK (length(btrim(autor)) > 0),
  criado_em       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tabela, numero),
  CHECK ((resultado = 'rejeitada') = (motivo_rejeicao IS NOT NULL))
);
SELECT nucleo.tornar_imutavel('referencia.carga');

CREATE TABLE referencia.carga_aprovacao (
  carga_id         bigint PRIMARY KEY REFERENCES referencia.carga (id),
  decisao          text NOT NULL CHECK (decisao IN ('aprovada', 'recusada')),
  remover_ausentes boolean NOT NULL DEFAULT false,
  confirmou_queda  boolean NOT NULL DEFAULT false,
  autor            text NOT NULL CHECK (length(btrim(autor)) > 0),
  justificativa    text NOT NULL CHECK (length(btrim(justificativa)) > 0),
  criado_em        timestamptz NOT NULL DEFAULT now(),
  CHECK (decisao = 'aprovada' OR NOT remover_ausentes)
);
SELECT nucleo.tornar_imutavel('referencia.carga_aprovacao');

CREATE TABLE referencia.cliente_publico (
  carga_id     bigint NOT NULL REFERENCES referencia.carga (id),
  linha        integer NOT NULL,
  cnpj         char(14) NOT NULL CHECK (cnpj ~ '^[0-9A-Z]{12}[0-9]{2}$'),
  razao_social text NOT NULL,
  esfera       text CHECK (esfera IN ('UNIAO', 'ESTADO', 'DF', 'MUNICIPIO')),
  uf           char(2) NOT NULL,
  municipio    text NOT NULL,
  PRIMARY KEY (carga_id, cnpj)
);
SELECT nucleo.tornar_imutavel('referencia.cliente_publico');

CREATE TABLE referencia.fornecedor (
  carga_id           bigint NOT NULL REFERENCES referencia.carga (id),
  linha              integer NOT NULL,
  cnpj               char(14) NOT NULL CHECK (cnpj ~ '^[0-9A-Z]{12}[0-9]{2}$'),
  razao_social       text NOT NULL,
  regime             text CHECK (regime IN ('SIMPLES', 'SIMPLES_HIBRIDO', 'REGULAR', 'MEI', 'DESCONHECIDO')),
  percentual_compras numeric(5, 2) CHECK (percentual_compras BETWEEN 0 AND 100),
  PRIMARY KEY (carga_id, cnpj)
);
SELECT nucleo.tornar_imutavel('referencia.fornecedor');

CREATE TABLE referencia.carga_erro (
  id       bigserial PRIMARY KEY,
  carga_id bigint NOT NULL REFERENCES referencia.carga (id),
  linha    integer,
  coluna   text,
  codigo   text NOT NULL CHECK (codigo IN ('cnpj_invalido', 'valor_fora_do_dominio', 'uf_invalida', 'percentual_invalido',
                                           'cnpj_duplicado', 'campo_obrigatorio', 'colunas_divergentes')),
  mensagem text NOT NULL  -- pt-BR, sem repetir o CNPJ
);
SELECT nucleo.tornar_imutavel('referencia.carga_erro');

CREATE VIEW referencia.carga_aprovada AS
SELECT c.*, a.remover_ausentes, a.criado_em AS aprovada_em
FROM referencia.carga c JOIN referencia.carga_aprovacao a ON a.carga_id = c.id AND a.decisao = 'aprovada';

CREATE VIEW referencia.carga_pendente AS
SELECT c.* FROM referencia.carga c
WHERE c.resultado = 'aguardando_aprovacao'
  AND NOT EXISTS (SELECT 1 FROM referencia.carga_aprovacao a WHERE a.carga_id = c.id);

-- Vigente: para cada CNPJ, a linha da carga aprovada mais recente que o contém, desde que nenhuma carga
-- aprovada posterior tenha "removido os ausentes" sem trazê-lo.
CREATE VIEW referencia.cliente_publico_vigente AS
SELECT r.* FROM referencia.cliente_publico r JOIN referencia.carga_aprovada c ON c.id = r.carga_id
WHERE NOT EXISTS (
  SELECT 1 FROM referencia.carga_aprovada m
  WHERE m.tabela = c.tabela AND m.numero > c.numero
    AND (m.remover_ausentes OR EXISTS (SELECT 1 FROM referencia.cliente_publico x
                                       WHERE x.carga_id = m.id AND x.cnpj = r.cnpj)));

CREATE VIEW referencia.fornecedor_vigente AS
SELECT r.* FROM referencia.fornecedor r JOIN referencia.carga_aprovada c ON c.id = r.carga_id
WHERE NOT EXISTS (
  SELECT 1 FROM referencia.carga_aprovada m
  WHERE m.tabela = c.tabela AND m.numero > c.numero
    AND (m.remover_ausentes OR EXISTS (SELECT 1 FROM referencia.fornecedor x
                                       WHERE x.carga_id = m.id AND x.cnpj = r.cnpj)));

GRANT SELECT ON ALL TABLES IN SCHEMA referencia TO painel_app;
