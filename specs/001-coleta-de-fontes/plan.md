# Plano 001 — Coleta de fontes

Status: **rascunho** · Spec: 001 (CHECKPOINT 1) · Constituição: v1.1 · Data: 29/10/2026

> Primeiro plano do projeto. Além da feature 001, ele fixa a **base técnica** que as features 002 a 010 reutilizam: layout do repositório, configuração, banco e migrações, imutabilidade, eventos (outbox), auditoria, arquivos, logs, agendador e padrão de testes. Quando um plano posterior precisar mudar essa base, ele deve justificar a mudança.

## 1. Resumo

- Uma aplicação Python única (monólito modular, pacote `painel`) com **três processos** na mesma VM: `coletor` (agendador em processo + coletores), `vigia` (regra das 24 h e batimentos, independente dos coletores) e `migrar` (execução única). A interface web (processo `web`) é definida no plano 010, com a fase A adiantada para a semana da 003.
- **PostgreSQL 16 + pgvector** como único banco: catálogo de fontes, capturas, itens, versões, **eventos (outbox)**, auditoria, limite de taxa por domínio e batimentos.
- Os originais ficam num **armazenamento endereçado por conteúdo** (caminho = SHA-256), gravado uma única vez e somente leitura. O banco guarda o hash e os metadados.
- Imutabilidade em duas camadas: **papéis** (o usuário da aplicação não recebe UPDATE, DELETE nem TRUNCATE) e **gatilhos** que recusam UPDATE, DELETE e TRUNCATE nas tabelas imutáveis.
- Antes da 009 e da 010, a 001 **registra** alertas e auditoria no formato final: alertas como eventos em `nucleo.evento` com categoria (`operacional`, `seguranca`, `conteudo`) e auditoria em `nucleo.auditoria`. A 009 só passa a consumir os eventos e a 010 só acrescenta a tela e o SSO. Não há retrabalho.
- Uma fonte nova de tipo já existente entra **só por configuração** (RNF19). Um tipo novo de coletor é um módulo novo que implementa o contrato `Coletor`, sem mexer no executor.

## 2. Contexto técnico

| Item | Escolha |
| --- | --- |
| Linguagem | Python 3.12 |
| Banco | PostgreSQL 16 com extensão `vector` (imagem `pgvector/pgvector:pg16`); sessões em UTC |
| Acesso a banco | psycopg 3 com SQL explícito; migrações em SQL puro numeradas |
| HTTP | httpx (síncrono) com timeouts por fase; proxy pelas variáveis padrão `HTTPS_PROXY`/`NO_PROXY` (D001-11) |
| Parsing | BeautifulSoup 4 + lxml (HTML/XML), protego (robots.txt), `zipfile` (stdlib) |
| Configuração | Variáveis de ambiente (pydantic-settings) + `config/fontes.yaml` versionado (PyYAML) |
| Agendamento | Laço em processo dirigido pelo banco (sem APScheduler, cron ou Airflow) |
| Logs | JSON em stdout (`logging` da stdlib + formatador próprio + filtro de segredos) |
| Testes | pytest, PostgreSQL real em container, servidor HTTP falso (stdlib) e `httpx.MockTransport` |
| Empacotamento | `uv` (lockfile), imagem Docker única, Docker Compose |
| Ambiente | Uma VM sem GPU na Infra Moderna (Nutanix); dev, homologação e produção por variáveis (RNF18) |
| Fuso | Armazenamento em `timestamptz` UTC; apresentação e janelas de agendamento em `America/Sao_Paulo` |

Layout do repositório (base para todas as features):

```
painel-tributario/
  pyproject.toml, uv.lock, Dockerfile, compose.yaml, compose.teste.yaml, .env.exemplo (sem segredos)
  config/fontes.yaml                 # catálogo versionado (§7)
  migracoes/0001_nucleo.sql, 0002_coleta.sql, ...   # numeração global; prefixo da feature no nome
  src/painel/
    nucleo/      config, banco, migracoes, logs, tempo (relógio injetável, São Paulo), arquivos,
                 eventos (publicar + esquemas versionados), auditoria, imutabilidade, batimento
    coleta/      catalogo, normalizacao, http (cliente educado, robots, ritmo), chaves (chave canônica),
                 executor, persistencia, agendador, vigia, coletores/{html,rss,inlabs,
                 planalto_capitulos,calculadora_versao,tabela,api_legislativo}.py
    cli.py       # argparse: painel db migrar | fontes sincronizar|listar|saude | coletar <fonte> |
                 #           coletor executar | vigia executar | eventos listar
  tests/unidade/, tests/integracao/, tests/fixtures/{portais,inlabs,legislativo,svrs,planalto}/
  specs/, referencia/
```

Cada feature ganha seu subpacote (`painel/classificacao`, `painel/alertas`, ...) e seu schema no banco (`coleta`, `classificacao`, `alertas`...). O que for compartilhado fica em `painel.nucleo` e no schema `nucleo`.

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | O `papel` vem do catálogo (configuração humana) e é copiado para captura, item e ocorrência. Nenhum código infere papel. Fonte complementar guarda só título/ementa, link e data, e **nunca** cria item oficial (índice único separado por papel, §5). `in.gov.br` fica numa lista de domínios proibidos validada na sincronização. |
| P2 A IA interpreta, não calcula | A 001 não usa IA. `calculadora_versao` só lê a string de versão e não chama endpoint de cálculo (teste CA001-16 confere as URLs requisitadas). Chave canônica e deduplicação são regras determinísticas. |
| P3 Humano no circuito | A 001 não cria ação nem alerta de conteúdo direto. Ela publica eventos, e as decisões ficam nas features 004 a 006. A troca de catálogo e de frequência exige autor e justificativa e fica na auditoria. |
| P4 Privacidade | A 001 não usa dado de cliente. Segredos INLABS só em variável de ambiente ou cofre, como `SecretStr`. Um filtro de log mascara os valores dos segredos e a mesma higienização vale para `captura.detalhe` e para os payloads de evento (CA001-14). O `.env.exemplo` não tem valores. |
| P5 Falhar alto | Toda falha vira captura `falha` com `tipo_falha`, evento `coleta.falha` e log ERROR. Não existe `except: pass`: qualquer exceção inesperada vira `erro_interno`. Seletor ausente é falha, sem cair no `<body>`. Conteúdo curto e feed vazio também. A regra das 24 h roda no processo `vigia`, separado. |
| P6 CPU primeiro | Coleta é trabalho de E/S, feito em sequência num único processo. Sem IA e sem GPU. |
| P7 Rastreabilidade | Captura, ocorrência e versão de documento guardam URL, hash, data de captura (UTC) e fonte (`fonte_versao_id`). Tabelas normativas e de captura são imutáveis no banco. Mudança de catálogo vira nova `fonte_versao` com auditoria antes/depois. |
| P8 Simplicidade | Um banco para dados, fila/eventos e ritmo. Agendador em processo, sem orquestrador. O `vigia` é um segundo processo da mesma aplicação e da mesma imagem, não uma peça nova. Cada dependência está justificada na §9. Fases futuras não ficam bloqueadas: cadastro manual de norma = nova `natureza` e nova origem de ocorrência; ERP e XML ficam fora. |
| P9 pt-BR | Mensagens, `detalhe` de falha, nomes de eventos, campos de log, CLI e commits em pt-BR. Datas em UTC no banco. `nucleo.tempo` oferece a conversão para America/Sao_Paulo e o formato `dd/mm/aaaa hh:mm`. |
| P10 Cada informação a quem age | Cada evento tem `categoria`. Os de categoria `operacional` e `seguranca` têm esquema fechado, **sem texto de norma**: fonte, URL, tipo de falha, tentativas, horários. A 001 não escolhe destinatário. A 009 mapeia categoria e tipo para as listas fechadas (fiscal, equipe ClearAI). TI interna e SOC não aparecem em lugar nenhum. |

## 4. Arquitetura

```mermaid
flowchart LR
  subgraph VM["VM on-prem (Nutanix) - Docker Compose"]
    subgraph COL["processo coletor"]
      AG["Agendador (tique de 30 s)"] --> EX["Executor de fonte"]
      EX --> REG["Registro de coletores: html, rss, inlabs, planalto_capitulos, calculadora_versao, tabela, api_legislativo"]
      REG --> HTTP["Cliente HTTP educado: user-agent, robots.txt, ritmo por domínio, 3 novas tentativas"]
      EX --> PER["Persistência transacional + outbox"]
    end
    subgraph VIG["processo vigia"]
      V24["Regra das 24 h + batimentos"]
    end
    DB[("PostgreSQL 16: schemas nucleo e coleta")]
    ARQ[["Arquivos imutáveis: sha256/ab/cd/hash"]]
    PER --> DB
    PER --> ARQ
    HTTP -. "reserva de vez por domínio" .-> DB
    AG -. batimento .-> DB
    V24 --> DB
  end
  HTTP --> EXT["Portais oficiais, RSS, INLABS, APIs Câmara e Senado"]
  DB -- "eventos coleta.*" --> F002["002 Normalização"]
  DB -- "eventos operacionais e de segurança" --> F009["009 Alertas"]
  DB -- "visões de saúde" --> F008["008 Saúde da coleta"]
  DB -- "nucleo.auditoria e eventos de segurança" --> F010["010 Auditoria"]
```

