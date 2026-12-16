-- 0030 — Alertas v2 (spec 009, plano 009 §2.3 e §5; T01). Executada como painel_migracao.
-- Número 0030: a 006 usa a faixa a partir da 0024 (combinado com a Ágatha em 16/12/2026); o executor aplica
-- qualquer migração pendente, então a lacuna não atrapalha.
--
-- - Tipos de alerta novos (mantém os da 0019 e o `escalonamento_acao` da 0022).
-- - `lista_versao` (só inserção) + visão `lista_vigente`: a versão vigente de cada lista, sincronizada do
--   `config/alertas.yaml` (T05). O destinatário ativo precisa estar nos `permitidos` da versão vigente.
-- - `ativacao` (só inserção): quando o envio foi ligado e o que ficou para trás (T10).
-- - Visão `falha_envio_aberta`: falha definitiva num canal sem sucesso posterior no mesmo canal (CA009-05).

ALTER TABLE alertas.alerta DROP CONSTRAINT alerta_tipo_alerta_check;
ALTER TABLE alertas.alerta ADD CONSTRAINT alerta_tipo_alerta_check CHECK (tipo_alerta IN (
  'relevancia_alta', 'continuacao_diagnostico', 'resumo_diario', 'resumo_semanal',
  'falha_coleta', 'normalizacao', 'seguranca', 'falha_processamento', 'lembrete_acao',
  'escalonamento_acao',
  'resumo_linha_de_base', 'silencio_fonte', 'infraestrutura', 'situacao_ativacao', 'despachante_parado',
  'canal'));

-- Mesma regra de `destinatario.endereco` (minúsculas, formato de e-mail), para cada elemento do array.
CREATE FUNCTION alertas.enderecos_validos(p text[]) RETURNS boolean
  LANGUAGE sql IMMUTABLE STRICT
  RETURN array_position(p, NULL) IS NULL
     AND coalesce((SELECT bool_and(e = lower(e) AND e ~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$')
                     FROM unnest(p) e), true);

-- ---- versões das listas (ALR-01, ALR-02; CA009-04, CA009-12) ------------------------------------------------
CREATE TABLE alertas.lista_versao (
  id            bigserial PRIMARY KEY,
  lista         text NOT NULL CHECK (lista IN ('fiscal', 'equipe_clearai')),
  numero        integer NOT NULL CHECK (numero >= 1),
  permitidos    text[] NOT NULL CHECK (alertas.enderecos_validos(permitidos)),
  autor         text NOT NULL CHECK (length(btrim(autor)) > 0),
  justificativa text NOT NULL CHECK (length(btrim(justificativa)) > 0),
  criado_em     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (lista, numero)
);
SELECT nucleo.tornar_imutavel('alertas.lista_versao');
GRANT SELECT, INSERT ON alertas.lista_versao TO painel_app;
GRANT USAGE, SELECT ON SEQUENCE alertas.lista_versao_id_seq TO painel_app;

CREATE VIEW alertas.lista_vigente AS
SELECT DISTINCT ON (lista) * FROM alertas.lista_versao ORDER BY lista, numero DESC;

-- ---- ativação do envio (plano §7.6) ------------------------------------------------------------------------
CREATE TABLE alertas.ativacao (
  id                bigserial PRIMARY KEY,
  ativado_em        timestamptz NOT NULL DEFAULT now(),
  eventos_ignorados integer NOT NULL CHECK (eventos_ignorados >= 0),
  episodios_abertos integer NOT NULL CHECK (episodios_abertos >= 0),
  ator              text NOT NULL CHECK (length(btrim(ator)) > 0),
  justificativa     text NOT NULL CHECK (length(btrim(justificativa)) > 0)
);
SELECT nucleo.tornar_imutavel('alertas.ativacao');
GRANT SELECT, INSERT ON alertas.ativacao TO painel_app;
GRANT USAGE, SELECT ON SEQUENCE alertas.ativacao_id_seq TO painel_app;

-- ---- falha de envio em aberto (CA009-05): base do aviso no painel e no React --------------------------------
CREATE VIEW alertas.falha_envio_aberta AS
SELECT DISTINCT ON (e.canal) e.canal, e.alerta_id, e.criado_em AS falhou_em, e.codigo
  FROM alertas.entrega e
  JOIN alertas.alerta a ON a.id = e.alerta_id
 WHERE a.lista = 'fiscal'
   AND e.resultado = 'falha_definitiva'
   AND NOT EXISTS (SELECT 1 FROM alertas.entrega s
                    WHERE s.canal = e.canal AND s.resultado IN ('sucesso', 'aceito') AND s.id > e.id)
 ORDER BY e.canal, e.id DESC;

GRANT SELECT ON alertas.lista_vigente, alertas.falha_envio_aberta TO painel_app;
REVOKE INSERT, UPDATE, DELETE ON alertas.lista_vigente, alertas.falha_envio_aberta FROM painel_app;
