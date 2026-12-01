-- 0019 — Schema alertas (spec 009, plano 009 §5 ajustado pelas decisões C2–C5 de 30/11/2026). Executada como
-- painel_migracao. Não depende da 0017 (revisão): os lembretes da 006 entram pelo Python, se existirem.
--
-- Demo: o motor roda em Python (regras no código), o alerta fica no painel e a entrega é o canal `arquivo` (.eml);
-- Teams e e-mail reais entram quando o administrador do M365 liberar (PRESUMIDO m365-teams / m365-email).
-- Imutáveis: `alerta`, `alerta_evento`, `entrega` (só inserção; a última linha vale), `episodio` e
-- `episodio_encerramento`. Mutáveis declarados: `destinatario` (ativo/nome) e `leitura` (lido/não lido).

CREATE SCHEMA alertas;
GRANT USAGE ON SCHEMA alertas TO painel_app;
-- Sem ALTER DEFAULT PRIVILEGES: cada tabela declara os próprios grants (como a 0014).

-- ---- destinatários: duas listas fechadas (ALR-01, ALR-02) --------------------------------------------
CREATE TABLE alertas.destinatario (
  id          bigserial PRIMARY KEY,
  lista       text NOT NULL CHECK (lista IN ('fiscal', 'equipe_clearai')),
  endereco    text NOT NULL CHECK (endereco = lower(endereco) AND endereco ~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'),
  nome        text NOT NULL CHECK (length(btrim(nome)) > 0),
  ator_id     text CHECK (ator_id IS NULL OR length(btrim(ator_id)) > 0),  -- liga ao login (lembrete ao acompanhante)
  ativo       boolean NOT NULL DEFAULT true,
  criado_por  text NOT NULL CHECK (length(btrim(criado_por)) > 0),
  criado_em   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (lista, endereco)
);
COMMENT ON TABLE alertas.destinatario IS
  'MUTÁVEL: cadastro das listas de destinatários (plano 009 §7.2, exceção declarada). Só mudam nome, ator_id e '
  'ativo; desativar em vez de apagar. A lista permitida em produção vem do YAML versionado (fora da demo).';
GRANT SELECT, INSERT ON alertas.destinatario TO painel_app;
GRANT UPDATE (nome, ator_id, ativo) ON alertas.destinatario TO painel_app;
GRANT USAGE, SELECT ON SEQUENCE alertas.destinatario_id_seq TO painel_app;

-- ---- alerta: gravado uma vez, com o corpo já renderizado (o que foi enviado é o que está aqui) --------------
CREATE TABLE alertas.alerta (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tipo_alerta       text NOT NULL CHECK (tipo_alerta IN (
                      'relevancia_alta', 'continuacao_diagnostico', 'resumo_diario', 'resumo_semanal',
                      'falha_coleta', 'normalizacao', 'seguranca', 'falha_processamento', 'lembrete_acao')),
  categoria         text NOT NULL CHECK (categoria IN ('conteudo', 'operacional', 'seguranca')),
  lista             text NOT NULL CHECK (lista IN ('fiscal', 'equipe_clearai')),
  para_ator         text,  -- ator_id de uma pessoa da lista (lembrete); NULL = a lista inteira
  prioridade        text CHECK (prioridade IN ('alta', 'media', 'baixa', 'imediato', 'urgente')),
  chave_dedup       text NOT NULL UNIQUE,
  chave_agrupamento text,
  alerta_pai_id     uuid REFERENCES alertas.alerta (id),
  item_id           uuid REFERENCES coleta.item (id),
  link              text CHECK (link IS NULL OR (link LIKE '/%' AND link NOT LIKE '//%')),  -- só caminho do painel
  titulo            text NOT NULL CHECK (length(btrim(titulo)) > 0 AND length(titulo) <= 300),
  resumo            text CHECK (length(resumo) <= 2000),
  marcas            text[] NOT NULL DEFAULT '{}',
  conteudo          jsonb NOT NULL DEFAULT '{}'::jsonb,
  corpo_texto       text NOT NULL,
  corpo_html        text NOT NULL,
  modelo_versao     text NOT NULL,
  janela_inicio     timestamptz,
  janela_fim        timestamptz,
  previa            boolean NOT NULL DEFAULT false,
  criado_em         timestamptz NOT NULL DEFAULT now(),
  -- Travas de destino (defesa além do código, ALR-01/ALR-02): conteúdo nunca à equipe ClearAI; segurança nunca ao fiscal.
  CHECK (NOT (categoria = 'conteudo' AND lista = 'equipe_clearai')),
  CHECK (NOT (categoria = 'seguranca' AND lista = 'fiscal')),
  -- CSP: o corpo HTML é exibido no painel; nenhum atributo style.
  CHECK (corpo_html !~* '[[:space:]]style[[:space:]]*='),
  CHECK (janela_fim IS NULL OR janela_inicio IS NULL OR janela_fim >= janela_inicio),
  CHECK (alerta_pai_id IS NULL OR alerta_pai_id <> id)
);
CREATE INDEX alerta_lista_criado_idx ON alertas.alerta (lista, criado_em DESC);
CREATE INDEX alerta_item_idx ON alertas.alerta (item_id) WHERE item_id IS NOT NULL;
CREATE INDEX alerta_pai_idx ON alertas.alerta (alerta_pai_id) WHERE alerta_pai_id IS NOT NULL;
CREATE INDEX alerta_agrupamento_idx ON alertas.alerta (chave_agrupamento) WHERE chave_agrupamento IS NOT NULL;
CREATE INDEX alerta_tipo_janela_idx ON alertas.alerta (lista, tipo_alerta, janela_inicio);
SELECT nucleo.tornar_imutavel('alertas.alerta');
GRANT SELECT, INSERT ON alertas.alerta TO painel_app;

-- ---- eventos que originaram (ou foram agrupados em) cada alerta -------------------------------------------
CREATE TABLE alertas.alerta_evento (
  alerta_id     uuid NOT NULL REFERENCES alertas.alerta (id),
  evento_id     bigint NOT NULL REFERENCES nucleo.evento (id),
  registrado_em timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (alerta_id, evento_id)
);
CREATE INDEX alerta_evento_evento_idx ON alertas.alerta_evento (evento_id);
SELECT nucleo.tornar_imutavel('alertas.alerta_evento');
GRANT SELECT, INSERT ON alertas.alerta_evento TO painel_app;

-- ---- entrega: só inserção; cada tentativa (ou agendamento) é uma linha; vale a última por alerta e canal ------
CREATE TABLE alertas.entrega (
  id            bigserial PRIMARY KEY,
  alerta_id     uuid NOT NULL REFERENCES alertas.alerta (id),
  canal         text NOT NULL CHECK (canal IN ('arquivo', 'email_graph', 'teams_workflows')),
  destino       text,  -- lista, nome lógico do Teams ou caminho relativo do .eml; nunca URL com segredo
  tentativa     integer NOT NULL DEFAULT 0 CHECK (tentativa >= 0),
  agendada_para timestamptz NOT NULL,
  resultado     text NOT NULL CHECK (resultado IN ('agendada', 'sucesso', 'aceito', 'falha_temporaria',
                                                   'falha_definitiva', 'recusado_lista', 'bloqueado_privacidade')),
  codigo        text,
  detalhe       text CHECK (length(detalhe) <= 2000),
  id_mensagem   text,
  criado_em     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX entrega_alerta_canal_idx ON alertas.entrega (alerta_id, canal, id DESC);
SELECT nucleo.tornar_imutavel('alertas.entrega');
GRANT SELECT, INSERT ON alertas.entrega TO painel_app;
GRANT USAGE, SELECT ON SEQUENCE alertas.entrega_id_seq TO painel_app;

CREATE VIEW alertas.situacao_entrega AS
SELECT DISTINCT ON (alerta_id, canal) *
  FROM alertas.entrega
 ORDER BY alerta_id, canal, id DESC;

-- ---- leitura: por pessoa; ausência de linha = não lido ------------------------------------------------------
CREATE TABLE alertas.leitura (
  alerta_id     uuid NOT NULL REFERENCES alertas.alerta (id),
  ator_id       text NOT NULL CHECK (length(btrim(ator_id)) > 0),
  lido          boolean NOT NULL,
  atualizado_em timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (alerta_id, ator_id)
);
COMMENT ON TABLE alertas.leitura IS
  'MUTÁVEL: estado de leitura de cada alerta por pessoa (preferência de tela, não registro). Só mudam lido e '
  'atualizado_em; o alerta em si é imutável.';
CREATE INDEX leitura_ator_idx ON alertas.leitura (ator_id);
GRANT SELECT, INSERT ON alertas.leitura TO painel_app;
GRANT UPDATE (lido, atualizado_em) ON alertas.leitura TO painel_app;

-- ---- episódios (falha de coleta: um alerta por episódio, até a normalização) --------------------------------
CREATE TABLE alertas.episodio (
  id                 bigserial PRIMARY KEY,
  chave              text NOT NULL CHECK (length(btrim(chave)) > 0),  -- ex.: falha:cgibs-resolucoes
  tipo_abertura      text NOT NULL,
  evento_abertura_id bigint REFERENCES nucleo.evento (id),
  aberto_em          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX episodio_chave_idx ON alertas.episodio (chave, id DESC);
SELECT nucleo.tornar_imutavel('alertas.episodio');
GRANT SELECT, INSERT ON alertas.episodio TO painel_app;
GRANT USAGE, SELECT ON SEQUENCE alertas.episodio_id_seq TO painel_app;

CREATE TABLE alertas.episodio_encerramento (
  episodio_id  bigint PRIMARY KEY REFERENCES alertas.episodio (id),
  motivo       text NOT NULL CHECK (motivo IN ('normalizado', 'janela_expirada')),
  evento_id    bigint REFERENCES nucleo.evento (id),
  encerrado_em timestamptz NOT NULL DEFAULT now()
);
SELECT nucleo.tornar_imutavel('alertas.episodio_encerramento');
GRANT SELECT, INSERT ON alertas.episodio_encerramento TO painel_app;

CREATE VIEW alertas.episodio_aberto AS
SELECT e.* FROM alertas.episodio e
 WHERE NOT EXISTS (SELECT 1 FROM alertas.episodio_encerramento x WHERE x.episodio_id = e.id);

GRANT SELECT ON alertas.situacao_entrega, alertas.episodio_aberto TO painel_app;
-- Visões simples são atualizáveis: o painel_app só lê (mesma correção da 0012/0015).
REVOKE INSERT, UPDATE, DELETE ON alertas.situacao_entrega, alertas.episodio_aberto FROM painel_app;