**Componentes**

| Componente | Responsabilidade |
| --- | --- |
| Agendador (`coleta.agendador`) | A cada 30 s, lê `coleta.fonte_vigente` e escolhe as fontes ativas vencidas. Executa uma por vez, da mais atrasada para a menos. Grava o batimento. Usa `pg_try_advisory_lock` global: uma segunda instância falha alto e encerra. |
| Executor (`coleta.executor`) | Faz o lock consultivo por fonte (impede execução dupla entre o agendador e `painel coletar`). Chama o coletor, mede a duração e classifica o resultado. Entrega o resultado à persistência. Isola falhas: a falha de uma fonte não interrompe as outras. |
| Coletores | Funções puras de "buscar e interpretar". Recebem a fonte vigente e um contexto (cliente HTTP, arquivos, relógio, segredos, estado anterior somente leitura). Devolvem `ResultadoColeta` ou levantam `FalhaColeta(tipo, detalhe)`. **Não acessam o banco.** |
| Cliente HTTP educado | User-agent fixo, robots.txt (protego, cache de 24 h por host), reserva de vez por domínio no banco (§8 ADR-09), timeout, 1 tentativa + 3 novas (espera de 2 s, 4 s e 8 s; RNF02) só em erro de rede, timeout, 5xx e 429, limite de tamanho por resposta. |
| Persistência | Numa transação: captura, itens, ocorrências, versões de documento, capítulos, tramitações, vínculos e **eventos**. Os arquivos são gravados antes do commit; arquivo órfão é inofensivo e a verificação da 010 o identifica. |
| Vigia (`coleta.vigia`) | Processo separado, laço de 5 min. Aplica a regra das 24 h por fonte e confere o batimento do `coletor`; o `coletor` também confere o do `vigia`. Só lê o banco e publica eventos. Não importa os módulos de coletores. Mais tarde hospeda o despachante da 009 e a verificação de integridade da 010. |

**Fluxo de uma execução**

1. O agendador escolhe a fonte F (vencida), e o executor obtém o lock de F.
2. O coletor busca o conteúdo pelo cliente educado: robots → reserva de vez → GET → tentativas.
3. O conteúdo é normalizado (§7.3) e o hash é comparado com o da última captura bem-sucedida **com a mesma versão de normalização**. Hash igual: `sem_mudanca`.
4. Hash diferente: extrai os candidatos (links, itens de feed, matérias, capítulos, proposições), baixa anexos novos e revalida os existentes (§8 ADR-08), calcula a chave canônica e deduplica.
5. A persistência grava tudo e publica os eventos na mesma transação. Log JSON da execução.
6. Falha em qualquer passo: captura `falha` + evento `coleta.falha` (+ `seguranca.*` quando couber). O estado `com_falha` é derivado.

## 5. Modelo de dados

Dois schemas: `nucleo` (reutilizado por todas as features) e `coleta`. Todo `*_em` é `timestamptz` em UTC. Papéis: `painel_migracao` (dono das tabelas, só nas migrações) e `painel_app` (processos em execução).

**Imutabilidade (vale para toda tabela marcada "I")**

```sql
CREATE FUNCTION nucleo.recusar_alteracao() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Registro imutável: % em %.% não é permitido; crie uma nova versão',
    TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME USING ERRCODE = 'P0001';
END $$;
-- por tabela imutável (gerado pela função nucleo.tornar_imutavel(regclass)):
CREATE TRIGGER imutavel_linha BEFORE UPDATE OR DELETE ON coleta.captura
  FOR EACH ROW EXECUTE FUNCTION nucleo.recusar_alteracao();
CREATE TRIGGER imutavel_trunc BEFORE TRUNCATE ON coleta.captura
  FOR EACH STATEMENT EXECUTE FUNCTION nucleo.recusar_alteracao();
REVOKE UPDATE, DELETE, TRUNCATE ON coleta.captura FROM painel_app;
```

Um teste de migração percorre o catálogo do PostgreSQL e falha se alguma tabela classificada como imutável não tiver os dois gatilhos e as revogações. A 010 reutiliza `nucleo.tornar_imutavel()` nas suas tabelas.

**Schema `nucleo`**

| Tabela | I | Conteúdo / chaves |
| --- | --- | --- |
| `migracao` | sim | `nome` PK, `sha256` do arquivo, `aplicada_em`. O executor recusa arquivo já aplicado com hash diferente. |
| `arquivo` | sim | `sha256` PK (`^[0-9a-f]{64}$`), `tamanho`, `tipo_mime`, `nome_original`, `criado_em`. Registro do original no armazenamento. |
| `evento` | sim | `id` bigserial PK, `tipo`, `categoria` (`conteudo`/`operacional`/`seguranca`), `versao_esquema`, `chave_agrupamento`, `payload` jsonb, `origem` (`coletor`/`vigia`/...), `ocorrido_em`. |
| `evento_consumo` | sim | PK (`consumidor`, `evento_id`), `processado_em`, `resultado`. Consumo por "não existe para o consumidor" evita perder evento quando os ids são confirmados fora de ordem. |
| `auditoria` | sim | `id`, `ocorrido_em`, `ator`, `tipo_ator` (`pessoa`/`sistema`), `entidade`, `entidade_id`, `operacao`, `antes` jsonb, `depois` jsonb, `justificativa`, `origem`. Formato da 010 §5.3; a 010 só acrescenta colunas (ex.: IP) e a tela. |
| `batimento` | não | `processo` PK, `ultimo_em`, `versao`, `host`. Tabela operacional mutável, exceção explícita. |

**Schema `coleta`**

| Tabela | I | Conteúdo / chaves |
| --- | --- | --- |
| `fonte` | sim | `codigo` PK (slug estável, ex.: `cgibs-resolucoes`), `criada_em`. |
| `fonte_versao` | sim | `id` PK, `fonte_codigo`, `numero` (UNIQUE com a fonte), `nome`, `url`, `tipo_coletor`, `papel`, `trilha`, `intervalo` interval NULL, `diaria_apos` time NULL (São Paulo), `parametros` jsonb (validado pelo esquema do tipo), `ativa`, `validada_em` date, `origem` (`config`/`interface`), `alterado_por`, `justificativa`, `criado_em`. CHECK: exatamente um entre `intervalo` e `diaria_apos`; `ativa` exige `validada_em`. |
| `captura` | sim | `id`, `fonte_versao_id`, `url`, `disparo` (`agendado`/`manual`), `iniciada_em`, `capturada_em`, `resultado` (`sucesso`/`sem_mudanca`/`falha`), `tipo_falha` (CHECK: preenchido se e só se falha), `detalhe` (pt-BR, higienizado), `tentativas`, `duracao_ms`, `hash_normalizado`, `versao_normalizacao`, `publicado_em`, `itens_novos`, `conteudo_sha256` (FK arquivo; só quando mudou e a fonte é oficial), `metadados` jsonb. |
| `item` | sim | `id` uuid PK, `papel`, `natureza` (`documento`/`manchete`/`proposicao`/`alteracao_capitulo`/`versao_calculadora`), `trilha`, `chave_canonica` NULL, `chave_referida` NULL (ato citado por manchete ou proposição), `titulo`, `publicado_em`, `linha_de_base` bool, `captura_id`, `criado_em`. |
| `ocorrencia` | sim | `id`, `item_id`, `fonte_versao_id`, `captura_id`, `url`, `titulo_na_fonte`, `publicado_em`, `capturado_em`, `metadados` jsonb (ex.: casa, id na API, situação inicial). UNIQUE (`fonte_codigo`, `url`). |
| `documento` | sim | `id`, `url` UNIQUE (pseudo-URL `inlabs://aaaa-mm-dd/SECAO/arquivo.xml` para o DOU), `item_id`, `criado_em`. |
| `documento_versao` | sim | `id`, `documento_id`, `numero` (UNIQUE com o documento), `sha256` (FK arquivo), `captura_id`, `capturado_em`. Nova versão = hash diferente da **última** versão; a anterior nunca é tocada. |
| `capitulo_versao` | sim | `id`, `documento_versao_id`, `ordem`, `rotulo` ("CAPÍTULO V"), `titulo`, `hash_normalizado`, `texto_sha256` (FK arquivo), `trilha`. |
| `item_capitulo` | sim | `item_id` PK, `capitulo_anterior_id` NULL, `capitulo_novo_id` NULL (capítulo incluído ou removido). |
| `evento_tramitacao` | sim | `id`, `item_id`, `ocorrencia_id`, `id_externo`, `ocorrido_em`, `situacao`, `descricao`, `relevante` bool, `regra_versao`, `captura_id`. UNIQUE (`ocorrencia_id`, `id_externo`). Situação atual = último evento. |
| `vinculo` | sim | `id`, `item_origem_id`, `item_destino_id`, `motivo` (`mesma_chave`/`sancao`/`correspondencia_casa`), `captura_id`, `criado_em`. UNIQUE (origem, destino). |
| `dominio_ritmo` | não | `dominio` PK, `proxima_liberacao`. Mutável, operacional. |

Índices de deduplicação:

```sql
CREATE UNIQUE INDEX item_oficial_chave ON coleta.item (chave_canonica)
  WHERE papel = 'oficial' AND chave_canonica IS NOT NULL;
CREATE UNIQUE INDEX item_proposicao_chave ON coleta.item (chave_canonica)
  WHERE natureza = 'proposicao';
```

Sem chave extraível, a chave do item oficial é `sha256:<hash do primeiro original>` (spec §6.4). Manchete complementar tem `chave_canonica` NULL e é deduplicada pela ocorrência (fonte + URL).

**Visões (contrato de leitura)**

- `coleta.fonte_vigente`: última `fonte_versao` de cada fonte.
- `coleta.fonte_saude`: `codigo`, `nome`, `papel`, `trilha`, `ativa`, `ultimo_sucesso_em` (sucesso ou sem mudança), `ultima_captura_em`, `estado` (`ok`/`com_falha`/`nunca_coletada`/`inativa`), `tipo_falha_atual`, `falhas_consecutivas`, `limiar_vigilancia`. `com_falha` = última captura falhou **ou** limiar das 24 h estourado.
- `coleta.ultima_atualizacao`: maior `ultimo_sucesso_em` entre as fontes ativas, mais o indicador "há fonte com falha" (008 §5.2).
- `coleta.item_pendente_ato_oficial`: item complementar sem `vinculo` para item oficial (a marca "buscar ato oficial" é derivada, não um campo atualizado).
- `coleta.metrica_coletor`: por fonte e tipo, em janelas de 24 h e 7 dias: sucessos, sem mudança, falhas por tipo, duração p50/p95, itens novos.

## 6. Contratos com outras features

Os eventos são publicados na mesma transação dos dados (outbox). Os payloads são modelos pydantic versionados em `painel/nucleo/eventos/esquemas.py`. Mudança incompatível = `versao_esquema` nova.

| Evento (`tipo`) | Categoria | Payload | Consumidor |
| --- | --- | --- | --- |
| `coleta.item_criado` | conteudo | `item_id`, `papel`, `natureza`, `trilha`, `fonte_codigo`, `linha_de_base` | 002 (classificar), 004 |
| `coleta.ocorrencia_adicionada` | conteudo | `item_id`, `ocorrencia_id`, `fonte_codigo` | 008, 009 (CA009-08: não realertar) |
| `coleta.documento_nova_versao` | conteudo | `documento_id`, `documento_versao_id`, `versao_anterior_id` (NULL na 1ª), `item_id`, `sha256`, `sha256_anterior` | 002 (extração, diff de NT) |
| `coleta.tabela_nova_versao` | conteudo | idem, com `fonte_codigo` SVRS | 002 §5.5 |
| `coleta.capitulo_alterado` | conteudo | `item_id`, `capitulo_anterior_id`, `capitulo_novo_id`, `trilha` | 002, 004 |
| `coleta.tramitacao` | conteudo | `item_id`, `evento_tramitacao_id`, `relevante` | 008, 004 |
| `coleta.vinculo_criado` | conteudo | `item_origem_id`, `item_destino_id`, `motivo` | 005 (encerra "buscar ato oficial"), 008 |
| `coleta.falha` | operacional | `fonte_codigo`, `fonte_nome`, `url`, `tipo_falha`, `tentativas`, `ocorrido_em`, `ultimo_sucesso_em`, `captura_id`; `chave_agrupamento = falha:<fonte>` | 009 (fiscal + equipe ClearAI) |
| `coleta.fonte_normalizada` | operacional | `fonte_codigo`, `fonte_nome`, `voltou_em`, `falhou_desde` | 009 (aviso de normalização, CA009-07) |
| `coleta.sem_sucesso_24h` | operacional | `fonte_codigo`, `fonte_nome`, `ultimo_sucesso_em`, `limiar_horas`; emitido uma vez por episódio | 009 |
| `coleta.processo_parado` | operacional | `processo` (`coletor`/`vigia`), `ultimo_batimento_em` | 009 |
| `seguranca.credencial_ausente` / `seguranca.credencial_recusada` / `seguranca.acesso_bloqueado` | seguranca | `fonte_codigo`, `dominio`, `ocorrido_em`, `motivo` (sem segredo) | 009 (equipe ClearAI), 010 |

**002**: consome os eventos de conteúdo. Lê o original por `nucleo.arquivo` + `painel.nucleo.arquivos.abrir(sha256)`. A fila de trabalho assíncrono (P6) é decidida no plano 002, com o padrão base `SELECT … FOR UPDATE SKIP LOCKED` no PostgreSQL.
**008**: lê `coleta.fonte_saude`, `coleta.ultima_atualizacao`, item → ocorrências → `documento_versao` (hash, data de captura). Converte para São Paulo com `nucleo.tempo`.
**009**: consome `nucleo.evento` por `nucleo.evento_consumo` e decide destinatários pela categoria e pelo tipo. Agrupa por `chave_agrupamento` até `coleta.fonte_normalizada`. **Até a 009 entrar (16 a 20/11)**, os eventos se acumulam sem perda e ficam visíveis em `painel eventos listar` e no log ERROR. Na ativação, a 009 só envia o que ainda estiver em aberto (fonte ainda `com_falha`), sem despejar o histórico.
**010**: herda `nucleo.auditoria` (antes da 010, `ator` = operador da sincronização, `tipo_ator` = `sistema` ou `pessoa` conforme o caso), `nucleo.tornar_imutavel()`, os eventos `seguranca.*` e `nucleo.arquivo` para a verificação periódica de hash (CA010-08), que roda no processo `vigia`.

Critérios de alerta (CA001-11, 12, 14, 21, 22, 27): na 001 são aceitos **no nível do evento** (tipo, categoria e payload corretos). A entrega por Teams e e-mail é aceita na 009 (CA009-10).

## 7. Configuração das fontes e dos coletores

### 7.1 Variáveis de ambiente (prefixo `PAINEL_`)

| Variável | Uso | Ausente |
| --- | --- | --- |
| `PAINEL_BANCO_URL` | conexão `painel_app` | processo não sobe |
| `PAINEL_ARQUIVOS_DIR` | raiz do armazenamento de originais | não sobe |
| `PAINEL_CONTATO_UA` | contato no user-agent (D001-10) | não sobe |
| `PAINEL_AMBIENTE` | `dev`/`homologacao`/`producao` | não sobe |
| `INLABS_EMAIL`, `INLABS_SENHA` | credenciais (cofre ou env) | fonte DOU ativa → falha `credencial_ausente` + evento de segurança a cada execução |
| `HTTPS_PROXY`, `NO_PROXY`, `SSL_CERT_FILE` | rede corporativa (D001-11) | conexão direta |

User-agent: `PainelTributarioClearIT/<versão> (+<PAINEL_CONTATO_UA>)`. O mesmo token é usado para casar com o robots.txt.

### 7.2 Catálogo `config/fontes.yaml`

```yaml
versao_formato: 1
padroes: { minimo_caracteres: 200, timeout_s: 30, tamanho_max_mb: 100 }
dominios_proibidos: [in.gov.br, www.in.gov.br]
fontes:
  - codigo: cgibs-resolucoes
    nome: "CGIBS — Resoluções"
    url: https://cgibs.gov.br/resolucoes
    tipo: html
    papel: oficial
    trilha: geral
    frequencia: { intervalo: 6h }          # ou { diaria_apos: "06:30" } (São Paulo)
    ativa: false                           # só vira true com validada_em (D001-02)
    validada_em: null
    parametros:
      seletor_conteudo: "main"
      seletor_links: "a[href]"
      filtro_link: '\.pdf$|/resolucao'
      ruidos: ['atualizado em \d{2}/\d{2}/\d{4}']
      regra_chave: resolucao_cgibs         # nome de regra em painel/coleta/chaves.py
```

`painel fontes sincronizar --justificativa "..."`:
- valida o arquivo inteiro (pydantic, parâmetros validados pelo esquema de cada tipo de coletor);
- compara com `fonte_vigente` e cria nova `fonte_versao` só para o que mudou;
- registra `auditoria` com antes e depois;
- fonte que sai do arquivo vira versão com `ativa=false` (nunca é apagada).

Qualquer erro aborta tudo, sem aplicação parcial.

**D001-05 (em aberto). Suposição do plano:** o catálogo é mantido pela **equipe ClearAI** por configuração versionada, porque a interface (008) e o SSO (010) só existem depois de 16/11. Isso cobre CA001-19 com `ator` = operador e a justificativa obrigatória.
**Se a resposta for "administradoras pela interface":** a tela da 008/010 chama o mesmo serviço `catalogo.registrar_versao(fonte, mudancas, ator, justificativa)` com `origem='interface'`. O YAML passa a ser só carga inicial, e a sincronização deixa de sobrescrever os campos de negócio. Saída intermediária possível: as administradoras editam `frequencia` e `ativa` pela interface, e a ClearAI mantém URL, seletores e tipo no YAML. O schema já comporta as três saídas.

### 7.3 Normalização e hash

Base, versionada como `VERSAO_NORMALIZACAO` no código:
1. NFC;
2. remover `<script>`, `<style>` e comentários;
3. espaços colapsados e minúsculas;
4. remover horários `hh:mm[:ss]`;
5. aplicar os `ruidos` da fonte.

Comparação só entre capturas com a mesma versão de normalização e os mesmos `ruidos`. Se uma das duas mudar, a captura seguinte vira **nova linha de base** e é tratada como mudança apenas para reprocessar links: links já conhecidos não geram item.

### 7.4 Tipos de coletor

| Tipo | Parâmetros principais | Resultado / regras específicas |
| --- | --- | --- |
| `html` | `seletor_conteudo` (obrigatório), `seletor_links`, `filtro_link`, `ignorar_links_em`, `excluir_link`, `incluir_link`, `seletor_data`, `seletor_item`, `seletor_titulo`, `ignorar_no_rotulo`, `tipos_ato`, `modelo_titulo`, `modelo_chave`, `ano_na_url`, `nao_baixar_link`, `fuso_data`, `seletor_documento`, `ruidos`, `regra_chave`, `minimo_caracteres`, `baixar_anexos`, `dominios_permitidos` | Seletor ausente = `seletor_ausente`. Links novos = candidatos, exceto o link para a própria página, os dentro de `ignorar_links_em` (padrão: compartilhamento, tags e paginação do Plone do gov.br) e as URLs de `excluir_link` (padrão: `@@search`). Título: texto do link; rótulo genérico (copiar/compartilhar/imprimir, só número) → `title` do link → `<h1>`/`<title>` da página do ato. Fonte oficial: anexo (PDF/XML) ou o próprio HTML arquivado; `seletor_documento` escolhe o conteúdo principal na extração (20/12/2026). `incluir_link` (regex, lista de permissão da URL do documento, ex.: `/noticias/<número>` da Sefaz-AM) é aplicado depois da contagem da quebra silenciosa (diferente de `filtro_link`). `publicado_em`: `seletor_data` dentro do item do link na lista (o ancestral mais próximo com uma única data e sem link de outro documento; lê `datetime`/`content`/`title` ou o texto, dd/mm/aaaa [hhhmm] ou ISO 8601); senão, na página HTML do ato baixada (`article:published_time`/`datePublished`, `.documentPublished` ou "Publicado em" do `.documentByLine` do Plone). Sem fuso = `fuso_data` (padrão America/Manaus; gov.br usa America/Sao_Paulo); só data = meia-noite. A captura recebe a data mais recente da lista, como no `rss` (homologação de 20/12/2026). Com `seletor_item` (ex.: `.panel` do CGIBS), data e título valem por item: `seletor_titulo` dá o título e a base da `regra_chave` do 1º documento do item; os demais documentos do item ficam "título — texto do link", sem chave de ato; `ignorar_no_rotulo` tira do rótulo/título textos como "(.pdf 481,30 KBytes)" (21/12/2026). Título e chave por modelo (listas de legislação da Suframa, 22/12/2026: tabela Número | Publicação | Descrição, link só com o número e apontando para o Planalto/DOU): `tipos_ato` = lista de regras `{tipo, url, texto}` (regex sem caixa; `url` casa com a URL do link, `texto` com o texto do item ou, sem item, do link; vale a 1ª que casa), `modelo_titulo` e `modelo_chave` = listas de modelos com os campos `{tipo}`, `{numero}` (1º número do texto do link, ex.: "12.955"), `{texto}` (texto do link), `{titulo}` (`seletor_titulo`) e `{ano}` (1º grupo preenchido de `ano_na_url`, senão o ano da data do item); vale o 1º modelo com todos os campos preenchidos, nenhum = comportamento sem modelo. Com `modelo_chave`, a `regra_chave` só recebe o texto do modelo (ex.: "Decreto nº 12.955/2026" → `decreto:12955/2026`), nunca a descrição (que cita outros atos); sem modelo preenchido não há chave da lista (a página do ato baixada ainda pode dar a chave pelo `<h1>`). Tipo desconhecido não é inventado: o título fica só com a descrição. `nao_baixar_link` (regex): o link vira candidato só com título, data e chave da lista, sem nenhuma requisição (in.gov.br, que bloqueia robôs; documento de outra fonte, como a LC 214 do `planalto-lc214`, que recebe só a ocorrência pela chave). `chave_ato` passou a reconhecer `decreto-lei` (antes "Decreto-Lei nº 288" virava `lei:288/…`) e `emenda-constitucional`. Mudança de parâmetros não refaz a linha de base (ela é por fonte, D001-14): fonte que passa a enxergar itens antigos exige `painel fontes refazer-linha-de-base` antes da coleta. |
| `rss` | `minimo_itens_historico` (padrão 3) | Hash sobre a lista ordenada (título, link). Guarda **só** título, link e data (`pubDate` RFC 822 / Atom ISO). Não arquiva o feed bruto. Feed vazio quando as 3 últimas capturas de sucesso tinham itens = `feed_vazio`. |
| `inlabs` | `secoes` (padrão `[DO1]`, D001-07), `termos` (pré-filtro, D001-15), `prazo_publicacao` ("10:00") | Login verificado explicitamente. Data da edição em America/Sao_Paulo. ZIP ausente em dia útil depois do prazo = `zip_ausente`. ZIP não iniciado por `PK` ou corrompido = `zip_invalido`. Limite de tamanho descompactado e de nº de arquivos. XML sem resolver entidades nem acessar a rede. |
| `planalto_capitulos` | `padrao_capitulo`, `capitulo_trilha_zfm` (regex do título, ex.: "Zona Franca de Manaus") | Segmenta por capítulo e calcula hash por capítulo. Capítulo alterado, incluído ou removido gera item `alteracao_capitulo` com textos anterior e novo arquivados. |
| `calculadora_versao` | `url`, `extrator` (caminho JSON, regex ou cabeçalho), conforme D001-04 | Só lê a versão. Versão igual = `sem_mudanca`. Versão nova = item "Nova versão da base da Calculadora: X → Y". |
| `tabela` | `url` ou `seletor_link_arquivo`, `formato` (D001-12), `colunas_obrigatorias`, `minimo_linhas` | Hash do arquivo. Hash novo = `documento_versao` + `coleta.tabela_nova_versao`. Arquivo ilegível, sem colunas ou abaixo do mínimo = `formato_invalido`. |
| `api_legislativo` | `casa` (`camara`/`senado`), `termos` (LC 214/2025, LC 227/2026, IBS, CBS, reforma tributária), `andamentos_relevantes` (D001-13), `campos_obrigatorios` | Busca por termos em ementa e indexação e acompanha as proposições já conhecidas. Um item por proposição e eventos de tramitação. Sanção + norma gerada informada pela API → `chave_referida` → vínculo quando a lei for coletada. Correspondência entre casas → ocorrência no mesmo item. Termos casados por palavra inteira, sem diferenciar acento nem caixa. |

Contrato (interface, não é código de produção):

```python
class Coletor(Protocol):
    tipo: ClassVar[str]                     # "html", "rss", ...
    Parametros: ClassVar[type[BaseModel]]   # valida fonte_versao.parametros na sincronização
    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta: ...
# ResultadoColeta: hash_normalizado, publicado_em, conteudo (bytes|None), candidatos[Candidato],
#   capitulos[...], tramitacoes[...], metadados.  Falha: raise FalhaColeta(tipo_falha, detalhe_pt_br)
```

## 8. Decisões técnicas (ADRs curtos)

**ADR-01 Monólito modular em um pacote.**
- Contexto: 10 features, uma VM e uma equipe pequena.
- Decisão: um pacote `painel` com subpacotes por feature e processos distintos pela CLI, todos na mesma imagem.
- Alternativas: microsserviços (descartados, P8).
- Consequência: deploy único; as fronteiras entre features ficam nos schemas e eventos.

**ADR-02 psycopg 3 + SQL explícito; migrações em SQL puro com executor próprio.**
- Contexto: o schema depende de gatilhos, papéis, índices parciais e visões.
- Decisão: arquivos `migracoes/NNNN_*.sql` aplicados em ordem dentro de transação, registrados com hash em `nucleo.migracao`.
- Alternativas: SQLAlchemy + Alembic (autogerar ajuda pouco com gatilhos e GRANTs e traz um ORM sem necessidade).
- Consequência: sem migração automática de "down"; correção = nova migração.

**ADR-03 Agendador em processo dirigido pelo banco.**
- Contexto: P8 proíbe orquestrador; a frequência muda por configuração (CA001-19); reinícios não podem perder coletas.
- Decisão: tique de 30 s que consulta as fontes vencidas.
  - Fonte com `intervalo`: vence com a última tentativa + intervalo.
  - Fonte com `diaria_apos`: vence quando não houve tentativa no dia (São Paulo) e a hora já passou.
  - Depois de uma falha, nova tentativa em `reintento_apos_falha` (padrão 1 h).
- Alternativas: APScheduler (o estado do agendamento duplicaria o catálogo; um repositório de jobs em memória perde tudo no reinício); cron ou systemd (fora do processo e sem acesso ao catálogo).
- Consequência: processo parado → fontes atrasadas executam ao voltar; a mudança de frequência vale no próximo tique.

**ADR-04 Vigia em processo separado + batimentos cruzados.**
- Contexto: P5 e §6.8 exigem detectar o agendador parado.
- Decisão: processo `vigia` com laço de 5 min, que só depende do banco.
  - Aplica o limite das 24 h por fonte (§13, D001-16).
  - Batimento do `coletor` com mais de 10 min → `coleta.processo_parado`.
  - O `coletor` vigia o batimento do `vigia`.
  - O Compose usa `restart: unless-stopped` e healthcheck pelo batimento.
- Alternativas: thread no mesmo processo (morre junto); pg_cron (extensão a mais e lógica em PL/pgSQL).
- Consequência: se a VM ou o banco caírem, ninguém alerta. Fica como ponto em aberto de observabilidade externa (§12).

**ADR-05 Outbox de eventos no PostgreSQL.**
- Contexto: a 009 chega 2 semanas depois, e a 002 precisa de "nova versão".
- Decisão: `nucleo.evento` imutável, gravado na transação dos dados; consumidores registram o consumo em `nucleo.evento_consumo`; leitura por varredura (1 min basta para o limite de 15 min do RF34).
- Alternativas: chamar a 009 direto (acoplamento e retrabalho); fila externa como RabbitMQ ou Redis (peça a mais, P8); LISTEN/NOTIFY sozinho (perde mensagem se ninguém estiver ouvindo).
- Consequência: nada se perde antes da 009 entrar.

**ADR-06 Auditoria criada já na forma da 010.**
- Contexto: o CA001-19 exige auditoria antes da 010.
- Decisão: `nucleo.auditoria` imutável com as colunas da 010 §5.3; antes do SSO, `ator` = operador informado na CLI.
- Alternativas: log de arquivo (não consultável; retrabalho).
- Consequência: a 010 só acrescenta colunas e a tela.

**ADR-07 Imutabilidade por papéis + gatilhos.**
- Contexto: a 010 §5.4 pede bloqueio no banco.
- Decisão: REVOKE UPDATE, DELETE e TRUNCATE para `painel_app`, mais gatilhos que também valem para o dono. Teste que garante a cobertura de toda tabela imutável.
- Alternativas: só REVOKE (um GRANT errado desfaz a proteção); só aplicação (não atende à 010).
- Consequência: expurgo por retenção (D001-09) exige procedimento de manutenção documentado, com papel próprio, fora do MVP.

**ADR-08 Originais em sistema de arquivos endereçado por conteúdo.**
- Contexto: RF04 e P7 exigem original imutável com SHA-256, numa VM on-prem.
- Decisão: `PAINEL_ARQUIVOS_DIR/sha256/ab/cd/<hash>`, gravado em arquivo temporário, `fsync`, `rename` atômico e `chmod 0444`. O mesmo conteúdo é guardado uma vez só. Interface `Armazenamento` (`salvar`, `abrir`, `verificar`). Na revalidação, o anexo já conhecido é reconsultado com GET condicional (`ETag`/`If-Modified-Since`) quando o servidor oferece; sem isso, uma vez por dia.
- Alternativas: bytea no banco (incha o banco e o backup); objeto S3 (Nutanix Objects, MinIO) com bloqueio WORM, mais forte, mas é peça nova e fica como adaptador futuro.
- Consequência: a imutabilidade no disco depende de permissões e da verificação de hash da 010. O volume precisa entrar no backup (RNF16).

**ADR-09 Limite de 2 s por domínio reservado no banco.**
- Contexto: limite compartilhado entre fontes, anexos, robots, novas tentativas e execução manual em paralelo.
- Decisão: reserva atômica de vez por host (`www.gov.br` agrupa Receita e NFS-e):

```sql
INSERT INTO coleta.dominio_ritmo AS r (dominio, proxima_liberacao)
VALUES (%(d)s, clock_timestamp() + interval '2 s')
ON CONFLICT (dominio) DO UPDATE
  SET proxima_liberacao = greatest(r.proxima_liberacao, clock_timestamp()) + interval '2 s'
RETURNING greatest(0, extract(epoch FROM r.proxima_liberacao - interval '2 s' - clock_timestamp())) AS esperar_s;
```

  (No caminho do INSERT, `esperar_s` é 0.)
- Alternativas: dicionário em memória como no protótipo (não cobre dois processos).
- Consequência: uma ida ao banco por requisição, irrelevante neste volume.

**ADR-10 Catálogo em YAML versionado sincronizado para tabela versionada.**
- Decisão: ver §7.2.
- Alternativa: catálogo só no código (viola RNF19) ou só na tabela (sem revisão por PR antes da 010).

**ADR-11 Observabilidade sem amarrar ferramenta.**
- Contexto: o RNF17 cita Dynatrace; a spec não fixou ferramenta.
- Decisão: logs JSON em stdout; métricas **derivadas do banco** (`coleta.metrica_coletor`, fonte da verdade).
- Alternativas: `prometheus_client` ou OpenTelemetry agora (dependência antes de saber o destino).
- Consequência: o exportador (OTLP/Prometheus lido pelo OneAgent, ou outro) vira um adaptador pequeno quando a ferramenta for decidida (§13).

**ADR-12 Implantação com Docker Compose na VM.**
- Decisão: serviços `db`, `migrar`, `coletor` e `vigia` (e depois `web`), com a mesma imagem para tudo.
- Alternativas: unidades systemd com venv (acopla ao SO e é menos portável entre Nutanix e nuvem).
- Consequência: exige Docker na VM, que é uma suposição (§13).

**Divergências do protótipo que não são herdadas** (`referencia/coletor.py`):

| Linha | Problema no protótipo | Comportamento no plano |
| --- | --- | --- |
| 101–112 | SQLite | PostgreSQL |
| 131–135 | erro ao baixar robots = tudo liberado | RFC 9309: 4xx = liberado; 5xx ou rede = bloqueado e **falha** `robots_indisponivel` |
| 146–155 | nova tentativa também em 4xx | só rede, timeout, 5xx e 429 |
| 195 | seletor ausente cai no `<body>` | falha `seletor_ausente` |
| 231–233 e 240–242 | credencial ausente e ZIP indisponível viram só `warning` | falha + evento |
| 234 | `date.today()` no fuso do servidor | data da edição em America/Sao_Paulo |
| 235–237 | login não verificado; sessão fora do cliente educado | login verificado; todo acesso pelo cliente educado |
| 248 | `errors="ignore"` | falha `formato_invalido` |
| 336–339 | falha só em tabela local | captura `falha` + evento |

O que se aproveita: user-agent e intervalo (48–49), estrutura do cliente (120–156), `normalizar` (160–163), leitura de RSS (171–187), fluxo INLABS (227–265) e catálogo e URLs (72–97).

## 9. Dependências e justificativas

| Dependência | Justificativa (1 linha) | Alternativa descartada |
| --- | --- | --- |
| PostgreSQL 16 + pgvector (imagem `pgvector/pgvector:pg16`) | Exigido pela constituição; a extensão é criada na 0001 para o problema de imagem aparecer cedo | — |
| psycopg[binary] 3 | Driver nativo, COPY e advisory locks; adaptador pgvector depois | SQLAlchemy (ADR-02) |
| httpx | Timeouts por fase, proxy por env e `MockTransport` para testes sem dependência extra | requests (do protótipo; testes exigiriam outra biblioteca de simulação) |
| beautifulsoup4 + lxml | Já usados no protótipo; HTML e XML (INLABS, RSS) tolerantes | selectolax (sem XML), feedparser (mais uma dependência para o que o bs4 já faz) |
| protego | Parser de robots.txt conforme a RFC 9309 (curingas `*` e `$`) | `urllib.robotparser` (não trata curingas) |
| pydantic 2 + pydantic-settings | Valida catálogo, parâmetros e payloads de evento; `SecretStr` evita segredo em repr e log; reusado pelos schemas da IA (P2) | dataclasses + validação manual |
| PyYAML (`safe_load`) | Catálogo legível e revisável em PR; mesmo formato do Perfil Fiscal (003) | TOML (pior para listas aninhadas) |
| tzdata | Garante `zoneinfo` America/Sao_Paulo em imagem enxuta | depender do tzdata do SO |
| openpyxl (**condicional**) | Só se a tabela SVRS for XLSX (D001-12) | — (CSV usa stdlib; PDF depende da extração da 002) |
| pytest (dev) | Padrão de testes | unittest (mais verboso) |
| ruff (dev) | Lint e formatação numa ferramenta só | flake8 + black + isort |
| uv (build) | Lockfile reproduzível e build rápido | pip-tools |
| Docker / Compose (infra) | Mesmo artefato em dev, homologação e produção, on-prem ou nuvem | systemd + venv (ADR-12) |

Sem dependência nova para: agendador, logs JSON, servidor HTTP falso (stdlib `http.server`), ZIP e CLI (`argparse`).

## 10. Estratégia de testes

Padrão base para todo o projeto:
- `tests/unidade`: puro, sem banco nem rede.
- `tests/integracao`: PostgreSQL 16 real via `compose.teste.yaml`. Cada teste roda num banco clonado de um template já migrado (`CREATE DATABASE … TEMPLATE`), porque os gatilhos impedem limpar com DELETE.
- Relógio injetável (`nucleo.tempo.Relogio`) e servidor HTTP falso (fixture stdlib) que serve `tests/fixtures/*`, registra horário, caminho e cabeçalhos de cada requisição e permite trocar a resposta entre chamadas.
- Hosts distintos simulados por `127.0.0.1`/`127.0.0.2`/`localhost`.
- **Nenhum teste acessa portal real.** Marca `lento` para o teste de ritmo.
- As fixtures de portais são sintéticas até a D001-02; depois, cópias reais higienizadas, que também servem ao teste diário de parser (RNF20, fora do escopo da 001 mas não bloqueado).

| CA | Tipo | Como testar |
| --- | --- | --- |
| 01 | integração | Fonte `intervalo: 6h`; relógio avança 5h59 (nada) e 6h (coleta). Captura com URL, `publicado_em` da fixture, `capturada_em` e hash. Unidade: cálculo de vencimento (intervalo e janela diária). |
| 02 | integração | Mesma fixture servida 2×. A 2ª é `sem_mudanca`, 0 itens e 0 eventos `item_criado`. |
| 03 | unidade + integração | Duas fixtures que diferem só em "Acesso em 29/10/2026 10:31". Hash igual. |
| 04 | integração | Fixture CGIBS com "Resolução CGIBS nº 5/2026" e ZIP INLABS falso com `Identifica` "RESOLUÇÃO CGIBS Nº 5, DE …". Resultado: 1 item e 2 ocorrências. Unidade: tabela de títulos reais → chave canônica (inclui casos que **não** podem casar). |
| 05 | integração | RSS fixture. Item `complementar`/`manchete` só com título, link e data; nenhum arquivo do feed salvo; aparece em `item_pendente_ato_oficial`. Tentar inserir item oficial a partir de fonte complementar falha. |
| 06 | integração | HTML com link para PDF fixture. Arquivo existe, SHA-256 recalculado confere, item → documento → versão 1. |
| 07 | integração | Servidor troca o PDF na mesma URL. Versão 2 criada, arquivo da versão 1 intacto, evento `documento_nova_versao` com os dois hashes. |
| 08 | unidade + integração | robots `Disallow` com curinga. O log do servidor tem 0 requisições ao caminho; falha `robots`; eventos `coleta.falha` e `seguranca.acesso_bloqueado`. robots com 503 → falha. |
| 09 | integração (lenta) | 5 fontes no mesmo host, mais anexos e robots, e uma execução manual paralela em outra thread. Intervalo mínimo entre requisições observado pelo servidor ≥ 2,0 s. |
| 10 | integração | O servidor confere o `User-Agent` de **todas** as requisições (robots, página, anexos, INLABS, APIs). |
| 11 | integração | Fixture sem o seletor. `falha`/`seletor_ausente`, evento `coleta.falha` com payload sem texto da página, `fonte_saude.estado = com_falha`. |
| 12 | integração | 200 com 50 caracteres. `falha`/`conteudo_curto`, sem `sem_mudanca`. |
| 13 | integração | INLABS falso (login + ZIP montado com XMLs fixture) por `url_base` configurável e credenciais falsas por monkeypatch. Matérias selecionadas viram itens com XML arquivado e hash. |
| 14 | integração | Sem variável → `credencial_ausente`. Login recusado → `credencial_recusada`, sem nova tentativa de login. Os dois geram evento `seguranca.*`. O teste procura a senha falsa em todos os registros de log, `captura.detalhe` e payloads e exige 0 ocorrências. |
| 15 | integração | LC 214 v1 e v2 (fixture) diferindo só no capítulo da ZFM. 1 item `alteracao_capitulo` com trilha `zona_franca` e textos anterior e novo arquivados; nenhum item para os outros capítulos. |
| 16 | integração | Servidor responde X e depois Y. Item "Nova versão da base da Calculadora: X → Y". O servidor recebeu só a URL de versão. Formato real bloqueado por D001-04. |
| 17 | integração | X e X. Captura `sem_mudanca` (conta como sucesso), 0 itens. |
| 18 | integração | `caplog`: cada linha é JSON com `fonte`, `url`, `duracao_ms`, `resultado`, `itens_novos`. `coleta.metrica_coletor` reflete sucesso e falha da execução. |
| 19 | integração | `fontes.yaml` muda de 6h para 2h e roda `sincronizar`. Nova `fonte_versao` e `auditoria` com antes e depois. Com o relógio falso, a próxima coleta acontece com 2h. |
| 20 | integração | Arquivo H1 e depois H2. Versão 2, versão 1 preservada, evento `tabela_nova_versao`. |
| 21 | integração | Arquivo sem as colunas obrigatórias. `falha`/`formato_invalido` e `com_falha`. Fixture no formato suposto até a D001-12. |
| 22 | integração | Último sucesso 25 h atrás (relógio falso), processo `coletor` **não iniciado**, roda só o `vigia`. Evento `sem_sucesso_24h` com a fonte e a data; 2ª execução não duplica. Teste de importação: `coleta.vigia` não importa `coleta.coletores`. |
| 23 | integração | JSON fixture da Câmara com PLP que cita a LC 214/2025. Item `complementar`/`proposicao` com tipo, número, ano, ementa, situação e link, sem inteiro teor. |
| 24 | integração | Sequência de andamentos: aprovação em plenário → `evento_tramitacao.relevante = true`; designação de relator → `false`. Contagem de itens inalterada. |
| 25 | integração | Proposição sancionada com norma gerada "LC 227/2026" e depois ZIP INLABS com a LC. `vinculo` com motivo `sancao`; item sai de `item_pendente_ato_oficial`. |
| 26 | integração | Matéria do Senado com correspondência ao PLP da Câmara. Ocorrência nova no mesmo item. |
| 27 | integração | Senado sem campos obrigatórios. `falha`/`formato_invalido`, evento e `com_falha`. |
| 28 | unidade + integração | Ementa com "CBS" e sem LC 214/227 → coletada. Unidade: casamento por palavra inteira ("CBS" sim, "CBSX" não; "reforma tributária" com e sem acento). |

Testes de base (não ligados a um CA): UPDATE, DELETE e TRUNCATE recusados em toda tabela imutável (também como dono); executor de migrações recusa arquivo alterado; publicação de evento falha se o payload operacional tiver campo fora do esquema.

## 11. Ordem de implementação

Um commit por tarefa, em pt-BR, com teste junto. Nenhuma tarefa começa antes da aprovação da spec e deste plano. A coluna "Bloqueio" aponta dependências de dúvidas.

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T00 | `git init`, `pyproject` (uv), ruff, pytest, layout `src/painel`, Dockerfile, `compose.yaml`, `compose.teste.yaml`, `.env.exemplo` | base | Docker na VM (§13) |
| T01 | `nucleo.config` (pydantic-settings, falha se faltar variável), `nucleo.tempo` (relógio, São Paulo), `nucleo.logs` (JSON + filtro de segredos) | 14 (parte), 18 (parte) | — |
| T02 | Executor de migrações + `0001_nucleo.sql` (papéis, `tornar_imutavel`, migracao, arquivo, evento, evento_consumo, auditoria, batimento, extensão vector) + teste de imutabilidade | base 010 | — |
| T03 | `nucleo.arquivos` (endereçado por conteúdo, `salvar`/`abrir`/`verificar`) | 06 (parte) | — |
| T04 | `nucleo.eventos` (publicar, esquemas versionados, `painel eventos listar`) e `nucleo.auditoria` | contratos §6 | — |
| T05 | `0002_coleta.sql` (tabelas, índices e visões da §5) | base | — |
| T06 | Catálogo: modelo YAML, `fontes sincronizar` com versões e auditoria, domínios proibidos, regra "ativa exige validada_em" | 19 (parte) | — |
| T07 | Normalização + hash versionado | 03 | — |
| T08 | Servidor HTTP falso (fixture) + cliente educado: UA, robots (protego), ritmo no banco, tentativas, limite de tamanho | 08, 09, 10 | — |
| T09 | Contrato `Coletor`, executor, persistência transacional, classificação de falhas, eventos de falha e normalização (com coletor de teste) | 11, 12 (núcleo) | — |
| T10 | Coletor `html` (links, anexos, versões de documento, revalidação condicional) | 01, 02, 06, 07, 11, 12 | — |
| T11 | `coleta.chaves`: regras de chave canônica, deduplicação, vínculo complementar → oficial | 04 (parte) | — |
| T12 | Coletor `rss` | 05 | — |
| T13 | Coletor `inlabs` | 04, 13, 14 | D001-07, D001-15 (parâmetros com padrão) |
| T14 | Coletor `planalto_capitulos` | 15 | — |
| T15 | Coletor `api_legislativo`: Câmara (busca, tramitação) | 23, 24, 28 | D001-13 (lista padrão da §6.11) |
| T16 | `api_legislativo`: Senado, correspondência entre casas, sanção → vínculo | 25, 26, 27 | — |
| T17 | Coletor `tabela`: download, hash, versão, evento; validação por formato | 20, 21 | D001-12 (só a validação) |
| T18 | Coletor `calculadora_versao` | 16, 17 | **D001-04** |
| T19 | Agendador (tique, janela diária, lock global e por fonte, reintento após falha, batimento) + `coletor executar` | 01, 19 | — |
| T20 | Vigia (limite por fonte, episódios, batimentos cruzados) + `vigia executar` | 22 | D001-16 (limite) |
| T21 | Visões de saúde e métricas + `fontes saude` | 18 | — |
| T22 | `config/fontes.yaml` com o catálogo inicial, todas `ativa: false`, e fixtures reais higienizadas | catálogo | **D001-02**, D001-03, D001-08 |
| T23 | Compose de produção, runbook curto (subir, sincronizar, ativar fonte, ler eventos) | implantação | D001-10, D001-11 |

Prioridade na semana: T00 a T06 primeiro, porque destravam a 002 e a 003, que correm em paralelo. Depois T07 a T12, T19 a T21, e por fim T13 a T18 e T22 a T23.

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| Portais mudam o layout sem aviso | Coleta para | Falha por seletor ou mínimo de conteúdo (P5); fixtures reais e teste de parser; `validada_em` por fonte |
| Deduplicação junta normas distintas (regex de chave errada) | Item some no meio de outro | Regras conservadoras e testadas com títulos reais; nunca deduplicar por similaridade de título; na dúvida, chave por hash (item separado) |
| Carga inicial gera centenas de itens antigos | Inunda 002/004 (LLM em CPU) e alertas | `linha_de_base` na 1ª captura de cada fonte (D001-14) |
| DOU com centenas de matérias por dia | Fila de classificação da 002 estoura em CPU | Pré-filtro por termos configurável (D001-15) |
| Fluxo do INLABS não documentado formalmente | Login e ZIP quebram | Verificação explícita e falha alta; validar com o repositório oficial Imprensa-Nacional/inlabs; nunca repetir login recusado (evita bloqueio da conta) |
| Falso alarme diário da regra das 24 h em fontes diárias | Alertas perdem credibilidade | Limite por fonte (D001-16) |
| VM ou banco fora do ar | Vigia não alerta | Healthcheck + restart; monitoramento externo da VM (Dynatrace ou outro, em aberto) |
| Coleta em produção antes da 009 | Falhas só aparecem em log e CLI | Não declarar coleta "operacional para o fiscal" antes da 009; eventos não se perdem |
| Disco de originais cresce em 5 anos | Falta espaço | Deduplicação por conteúdo; medir na 1ª semana e dimensionar o volume; backup do volume (RNF16) |
| Semana de 28/10 a 06/11 com 001, 002 e 003 em paralelo | Atraso | Ordem da §11; T13 a T18 podem escorregar sem bloquear 002 e 003 |
| robots.txt de `gov.br` ou APIs bloqueia o user-agent | Fonte inviável | Falha alta + evento; decidir caso a caso com o fiscal (sem contornar o robots) |

## 13. Suposições e dúvidas que afetam o plano

| ID | Situação | Suposição do plano | Se a resposta for outra |
| --- | --- | --- | --- |
| D001-02 | aberta | Todas as fontes entram `ativa: false`; fixtures sintéticas; a validação (URL, seletor, `validada_em`) é tarefa da equipe técnica | Se for permitido acessar os portais pela VM, T22 captura fixtures reais já na semana; nada muda na arquitetura |
| D001-03 | aberta | Suframa e Sefaz-AM ficam fora do YAML até haver URL; o tipo `html` já atende | Só configuração |
| D001-04 | aberta | `calculadora_versao` com `extrator` genérico; **T18 bloqueada** | Se a versão só existir na instalação local, o coletor lê o endpoint local; o contrato não muda |
| D001-05 | aberta | Equipe ClearAI por YAML versionado + auditoria (§7.2) | Interface pela 008/010 com o mesmo serviço e `origem='interface'`; nenhuma migração nova |
| D001-07 | aberta | `secoes: [DO1]` | DO2/DO3 por configuração; DO3 aumenta muito o volume e reforça a D001-15 |
| D001-08 | resolvida | "Documentos fiscais", "Piloto da CBS" e "Entenda a Reforma" incluídos na spec §6.1 como `oficial` ("Entenda" é referência do cronograma, mas é conteúdo da Receita; a constituição só tem `oficial` e `complementar`) | — |
| D001-09 | aberta | Sem expurgo no MVP; dimensionamento para ≥ 5 anos (RNF14) | Prazo menor ou maior só muda o procedimento de manutenção (ADR-07) |
| D001-10 | aberta | `PAINEL_CONTATO_UA` obrigatório; sem ele o processo não sobe; **T23 bloqueada** para produção | Só configuração |
| D001-11 | aberta | Saída direta ou proxy por `HTTPS_PROXY`; CA corporativa por `SSL_CERT_FILE` | Proxy com autenticação → credencial como segredo; implantação bloqueada até definir |
| D001-12 | aberta | Download, hash e versão funcionam com qualquer formato; validação de colunas **bloqueada** | XLSX → openpyxl; CSV → stdlib; PDF → depende da extração da 002 e o diff estruturado fica em risco |
| D001-13 | aberta | Andamentos relevantes = sugestão da §6.11, em `parametros.andamentos_relevantes` | Só configuração; `regra_versao` registra qual lista valia |
| D001-14 | **nova** (registrada na spec) | A 1ª captura bem-sucedida de cada fonte marca os itens como `linha_de_base` (registrados e consumidos pela 002, sem alerta imediato na 009) | Se o fiscal quiser alerta do histórico, basta a 009 ignorar a marca |
| D001-15 | **nova** (registrada na spec) | INLABS: só viram item as matérias que casam com `termos` (lista editável, padrão: termos do §6.11 + "cClassTrib", "Comitê Gestor") | Se "toda matéria é candidata", remove-se o filtro; a carga da 002 cresce muito |
| D001-16 | **nova** (registrada na spec) | Limite da vigilância por fonte = max(24 h, frequência) + 1 h de tolerância. Sem isso, as fontes diárias geram alarme falso todo dia e a mensal ("Entenda") fica sempre em alarme | Se valer 24 h literal: fontes diárias passam a rodar a cada 12 h (cabe no ADR-03) e a mensal fica fora da regra |
| D001-17 | **nova** (registrada na spec) | "Bloqueios" da §6.9 = robots.txt que proíbe ou é inacessível, e HTTP 401, 403 ou 429 → `seguranca.acesso_bloqueado` | Ajuste no mapa de `tipo_falha` → evento |
| — | resolvida (29/10/2026) | Spec §6.2 alinhada ao RNF02: 1 tentativa + 3 novas (`tentativas_max = 4`) | — |
| — | resolvida (29/10/2026) | CA001-17 corrigido na spec: `sem_mudanca`, que conta como coleta bem-sucedida | — |
| — | suposição | Docker/Compose disponível na VM Nutanix | Unidades systemd com a mesma CLI; muda só a T23 |
| — | em aberto | Ferramenta de observabilidade (Dynatrace, RNF17, ou outra) e monitoramento externo da VM | Adaptador exportador lendo `coleta.metrica_coletor` + coleta dos logs em stdout; nenhuma mudança no núcleo |
| — | dependência externa | D009-07 (destinos da equipe ClearAI) e D009-01/04 (canais) | Não afetam a 001: os eventos já estão prontos para a 009 |

## 14. Notas de implementação (25/11/2026)

Ajustes feitos durante a implementação de T00 a T22. Nenhum muda o comportamento descrito na spec 001.

| # | Onde | Ajuste | Motivo |
| --- | --- | --- | --- |
| N1 | Ambiente de dev/teste | Grupo de dependências `pg-local` (`pgserver`: PostgreSQL 16 + pgvector embarcado) e `scripts/pg-local.sh`. `compose.teste.yaml` continua valendo onde houver Docker | A VM de desenvolvimento não tem Docker nem sudo. Não entra na imagem de produção |
| N2 | `0002_coleta.sql` | FKs para `coleta.captura` são `DEFERRABLE INITIALLY DEFERRED` e a conferência de papel de item e ocorrência virou *constraint trigger* adiado | A captura é imutável e nasce no fim da transação, já com `resultado` e `itens_novos`; itens e ocorrências são gravados antes |
| N3 | `0002_coleta.sql` | Nova tabela imutável `coleta.referencia_proposicao` (item, chave da norma gerada) | O item é imutável; a sanção chega depois da criação da proposição e precisa ficar registrada para o vínculo `sancao` |
| N4 | `0002_coleta.sql` | Nova tabela mutável `coleta.documento_verificacao` (ETag, Last-Modified, última verificação) | Estado operacional da revalidação de anexos (ADR-08); não é registro normativo |
| N5 | `0002_coleta.sql` | `coleta.saude_em(instante)` e `coleta.metricas_em(instante)`; as visões `fonte_saude` e `metrica_coletor` chamam as funções com `now()` | O `vigia` e os testes usam o relógio injetável |
| N6 | `captura.tipo_falha` | Valores fechados: `rede`, `timeout`, `http`, `acesso_negado` (401/403/429), `robots`, `robots_indisponivel`, `seletor_ausente`, `conteudo_curto`, `feed_vazio`, `credencial_ausente`, `credencial_recusada`, `zip_ausente`, `zip_invalido`, `formato_invalido`, `tamanho_excedido`, `erro_interno` | Mapa para `seguranca.*` da D001-17 fica explícito |
| N7 | Catálogo, DOU | `dou-inlabs` roda **de hora em hora**; o coletor lembra as edições já processadas e, depois de baixar a do dia, as demais execuções são `sem_mudanca` sem nenhuma requisição | Com "diária após 6h", uma edição publicada depois das 6h só seria lida no dia seguinte |
| N8 | `planalto_capitulos` | Capítulo identificado pelo caminho `LIVRO > TÍTULO > CAPÍTULO`; texto tachado (revogado) é ignorado; a 1ª versão é só linha de base | A numeração dos capítulos recomeça em cada título da LC 214 |
| N9 | `html` | Revalidação de anexos limitada a `max_revalidacoes` (padrão 20) por execução, dos mais antigos para os mais novos | Com centenas de anexos e 2 s por requisição, revalidar tudo a cada 6 h não cabe |
| N10 | CLI | `painel saude batimento coletor|vigia` | Healthcheck do Compose |
| N11 | `api_legislativo` | Câmara pela API v2; Senado por `materia/pesquisa/lista.json` e `materia/movimentacoes/{codigo}.json`. Fixtures sintéticas | Formatos a confirmar com as APIs reais na validação (D001-02) |

Riscos novos: feriado nacional em dia útil gera `zip_ausente` depois das 10:00 (alarme falso no DOU,
uma vez por feriado); `pgserver` é só ferramenta de desenvolvimento.

## 15. Ajustes pelas respostas de 25/11/2026 (dúvidas D001 respondidas em `/srv/projeto`)

| Dúvida | Resposta (resumo) | Decisão de implementação | Tarefa |
| --- | --- | --- | --- |
| D001-02 | Acesso aos portais autorizado | Validar cada URL do catálogo com o próprio coletor (robots, UA, ritmo) e registrar: abre / lista itens datados / exige JS / bloqueada | T32 |
| D001-03 | URLs da Suframa e da Sefaz-AM | Entram no catálogo (trilha `zona_franca`). Resoluções do CAS carregam por JavaScript: entram **inativas**, sem navegador headless (P8); pendência registrada. SILT só ativa depois de ler o robots.txt | T31 |
| D001-04 | Releases do GitHub (`releases.atom`) | `calculadora_versao` com extrator `atom_releases`: a tag mais recente é a versão; nova tag = novo item `versao_calculadora`; 1ª coleta = linha de base. Desbloqueia a T18 | T18 |
| D001-05 | Ambos (admins e devs) | A sincronização do YAML **não sobrescreve** frequência e ativação de fonte cuja versão vigente veio da interface (`origem = interface`); campos técnicos continuam no YAML. A tela fica com a 008/010 | T30 |
| D001-07 | Todas as seções do DOU | `secoes` padrão: DO1, DO2, DO3 e extras (DO1E, DO2E, DO3E) | T27 |
| D001-09 | Guardar 5 anos | Sem expurgo no MVP (já era a suposição) | — |
| D001-10 | Contato provisório definido na própria D001-10 | Valor de `PAINEL_CONTATO_UA` (variável de ambiente, fora do repositório) | T31 |
| D001-12 | Respondida, mas o texto não está no arquivo | **Continua em aberto** na prática: coletor `tabela` segue com o formato suposto | — |
| D001-13 | Proposta em níveis, aguarda validação do tributário | Mantém o §6.11 até a validação (como a própria resposta pede) | — |
| D001-14 | Confirma + resumo único + robustez | (a) linha de base só nasce de captura completa e sem erro (já atendido pela transação única); (b) evento `coleta.linha_de_base_concluida` ao fim da 1ª coleta, para a 004/009 montarem o **resumo único** (relevância alta e publicação nos últimos 30 dias: depende da 004); (c) reaparecimento não alerta (deduplicação por ocorrência, já atendido); (d) alteração de item da linha de base é evento normal: payload de `documento_nova_versao`/`tabela_nova_versao` ganha `linha_de_base` da **captura**, não do item; (e) comando `painel fontes refazer-linha-de-base` | T28 |
| D001-15 | Pré-filtro em duas etapas, guardar tudo | Etapa 1 por metadados (`pubName`, `artCategory`): Seção 1 passa; Seções 2 e 3 só com **termo forte**; Etapa 2 por termos (lista ampliada com as sugestões da resposta e variações "LC/LCP 214", "Lei Complementar nº 214"). **Todo ZIP é arquivado** (hash) e registrado em `coleta.inlabs_edicao` com as contagens por etapa. `painel inlabs refiltrar --desde --ate` reaplica o filtro sobre os ZIPs guardados; o que passar a casar entra como linha de base. Pontuação simples (órgão + nº de termos) vai nos metadados da ocorrência. Suposição: termos fortes = citações das LCs 214/227, "cClassTrib" e "Comitê Gestor do IBS" | T27 |
| D001-16 | Dois indicadores | **Saúde do coletor:** limite fixo de 24 h desde a última tentativa bem-sucedida (RNF02 ao pé da letra); toda fonte é tentada **pelo menos a cada 6 h**, qualquer que seja a frequência configurada; falha isolada é registrada (evento `coleta.falha`) e o alerta de TI é o `coleta.sem_sucesso_24h`. **Silêncio da fonte:** novo parâmetro `publicacao_esperada` por fonte; limite = esperada × 1,25 (mínimo 1 h), contando só dias úteis quando `dias_uteis: true` (fins de semana e feriados nacionais fixos); suspensão manual por `silencio_suspenso_ate`; evento `coleta.fonte_em_silencio` (aviso ao responsável, não alarme de TI). **Quebra silenciosa:** lista vazia quando as 3 últimas capturas tinham itens, ou queda abaixo de 50% do menor dos 3 últimos, é falha `lista_reduzida` | T25, T26 |
| D001-17 | Bloqueio x falha, suspensão | **Bloqueio** (evento de segurança imediato + **suspensão automática** da fonte, retomada manual com justificativa): robots que proíbe; 401; redirecionamento para login; 403; 451; página de desafio/captcha/"acesso negado" com HTTP 200. robots.txt com 5xx/tempo esgotado: usa a última cópia válida guardada no banco; sem cópia, falha `robots_indisponivel`; vira bloqueio só após 24 h seguidas. **429:** respeita `Retry-After`, é falha `limite_taxa`; vira bloqueio na 3ª execução seguida. **5xx, timeout, DNS, TLS:** falha sem evento de segurança. Evento de bloqueio com fonte, URL, status e trecho curto da resposta, um por episódio. Nunca contornar | T24 |

Migração nova: `0004_coleta_ajustes.sql` (tipos de falha `limite_taxa`, `lista_reduzida`, `bloqueio_desafio`, `login_exigido`; tabelas `coleta.robots_copia` (mutável), `coleta.suspensao` e `coleta.retomada`, `coleta.refazer_linha_de_base`, `coleta.inlabs_edicao` (imutáveis); `saude_em` com o limite fixo de 24 h e estado `suspensa`; função de silêncio). A migração de classificação da 002 passa a ser a `0005`.

### 15.1 Correções pelas revisões de 25/11/2026 (código e segurança)

| Origem | Correção |
| --- | --- |
| Segurança | Cliente HTTP recusa destino em rede interna (SSRF) e domínio proibido a cada salto; POST (login do INLABS) não segue 307/308 para outra origem; login recusado suspende a fonte; ZIP com limite próprio de download (`max_zip_mb`); senha do banco mascarada também isolada; retomada só pela função `coleta.retomar_fonte` (retomada + auditoria juntas, migração 0005); Compose com arquivo de ambiente por serviço; PostgreSQL local só por socket Unix |
| Código | robots.txt fora do ar sem cópia válida nunca libera a coleta (`copia_valida`, 0006); a cópia de reserva fica 1 h no cache; 429 conta do zero após a retomada e reduz a frequência (espera o maior entre o intervalo normal e o `Retry-After`); só a DO1 ausente é `zip_ausente`, as outras seções são tentadas de novo sem descartar o que já veio; extras do dia anterior conferidas até 12:00, comparando o hash do ZIP; silêncio do DOU medido pelas edições, e a contagem recomeça no fim de `silencio_suspenso_ate` e na retomada; refiltragem com `disparo = 'refiltragem'`, fora da saúde, do agendador, da normalização e da contagem de 429, um ZIP por vez; refazer a linha de base no Planalto não gera alteração de capítulo e reinicia a quebra silenciosa; "nº", "n°", "nº.", "no" e "número" antes do número casam igual nos termos; login só por segmento exato de caminho; desafio só por marcadores fortes e página curta; Calculadora na ordem do feed, com cada tag nova apontando a anterior; YAML volta a valer quando a equipe muda frequência/ativação no YAML depois da edição pela tela |
| Pendente | 429 ou bloqueio num host compartilhado (`www.gov.br`) não reduz o ritmo das outras fontes do mesmo host; cada fonte é tratada separadamente |

### 15.2 Suposições confirmadas pelo usuário (26/11/2026)

- **Termo forte do DOU (D001-15):** citações da LC 214/2025 e da LC 227/2026 (com as variações "LC", "LCP",
  "Lei Complementar nº"), "cClassTrib" e "Comitê Gestor do IBS".
- **Frequência esperada de publicação (D001-16):** DOU diária (dias úteis), Entenda a Reforma 30 dias, Suframa
  notícias 3 dias. As demais fontes ficam sem aviso de silêncio até alguém definir o valor no catálogo.
