# Plano 002 — Normalização, classificação e diff

Status: **em implementação (25/11/2026)** · Spec: 002 (CHECKPOINT 1) · Constituição: v1.2 · Base: plano 001 · Data: 29/10/2026

> Além da feature 002, este plano fixa três peças compartilhadas, que as features 004, 005 e 007 reutilizam: a **fila de trabalho assíncrono** (`nucleo.trabalho`), o **adaptador de LLM** (`painel.nucleo.ia`) e o **registro de prompts, schemas e chamadas de IA**. Para mudar essas peças, o plano da feature tem de justificar a mudança, como já acontece com a base do plano 001.

## 1. Resumo

- Um processo novo, **`trabalhador`**, usa a mesma imagem e a mesma CLI do 001. Ele consome os eventos `coleta.*` pelo `nucleo.evento_consumo` e os converte em trabalhos numa **fila no PostgreSQL** (`SELECT … FOR UPDATE SKIP LOCKED`). São duas filas:
  - `geral`: extração, regras e diffs determinísticos;
  - `ia`: chamadas ao LLM, **uma por vez** em todo o sistema.
  Cada trabalho tem timeout, novas tentativas com espera crescente e, se falhar de vez, deixa o item num estado pendente e publica um evento de falha.
- Um serviço novo no Compose, **`llm`**, roda o servidor do **llama.cpp** em CPU com um modelo GGUF de cerca de 8B parâmetros em Q4_K_M. O arquivo é fixado por SHA-256 e não é baixado em tempo de execução. A **saída estruturada** é imposta por gramática gerada do JSON Schema e depois validada por pydantic e por validadores de domínio. Nenhuma saída é "consertada".
- **A regra vem antes do LLM.** Tipo, número e versão de NT, proposição, tabela, tributos e temas por palavra-chave e datas por padrão são resolvidos por código. O LLM faz **uma chamada por item**, só para o que faltar, com a janela de texto limitada. Itens complementares não vão ao LLM (suposição D002-13).
- O **diff de NT é determinístico** (tabelas de leiaute e de regras extraídas do PDF, datas por padrão, diff textual por página). O LLM só entra como fallback opcional sobre trechos alterados. O **diff de tabela SVRS** é 100% código.
- Toda classificação é **imutável e versionada**: uma correção humana cria a versão N+1. Cada versão registra a origem por campo, o trecho, as versões de regras, prompt, schema, modelo e Perfil Fiscal, e o adaptador usado.
- Itens de **linha de base** são extraídos e classificados por regra na hora. O LLM para eles roda com a menor prioridade. Os eventos levam a marca `linha_de_base`, e a 009 não alerta.

## 2. Contexto técnico

**O que reusa da base (plano 001), sem mudança**

| Item | Uso na 002 |
| --- | --- |
| Python 3.12, `uv`, imagem única, Docker Compose | Mesmo artefato; o `trabalhador` é mais um serviço da mesma imagem |
| PostgreSQL 16, psycopg 3, SQL explícito, migrações numeradas | `0003_nucleo_trabalho_ia.sql` e `0004_classificacao.sql` |
| `nucleo.tornar_imutavel()` + papéis | Todas as tabelas da 002 marcadas "I" |
| `nucleo.evento` (outbox) + `nucleo.evento_consumo` | Consumo de `coleta.*` com o consumidor `classificacao`; publicação de `classificacao.*` |
| `nucleo.arquivo` + `painel.nucleo.arquivos` | Leitura dos originais por SHA-256; o texto extraído, a estrutura da NT, os diffs textuais e as entradas e saídas do LLM também são gravados como arquivos endereçados por conteúdo |
| `nucleo.auditoria` | Correção humana (CA002-08) |
| `nucleo.tempo`, `nucleo.logs`, `nucleo.config` | Relógio injetável, logs JSON com filtro de segredos, pydantic-settings |
| `nucleo.batimento` + processo `vigia` | O vigia passa a conferir o batimento do `trabalhador` e o atraso da fila |
| BeautifulSoup + lxml | Extração de HTML e de XML INLABS (sem resolver entidades nem acessar a rede) |
| `fonte_versao.parametros.seletor_conteudo` | A extração de HTML usa o mesmo seletor da coleta |
| Padrão de testes | Banco clonado de template, fixtures sintéticas, nenhum acesso a portal real |

**O que acrescenta**

| Item | Escolha |
| --- | --- |
| Fila | `nucleo.trabalho` (estado mutável, exceção explícita, como `batimento`) + `nucleo.trabalho_tentativa` (imutável) |
| Processo | `trabalhador` com três laços em threads: consumidor de eventos, fila `geral` e fila `ia` |
| IA | `painel.nucleo.ia`: interface `AdaptadorLLM`, adaptadores `local`, `externo` (desligado) e `fixo`; `ServicoIA` (montagem do prompt, privacidade, validação, registro) |
| Runtime de LLM | Servidor do llama.cpp (`llama-server`) em container próprio, API compatível com OpenAI, `response_format` com `json_schema` |
| Modelo | GGUF de cerca de 8B instruct, Q4_K_M, licença Apache 2.0 (família Qwen3 ou sucessora equivalente), escolha final por benchmark (T18) |
| PDF | pdfplumber (sobre pdfminer.six): texto por página e tabelas |
| Diff textual | `difflib` (stdlib) |
| Utilitários de texto | `painel.nucleo.texto`: normalização para comparação, `contem_trecho`, parser de datas em pt-BR (reusado por 004, 005 e 007) |
| Pacote da feature | `painel/classificacao/{consumidor,extracao/{html,xml_inlabs,pdf,tabela},regras,ia,nt/{parser,diff},tabela_diff,correcao,persistencia}` |
| Configuração | `config/ia.yaml` (tarefas, limites, prioridades) e `config/classificacao.yaml` (regras versionadas) |

**Mudanças na base (justificadas)**

| Mudança | Por quê |
| --- | --- |
| O vigia confere também o batimento do `trabalhador` e a idade do trabalho pendente mais antigo | P5: o trabalhador parado não pode ficar em silêncio; precisa de verificação independente (mesma lógica do ADR-04) |
| O payload de `coleta.processo_parado.processo` passa a aceitar `trabalhador` | Extensão compatível do enum (sem `versao_esquema` nova) |
| Compose ganha os serviços `trabalhador` e `llm` | Necessário para a P6; mesma imagem para o `trabalhador` |
| Consumidor genérico `nucleo.eventos.consumir(consumidor, tipos, tratar)` | O plano 001 só publica. O consumo transacional (enfileirar + `evento_consumo` na mesma transação) vira peça do núcleo, reusada por 004, 005 e 009 |

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | O `papel` vem de `coleta.item` e nunca é inferido. Itens complementares são classificados só por regra, com tipo `noticia` ou `proposicao` (suposição D002-13). Um diff só compara versões de documentos oficiais. |
| P2 A IA interpreta, não calcula | O LLM nunca calcula. Datas relativas ("90 dias após a publicação") são calculadas **por código**, a partir de padrões fechados, com o trecho literal (suposição D002-07). A saída é JSON restrito por gramática e validado pelo schema versionado (pydantic). Saída inválida é rejeitada e vai para nova tentativa, sem conserto. Os validadores de domínio descartam tema fora do perfil, trecho não literal e data ausente do trecho, e registram o descarte. Quando regra e LLM divergem, vale a regra e a divergência é registrada. Os prompts e schemas ficam no repositório, com hash registrado em `nucleo.ia_artefato`. Toda classificação grava as versões de prompt, schema, modelo, regras e Perfil Fiscal. |
| P3 Humano no circuito | A correção humana exige justificativa, cria versão nova e vai para a auditoria. A 002 não cria ação nem alerta de conteúdo direto: publica eventos. |
| P4 Privacidade | O prompt da 002 só recebe o texto da norma e os **códigos e palavras-chave de temas** do Perfil Fiscal. Nenhuma tabela de referência entra. Uma `GuardaPrivacidade` no `ServicoIA` recusa prompt com padrão de CNPJ ou CPF, vale para todos os adaptadores e é reusada por 004 e 005 (CA004-11, CA005-11). O adaptador `externo` fica desligado por padrão e o processo não sobe se ele estiver ativo sem `PAINEL_LLM_EXTERNO_RETENCAO_ZERO=true` e sem a chave no cofre ou no ambiente. |
| P5 Falhar alto | `texto_nao_extraivel`, PDF protegido ou corrompido, saída inválida persistente, LLM indisponível e fila atrasada viram eventos e logs ERROR. Não existe `except: pass`: exceção inesperada vira `erro_interno` na tentativa. O vigia, que é independente, detecta o `trabalhador` parado. |
| P6 CPU primeiro | Fila `ia` com um trabalho por vez (lock consultivo por fila + um único slot no `llama-server`), timeout por tarefa, novas tentativas com espera crescente. Modelo quantizado em CPU. A regra vem antes do LLM, para reduzir a carga. GPU não é premissa: trocar de runtime é só configuração do serviço `llm`. |
| P7 Rastreabilidade | Extração, classificação, datas, descartes do LLM, diffs e chamadas de IA ficam em tabelas imutáveis. Cada registro aponta para `documento_versao` (hash, captura) e para o arquivo de texto. A correção humana tem `anterior_id` e entra na auditoria. |
| P8 Simplicidade | A fila fica no mesmo PostgreSQL, sem Redis nem Celery. O `trabalhador` é outro processo da mesma imagem. A única peça nova de infraestrutura é o `llm`, indispensável para a IA local. Cada dependência está justificada na §9. Fases futuras não ficam bloqueadas: validação de XML e cadastro manual de norma usam a mesma extração e classificação. |
| P9 pt-BR | Prompts, mensagens, tipos de falha, eventos e CLI em pt-BR. Datas em UTC no banco, `date` para as datas normativas e `dd/mm/aaaa` na exibição. |
| P10 Cada informação a quem age | Falhas de conteúdo (`classificacao.extracao_falhou`, `classificacao.pendente`) são da categoria `conteudo` e vão só ao fiscal (CA009-11). Falhas de infraestrutura (`ia.indisponivel`, `fila.atrasada`, `processo_parado`) são da categoria `operacional`, com payload fechado e sem texto de norma, para a equipe ClearAI (e o fiscal, a critério da 009). |

## 4. Arquitetura

```mermaid
flowchart LR
  subgraph VM["VM on-prem (Nutanix) - Docker Compose"]
    COL["processo coletor (001)"]
    VIG["processo vigia (001 + batimento do trabalhador + fila atrasada)"]
    subgraph TRB["processo trabalhador (novo)"]
      CONS["Consumidor de eventos (consumidor = classificacao)"]
      FG["Laço fila geral: extração, regras, parser e diff de NT, diff de tabela"]
      FIA["Laço fila ia: 1 por vez, timeout, novas tentativas"]
      SIA["ServicoIA: prompt versionado, guarda de privacidade, validação, registro"]
      FIA --> SIA
    end
    LLM["serviço llm: llama-server CPU, GGUF fixado por SHA-256, 1 slot de fila"]
    DB[("PostgreSQL 16: nucleo, coleta, classificacao")]
    ARQ[["Arquivos imutáveis: originais, textos, estruturas, diffs"]]
    COL -- "coleta.* (outbox)" --> DB
    CONS -- "lê eventos, enfileira trabalhos" --> DB
    FG <--> DB
    FG --> ARQ
    FIA <--> DB
    SIA -- "HTTP json_schema" --> LLM
    VIG --> DB
  end
  SIA -. "adaptador externo, desligado por padrão" .-> EXT["Provedor externo (retenção zero)"]
  DB -- "classificacao.concluida, diff_*" --> F004["004 Filtro"]
  DB -- "datas producao, diff NT" --> F005["005 Diagnóstico"]
  DB -- "classificacao.texto_extraido" --> F007["007 Chatbot"]
  DB -- "visões: fila de revisão, datas, diffs" --> F008["008 Dashboard"]
  DB -- "eventos de falha" --> F009["009 Alertas"]
```

**Fluxo por evento**

| Evento consumido | Trabalhos enfileirados (fila) |
| --- | --- |
| `coleta.documento_nova_versao` | `extrair` (geral) → `classificar_regras` (geral) → `classificar_llm` (ia), só se faltar algo → se `nota_tecnica`: `diff_nt` (geral) |
| `coleta.item_criado` com natureza sem documento (`manchete`, `proposicao`, `versao_calculadora`) | `classificar_regras` (geral), sobre título, ementa e metadados |
| `coleta.item_criado` com documento | Ignorado: o `documento_nova_versao` da mesma transação dispara o fluxo |
| `coleta.capitulo_alterado` | `extrair` (texto do capítulo já arquivado) → `classificar_regras` → `classificar_llm` |
| `coleta.tabela_nova_versao` | `classificar_regras` (tipo `tabela`, [CBS, IBS], `cclasstrib`) + `diff_tabela` (geral), se houver versão anterior |
| `coleta.ocorrencia_adicionada`, `coleta.tramitacao`, `coleta.vinculo_criado` | Não consumidos pela 002 (não há conteúdo novo para classificar) |

A encadeação é explícita: cada trabalho, ao concluir, enfileira o próximo **na mesma transação** em que grava o resultado. A chave de idempotência evita duplicação.

## 5. Modelo de dados

Todo `*_em` é `timestamptz` UTC. As datas normativas são `date`. "I" = imutável (`nucleo.tornar_imutavel`).

### 5.1 Schema `nucleo` (acréscimos; migração `0003_nucleo_trabalho_ia.sql`)

| Tabela | I | Conteúdo / chaves |
| --- | --- | --- |
| `trabalho` | **não** (exceção explícita, estado de fila) | `id` bigserial, `fila` (`ia`/`geral`), `tipo` (ex.: `classificacao.classificar_llm`), `chave` UNIQUE (idempotência, ex.: `classificar_llm:<item>:<doc_versao>`), `payload` jsonb (só ids), `prioridade` smallint (menor primeiro), `estado` (`pendente`/`em_execucao`/`concluido`/`falhou`), `tentativas`, `max_tentativas`, `timeout_s`, `disponivel_em`, `arrendado_ate`, `evento_origem_id`, `criado_em`, `atualizado_em`, `linha_de_base` bool |
| `trabalho_tentativa` | sim | `id`, `trabalho_id`, `numero`, `iniciada_em`, `terminada_em`, `resultado` (`sucesso`/`timeout`/`saida_invalida`/`indisponivel`/`erro_interno`/`falha_definitiva`), `detalhe` (pt-BR, higienizado), `duracao_ms`, `ia_chamada_id` NULL, `host` |
| `ia_artefato` | sim | `id`, `tipo` (`prompt`/`schema`), `nome`, `versao`, `sha256`, `conteudo` text, `registrado_em`. UNIQUE (`tipo`, `nome`, `versao`). Na subida, o processo registra os artefatos do repositório e **recusa** a mesma versão com hash diferente (como `nucleo.migracao`). |
| `ia_chamada` | sim | `id`, `tarefa`, `adaptador` (`local`/`externo`/`fixo`), `modelo`, `modelo_sha256`, `prompt_id`, `schema_id`, `schema_especializado_sha256`, `entrada_sha256` (prompt renderizado em `nucleo.arquivo`), `saida_sha256` (saída bruta), `tokens_entrada`, `tokens_saida`, `duracao_ms`, `resultado` (`valida`/`invalida`/`timeout`/`indisponivel`/`erro`), `parametros` jsonb (temperatura, seed, max_tokens), `criado_em`. Base do custo de IA (RNF17, RNF21) para 004, 005 e 007. |

Tomada de trabalho (um por laço, com arrendamento):

```sql
UPDATE nucleo.trabalho t
   SET estado = 'em_execucao', tentativas = t.tentativas + 1,
       arrendado_ate = clock_timestamp() + make_interval(secs => t.timeout_s + 60),
       atualizado_em = clock_timestamp()
 WHERE t.id = (SELECT id FROM nucleo.trabalho
                WHERE fila = %(fila)s AND estado = 'pendente' AND disponivel_em <= clock_timestamp()
                ORDER BY prioridade, disponivel_em, id
                FOR UPDATE SKIP LOCKED LIMIT 1)
RETURNING t.*;
CREATE INDEX trabalho_pendente ON nucleo.trabalho (fila, prioridade, disponivel_em, id) WHERE estado = 'pendente';
```

Um trabalho `em_execucao` com `arrendado_ate` vencido (processo morto) volta a `pendente` e a tentativa conta. A gravação do resultado, a marcação de `concluido`, o próximo trabalho e os eventos ficam numa única transação. A chamada ao LLM fica **fora** da transação.

Visão `nucleo.metrica_trabalho`: por fila e tipo, em janelas de 24 h e 7 dias. Traz pendentes, idade do mais antigo (sem linha de base), duração p50/p95, falhas por resultado, tokens e tempo de IA.

### 5.2 Schema `classificacao` (migração `0004_classificacao.sql`)

| Tabela | I | Conteúdo / chaves |
| --- | --- | --- |
| `extracao` | sim | `id`, `item_id`, `documento_versao_id` NULL, `capitulo_versao_id` NULL, `origem_texto` (`documento`/`capitulo`/`metadados_item`), `metodo` (`html`/`xml_inlabs`/`pdf_texto`/`texto`/`tabela_csv`/`tabela_xlsx`/`tabela_pdf`), `extrator_versao`, `resultado` (`sucesso`/`falha`), `tipo_falha` (`texto_nao_extraivel`/`pdf_protegido`/`arquivo_corrompido`/`formato_nao_suportado`/`texto_curto`/`limite_excedido`/`erro_interno`; CHECK: preenchido se e só se falha), `detalhe`, `texto_sha256` (JSON `{paginas:[{n, texto}]}` em `nucleo.arquivo`), `estrutura_sha256` NULL (NT: campos, regras e datas extraídos; tabela: linhas normalizadas), `paginas`, `caracteres`, `criado_em`. UNIQUE (`documento_versao_id`, `extrator_versao`) |
| `classificacao` | sim | `id` uuid, `item_id`, `numero` (UNIQUE com o item), `anterior_id` NULL, `extracao_id` NULL, `tipo` (CHECK na lista da §5.2 da spec + `outro`, suposição D002-01), `tipo_detalhe` NULL (ex.: `portaria`, `instrucao_normativa`, `versao_calculadora`), `tributos` text[] (CHECK ⊆ {CBS, IBS, IS, transicao}), `temas` text[], `vigencia_estado` (`identificada`/`nao_identificada`/`nao_aplicavel`), `nt_numero` NULL, `nt_versao` NULL, `origem` (`automatica`/`humano`), `regras_versao`, `perfil_versao`, `prompt_versao` NULL, `schema_versao` NULL, `modelo` NULL, `adaptador` NULL, `ia_chamada_id` NULL, `linha_de_base`, `ator`, `justificativa` (CHECK: obrigatória quando `origem='humano'`), `criado_em` |
| `atributo` | sim | `classificacao_id`, `campo` (`tipo`/`tributo`/`tema`), `valor`, `origem` (`regra`/`llm`/`humano`), `regra` NULL (nome da regra), `trecho` NULL, `pagina` NULL. CHECK: `origem='llm'` exige `trecho`; `origem='regra'` exige `regra` |
| `data` | sim | `classificacao_id`, `tipo_data` (`vigencia`/`homologacao`/`producao`/`prazo`), `data` date, `trecho` (obrigatório, exceto `humano`), `pagina` NULL, `expressao_relativa` NULL, `origem` (`regra`/`llm`/`humano`), `regra` NULL, `observacao` NULL |
| `divergencia` | sim | `classificacao_id`, `campo`, `valor_regra`, `valor_llm`, `trecho_llm`. Regra e LLM discordaram e valeu a regra (P2) |
| `descarte_ia` | sim | `ia_chamada_id`, `item_id`, `campo`, `valor`, `motivo` (`tema_inexistente`/`trecho_nao_encontrado`/`data_nao_literal`/`campo_resolvido_por_regra`), `criado_em` (CA002-03, CA002-07) |
| `diff_nt` | sim | `id`, `item_id` (versão nova), `item_anterior_id`, `extracao_anterior_id`, `extracao_nova_id`, `nt_numero`, `versao_anterior`, `versao_nova`, `diff_versao` (algoritmo), `qtd_campos`, `qtd_regras`, `qtd_datas`, `sem_alteracao_estrutural` bool, `estrutura_parcial` bool (tabela não reconhecida em alguma página), `diff_textual_sha256`, `linha_de_base`, `criado_em` |
| `diff_nt_entrada` | sim | `diff_id`, `secao` (`campo`/`regra`/`data`), `operacao` (`incluido`/`removido`/`alterado`), `chave` (ID do campo, código da regra ou tipo de data), `atributo` NULL (ex.: `tamanho`), `valor_anterior`, `valor_novo`, `pagina_anterior`, `pagina_nova`, `trecho_anterior`, `trecho_novo`, `origem` (`regra`/`llm`) |
| `diff_tabela` | sim | `id`, `item_id`, `documento_versao_anterior_id`, `documento_versao_nova_id`, `qtd_incluidos`, `qtd_removidos`, `qtd_alterados`, `diff_versao`, `criado_em` |
| `diff_tabela_entrada` | sim | `diff_id`, `codigo`, `operacao`, `coluna` NULL, `valor_anterior`, `valor_novo` |

**Visões (contrato de leitura para 004, 005, 007 e 008)**

- `classificacao.vigente`: última classificação de cada item, com atributos e datas.
- `classificacao.item_situacao`: `item_id`, `situacao` derivada:
  - `aguardando`: há trabalho pendente;
  - `extracao_falhou`;
  - `classificacao_pendente`: trabalho de LLM `falhou` e nenhuma classificação válida;
  - `classificada`;
  - `vigencia_nao_identificada`.
  Mais `linha_de_base` e `ultima_falha`.
- `classificacao.fila_revisao`: itens `vigencia_nao_identificada` ou `classificacao_pendente` sem correção humana posterior, com `linha_de_base` para a 008 agrupar (CA002-06).
- `classificacao.datas_vigentes`: `item_id`, `tipo_data`, `data`, `trecho`, `pagina`, `origem`, `classificacao_id`. A 004 usa `producao` (D004-09) e a 005 usa `producao` (RN19).
- `classificacao.ultimo_diff_nt` e `classificacao.ultimo_diff_tabela` por item. A 004 lê `qtd_campos + qtd_regras > 0` ou `qtd_incluidos + qtd_removidos + qtd_alterados > 0` como `leiaute` (CA004-14).

## 6. Contratos com outras features

### 6.1 Eventos consumidos (consumidor `classificacao`)

Ver o fluxo na §4. O consumo é transacional: os trabalhos são enfileirados e o `evento_consumo` é registrado na mesma transação, com varredura a cada 30 s. A `linha_de_base` vem de `coleta.item.linha_de_base` (também para `documento_nova_versao`, que não a traz no payload).

### 6.2 Eventos publicados

Payloads em `painel/nucleo/eventos/esquemas.py`, `versao_esquema = 1`.

| Evento | Categoria | Payload | Consumidor |
| --- | --- | --- | --- |
| `classificacao.texto_extraido` | conteudo | `item_id`, `extracao_id`, `documento_versao_id`, `papel`, `paginas` | 007 (indexação incremental) |
| `classificacao.extracao_falhou` | conteudo | `item_id`, `documento_versao_id`, `tipo_falha`, `titulo`; `chave_agrupamento = extracao:<item>` | 009 (fiscal), 008 |
| `classificacao.concluida` | conteudo | `item_id`, `classificacao_id`, `numero`, `origem` (`automatica`/`humano`), `tipo`, `tributos`, `temas`, `vigencia_estado`, `datas` (tipo, data), `nt_numero`, `nt_versao`, `linha_de_base` | 004 (avaliar ou reavaliar), 008 |
| `classificacao.pendente` | conteudo | `item_id`, `motivo` (`saida_invalida`/`timeout`/`indisponivel`/`erro_interno`), `tentativas`, `titulo` | 009 (fiscal, falha de processamento), 008 |
| `classificacao.vigencia_nao_identificada` | conteudo | `item_id`, `classificacao_id`, `linha_de_base` | 008 (fila de revisão); 009 só no resumo diário (sem alerta imediato) |
| `classificacao.diff_nt_gerado` | conteudo | `item_id`, `item_anterior_id`, `diff_id`, `nt_numero`, `versao_anterior`, `versao_nova`, `qtd_campos`, `qtd_regras`, `qtd_datas`, `sem_alteracao_estrutural`, `producao_nova` NULL, `linha_de_base` | 004 (`leiaute`), 005 (briefing, RN19) |
| `classificacao.diff_tabela_gerado` | conteudo | `item_id`, `diff_id`, `qtd_incluidos`, `qtd_removidos`, `qtd_alterados` | 004, 008 |
| `ia.indisponivel` | operacional | `adaptador`, `url_servico` (sem segredo), `desde`, `tentativas`; uma vez por episódio | 009 (equipe ClearAI) |
| `ia.normalizada` | operacional | `adaptador`, `voltou_em`, `indisponivel_desde` | 009 |
| `fila.atrasada` | operacional | `fila`, `pendentes`, `idade_mais_antigo_min`, `limiar_min`; publicado pelo `vigia`, uma vez por episódio | 009 (equipe ClearAI e fiscal: afeta o SLA da 005) |

O primeiro evento `concluida` de um item que caiu na fila de revisão chega com `vigencia_estado = nao_identificada`. A correção humana publica outro `concluida` com `origem = humano`, e a 004 reavalia.

### 6.3 Interface da fila (para 004 e 005)

```python
def enfileirar(con, *, fila: Literal["ia", "geral"], tipo: str, chave: str, payload: dict,
               prioridade: int, linha_de_base: bool = False, disponivel_em: datetime | None = None
               ) -> int | None: ...            # None = já existia (idempotente pela chave)

@tarefa(tipo="relevancia.camada2", fila="ia")    # parâmetros vêm de config/ia.yaml
def executar(ctx: ContextoTrabalho, payload: dict) -> Resultado: ...
#   ctx: relogio, arquivos, ia (ServicoIA), con_factory, logger
#   levanta FalhaTemporaria(causa) -> nova tentativa com espera; FalhaDefinitiva(causa) -> falhou já
def ao_falhar(ctx: ContextoTrabalho, payload: dict, causa: str) -> None: ...  # publica o evento de domínio
```

Prioridades da fila `ia` (base; 004 e 005 só registram as suas):

| Prioridade | Tarefa |
| --- | --- |
| 10 | 005 diagnóstico de item `alta` |
| 20 | 005 diagnóstico de item `media` |
| 30 | 004 camada 2 |
| 40 | 002 `classificar_llm` |
| 45 | 002 fallback de LLM no diff de NT |
| 90 | Qualquer tarefa com `linha_de_base = true` |

A fila prioriza a etapa mais avançada para que cada item percorra a cadeia mais depressa (SLA de 1 h da 005).

Garantia de "um por vez":
- `pg_try_advisory_lock(hashtext('fila:ia'))` no laço `ia`. Uma segunda instância falha alto e encerra, como o agendador do 001.
- O `llama-server` sobe com `--parallel 1`.

Tempos e tentativas, por tarefa em `config/ia.yaml`:
- espera entre tentativas: 1 min, 5 min, 15 min;
- `max_tentativas` padrão 3;
- `indisponivel` (conexão recusada) não consome tentativa nos primeiros 30 min de episódio: o laço pausa e publica `ia.indisponivel`.

### 6.4 Interface do adaptador de LLM (para 004, 005 e 007)

```python
class AdaptadorLLM(Protocol):
    nome: ClassVar[str]                                   # "local" | "externo" | "fixo"
    def gerar_estruturado(self, p: PedidoEstruturado) -> RespostaBruta: ...
    def gerar_texto_stream(self, p: PedidoTexto) -> Iterator[str]: ...   # 007 (streaming)
    def saude(self) -> Saude: ...                         # ok | indisponivel(motivo)

@dataclass(frozen=True)
class PedidoEstruturado:
    tarefa: str; mensagens: list[Mensagem]; json_schema: dict
    max_tokens: int; timeout_s: float; temperatura: float = 0.0; seed: int = 42
# RespostaBruta: texto, modelo, modelo_sha256, tokens_entrada, tokens_saida, duracao_ms

class ServicoIA:   # ponto de entrada único das features; ninguém chama o adaptador direto
    def executar(self, tarefa: str, variaveis: dict, Modelo: type[BaseModel],
                 especializar: Callable[[dict], dict] | None = None) -> SaidaValidada[Modelo]: ...
    # 1) carrega prompt e schema registrados (nome e versão por tarefa em config/ia.yaml)
    # 2) renderiza (string.Template), aplica GuardaPrivacidade, especializa o schema (enums dinâmicos)
    # 3) chama o adaptador, grava ia_chamada, entrada e saída brutas em nucleo.arquivo
    # 4) valida com Modelo (pydantic, extra="forbid"); inválido -> FalhaTemporaria("saida_invalida")
    # A validação de domínio (trecho literal, tema no perfil, data no trecho) é da feature,
    # com os utilitários de painel.nucleo.texto.
```

- **`local`**: chama `POST /v1/chat/completions` do `llama-server` por httpx (dependência existente) com `response_format: {type: json_schema, json_schema: {...}}` e `cache_prompt`. Usa `stream: true` internamente para poder fechar a conexão quando o timeout estoura. Confere `/health` e o modelo carregado.
- **`externo`**: httpx direto para a API do provedor (sem SDK), com saída estruturada por schema. Só é instanciado se `PAINEL_LLM_EXTERNO_HABILITADO=true` e `PAINEL_LLM_EXTERNO_RETENCAO_ZERO=true` (D005-02). Não há troca automática de `local` para `externo` (D005-01).
- **`fixo`**: respostas gravadas. Funciona por sequência injetada no teste ou por arquivo `tests/fixtures/ia/<tarefa>/<sha256 da entrada renderizada + schema especializado>.json`. Entrada sem resposta gravada = erro (falhar alto). Recusado com `PAINEL_AMBIENTE=producao`. É o adaptador do script de avaliação da 004 (CA004-12).
- **007**: o mesmo serviço `llm` atende ao chat interativo. Com `--parallel 1`, uma pergunta espera o trabalho em curso (risco R6, decisão no plano 007).

## 7. Prompts, schemas e configuração

### 7.1 Onde ficam e como são versionados

```
src/painel/recursos_ia/
  prompts/classificacao/v1.txt          # texto pt-BR, variáveis $titulo, $texto, $temas, $campos_resolvidos
  schemas/classificacao/v1.json         # gerado de painel/classificacao/ia_modelos.py (pydantic)
  prompts/diff_nt_trecho/v1.txt         # fallback opcional (T19)
  schemas/diff_nt_trecho/v1.json
```

- Uma mudança de texto exige **versão nova** (v2). Um teste falha se o arquivo de uma versão já registrada mudar de hash.
- Um teste de contrato confere se `schemas/*.json` é igual ao `model_json_schema()` do modelo pydantic.
- Na subida, o `trabalhador` registra tudo em `nucleo.ia_artefato`.

### 7.2 Schema `classificacao.v1` (resumo)

```json
{ "type": "object", "additionalProperties": false,
  "required": ["tipo", "tributos", "temas", "datas"],
  "properties": {
    "tipo":     { "enum": ["lei","decreto","resolucao","ato_conjunto","ato_tecnico","nota_tecnica",
                           "release","noticia","tabela","proposicao","outro", null] },
    "tipo_trecho": { "type": ["string","null"], "maxLength": 300 },
    "tributos": { "type": "array", "items": { "type": "object", "additionalProperties": false,
                  "required": ["codigo","trecho"],
                  "properties": { "codigo": { "enum": ["CBS","IBS","IS","transicao"] },
                                  "trecho": { "type": "string", "maxLength": 300 } } } },
    "temas":    { "type": "array", "items": { "...": "codigo (enum do perfil vigente) + trecho" } },
    "datas":    { "type": "array", "items": { "type": "object", "additionalProperties": false,
                  "required": ["tipo","data","trecho"],
                  "properties": { "tipo": { "enum": ["vigencia","homologacao","producao","prazo"] },
                                  "data": { "type": ["string","null"], "pattern": "^\\d{4}-\\d{2}-\\d{2}$" },
                                  "expressao_relativa": { "type": ["string","null"], "maxLength": 200 },
                                  "trecho": { "type": "string", "maxLength": 400 } } } } } }
```

**Especialização determinística** antes de cada chamada:
- campos já resolvidos por regra são fixados em `null` ou `[]` (`const`): no CA002-01, o LLM **não consegue** emitir tipo;
- o enum de `temas.codigo` vem do Perfil Fiscal vigente.

O hash do schema especializado vai para `ia_chamada`. A gramática restringe a forma, mas o código revalida tudo, porque `externo` e `fixo` não têm gramática.

**Validação de domínio** (em `painel.classificacao.ia`, com `painel.nucleo.texto`):

| Verificação | Se falhar |
| --- | --- |
| `trecho` contido no texto extraído (NFC, espaços colapsados, sem hífen de quebra de linha, sem distinguir caixa) | Atributo descartado (`trecho_nao_encontrado`) |
| Tema pertence ao perfil vigente | Tema descartado (`tema_inexistente`), com log WARN (CA002-03) |
| `data` igual a alguma data reconhecida pelo parser pt-BR **dentro do trecho** (`dd/mm/aaaa`, `1º de janeiro de 2027`, `01.01.2027`); com `expressao_relativa`, a data é calculada por código a partir de padrão fechado e a do LLM é ignorada | `data_nao_literal` (CA002-07) |

Sem data de vigência válida, o item fica `vigencia_nao_identificada` (ou `nao_aplicavel` por natureza, D002-09).

### 7.3 Configuração

| Variável (`PAINEL_`) | Uso | Ausente |
| --- | --- | --- |
| `LLM_ADAPTADOR` | `local` (padrão) / `externo` / `fixo` | `local` |
| `LLM_URL` | `http://llm:8080` | não sobe com `local` |
| `LLM_MODELO_ARQUIVO`, `LLM_MODELO_SHA256` | GGUF no volume `modelos` (somente leitura), conferido na subida | não sobe |
| `LLM_EXTERNO_HABILITADO`, `LLM_EXTERNO_RETENCAO_ZERO`, `LLM_EXTERNO_URL`, `LLM_EXTERNO_CHAVE` (segredo) | Adaptador externo | desligado |
| `LLM_FIXO_DIR` | Respostas gravadas (dev e testes) | — |

`config/ia.yaml` (versionado):

```yaml
versao_formato: 1
tarefas:
  classificacao:
    prompt: { nome: classificacao, versao: 1 }
    schema: { nome: classificacao, versao: 1 }
    max_tokens_entrada: 2500     # janela de texto: título, ementa, início e janelas em torno de "vigor", "vigência", "produção", "homologação", "a partir de"
    max_tokens_saida: 400
    timeout_s: 240
    max_tentativas: 3
    prioridade: 40
fila:
  atraso_limiar_min: 45          # fila.atrasada (preserva o SLA de 1 h da 005)
  llm_linha_de_base: true        # D002-10
```

`config/classificacao.yaml`: padrões de título por tipo, mapa fonte/natureza → tipo, padrões de NT (número e versão por portal), padrões de data absoluta e relativa, aliases de cabeçalho das tabelas de leiaute e de regras, limiar de texto por página para `texto_nao_extraivel` (padrão: < 20 caracteres em ≥ 80% das páginas), limites de PDF (500 páginas, 120 s). O `versao` do arquivo + SHA-256 = `regras_versao`.

Servidor (`llm`): imagem oficial do servidor do llama.cpp **fixada por digest**. Parâmetros:
- `--parallel 1`, `--ctx-size 8192`, `--threads` = vCPU − 2;
- modo de raciocínio do modelo desligado;
- sem download em tempo de execução: o GGUF é copiado para o volume pelo runbook.

## 8. Decisões técnicas (ADRs curtos)

**ADR-13 Fila de trabalho no PostgreSQL (`nucleo.trabalho`).**
- Contexto: P6 (assíncrono, um por vez, timeout, novas tentativas) e P8 (um banco). A 004 e a 005 reusam.
- Decisão: tabela de estado + histórico imutável de tentativas; tomada por `FOR UPDATE SKIP LOCKED`; arrendamento para recuperar trabalho de processo morto; idempotência por `chave`; prioridade numérica; resultado e próximo trabalho na mesma transação.
- Alternativas: Celery/RQ + Redis (peça nova, P8); biblioteca de fila sobre PostgreSQL, como procrastinate (traz schema e migrações próprios e é orientada a async; ganho pequeno para este volume); pgmq ou pg_cron (extensões a mais e lógica fora do Python).
- Consequência: cerca de 300 linhas no núcleo; métricas e auditoria da fila saem por SQL.

**ADR-14 Processo `trabalhador` com três laços (consumidor, `geral`, `ia`).**
- Contexto: a extração de um PDF longo não pode esperar um diagnóstico de 5 min, e o LLM tem de rodar um por vez.
- Decisão: um processo, três threads. A thread `ia` passa quase todo o tempo esperando HTTP, então não há disputa de GIL relevante. Cada laço tem batimento próprio (`trabalhador:ia`, `trabalhador:geral`, `trabalhador:consumidor`), vigiado pelo `vigia`.
- Alternativas: laço único (a extração fica presa atrás do LLM); um processo por fila (mais um serviço no Compose sem ganho real).
- Consequência: se o processo morre, os três laços param juntos, e o vigia detecta.

**ADR-15 Runtime local: servidor do llama.cpp em container próprio.**
- Contexto: CPU sem GPU, saída estruturada confiável, operação on-prem sem internet.
- Decisão: `llama-server` (API compatível com OpenAI, `json_schema` → gramática, cache de prefixo do prompt, `/health`), com imagem fixada por digest.
- Alternativas: Ollama (também usa llama.cpp e aceita `format` com schema; acrescenta registro e baixa de modelos e descarga automática, com menos controle de versão e de parâmetros); vLLM em CPU (pesado, voltado a throughput com lotes, sem ganho para um por vez); llama-cpp-python embutido no `trabalhador` (compilação nativa na imagem, travamento do modelo derruba o trabalhador, timeout difícil de impor).
- Consequência: um serviço a mais no Compose. Para trocar de runtime, só a URL e o adaptador mudam.

**ADR-16 Modelo de cerca de 8B instruct, Q4_K_M, licença Apache 2.0, decidido por benchmark.**
- Contexto: classificação e datas em pt-BR com trechos literais; a 005 precisa de qualidade de 7 a 8B (D005-01).
- Decisão: um modelo único para 002, 004, 005 e 007 (menos RAM e uma só operação). Padrão: família Qwen3 8B instruct (ou sucessora de mesma licença e porte disponível na T17), com cerca de 5 a 6 GB de RAM.
- Alternativas: cerca de 4B (cerca de 2× mais rápido, mais erros de trecho e tema; fica como plano B se o benchmark mostrar fila inviável); MoE de cerca de 30B com 3B ativos (qualidade melhor com velocidade próxima de um 3 a 4B, mas cerca de 18 a 20 GB de RAM; candidato se a VM tiver memória); Llama 3.x 8B e Gemma (licenças com restrições próprias).
- Consequência: a T18 mede tokens/s e acertos no conjunto de fixtures e registra a escolha em `config/ia.yaml` e `ia_chamada.modelo`.

**ADR-17 Saída estruturada em três camadas.**
- Decisão:
  1. a gramática do schema especializado garante a forma;
  2. o pydantic (`extra="forbid"`, tipos estritos) valida o schema;
  3. os validadores de domínio cuidam de trecho literal, tema do perfil e data no trecho.
  Inválido nas camadas 1 e 2: nova tentativa. Falha de domínio: descarta o **campo** e registra.
- Alternativas: só "modo JSON" e validação (mais tentativas inválidas em CPU, tempo caro); pedir conserto ao LLM (proibido pela P2).
- Consequência: tentativas raras no `local`; `externo` e `fixo` passam pelas mesmas camadas 2 e 3.

**ADR-18 Prompts e schemas versionados no repositório, registrados com hash.**
- Decisão: arquivos por versão; registro em `nucleo.ia_artefato` na subida; `ia_chamada` com entrada e saída brutas em arquivo; classificação com versões de prompt, schema, modelo, regras e perfil.
- Alternativa: prompts no banco editáveis pela interface (sem revisão por PR, viola a rastreabilidade).
- Consequência: qualquer saída pode ser reproduzida com o adaptador `fixo` a partir da entrada gravada.

**ADR-19 Regra primeiro; uma chamada de LLM por item, com janela limitada.**
- Decisão:
  - tipo por natureza, papel, fonte, `artType` do XML INLABS e padrões de título;
  - tributos e temas por palavras-chave do perfil, com o termo como trecho;
  - datas por padrão.
  Só o que faltar vai ao LLM, numa única chamada, com até 2.500 tokens de entrada. Divergência entre regra e LLM: vale a regra (`divergencia`).
- Alternativa: LLM para tudo (cerca de 3× a carga, sem ganho de explicabilidade).
- Consequência: CA002-01, CA002-16 e CA002-17 sem LLM. A qualidade das palavras-chave do perfil (003) passa a importar.

**ADR-20 Diff de NT determinístico; LLM só como fallback.**
- Contexto: uma NT tem cerca de 100 páginas (60 a 80 mil tokens), inviável inteira em CPU. Leiaute e regras ficam em tabelas.
- Decisão: o pdfplumber extrai as tabelas por página. Linhas de leiaute têm chave = ID do campo (ou grupo + tag); linhas de regras têm chave = código da regra ou rejeição. Datas tipadas saem por padrão na seção de cronograma. Comparação por chave → entradas com página e trecho das duas versões. Diff textual por página (difflib) como apoio. Página com cara de leiaute e tabela não reconhecida → `estrutura_parcial = true`; fallback de LLM só nos trechos alterados (T19, opcional).
- Alternativa: o LLM lê as duas versões (horas por NT em CPU, alto risco de alucinação).
- Consequência: depende do formato real (D002-06). Os aliases de cabeçalho ficam em configuração.

**ADR-21 Extração de PDF em subprocesso com limites.**
- Contexto: PDF malformado pode travar ou estourar a memória do pdfminer.
- Decisão: `multiprocessing` (contexto spawn) com timeout, limite de páginas e de memória (`resource.setrlimit`). Estourou: `limite_excedido`.
- Alternativa: extração no próprio laço (um PDF ruim congela a fila `geral`).

**ADR-22 Datas: literal para o LLM, relativas por código.**
- Decisão: data absoluta exige que o trecho a contenha (CA002-07). Expressões relativas ("na data de sua publicação", "N dias após a publicação", "primeiro dia do Nº mês subsequente") são calculadas por código a partir de `publicado_em`, com padrões fechados. Padrão desconhecido → `vigencia_nao_identificada`, com o trecho exibido na revisão (suposição D002-07).
- Alternativa: aceitar a data calculada pelo LLM (viola a P2).

**ADR-23 Linha de base: classifica sem disparar a cadeia de alertas.**
- Decisão: extração e regras na hora (o texto alimenta a 007 e a comparação futura); LLM com prioridade 90; eventos com `linha_de_base = true`. A 004 avalia, mas a 009 não alerta (D001-14). Na fila de revisão, a 008 agrupa e recolhe a linha de base.
- Alternativa: não chamar o LLM para a linha de base (temas vazios, e a 004 descartaria por falta de tema).

## 9. Dependências e justificativas

| Dependência | Justificativa (1 linha) | Alternativa descartada |
| --- | --- | --- |
| pdfplumber (traz pdfminer.six) | Texto por página e extração de tabelas com coordenadas, base do diff de NT; licença MIT | pypdf (sem tabelas confiáveis); PyMuPDF (AGPL); poppler `pdftotext` (binário do SO, sem API de tabelas) |
| Servidor do llama.cpp (imagem, infraestrutura) | Inferência em CPU com gramática de JSON Schema, cache de prefixo e `/health` | Ollama, vLLM-CPU, binding embutido (ADR-15) |
| Modelo GGUF de cerca de 8B Apache 2.0 (artefato) | Qualidade pt-BR suficiente em CPU com licença permissiva | 4B (plano B), MoE 30B-A3B, licenças restritas (ADR-16) |
| reportlab (**só dev**) | Gera PDFs de NT fictícios (com tabelas e páginas) e PDF só com imagem para os testes | Commitar PDFs binários sem gerador (difícil manter); fpdf2 (LGPL) |
| openpyxl (**condicional**, já previsto no 001) | Só se a tabela SVRS for XLSX (D001-12) | — |

Sem dependência nova para: fila (psycopg), cliente do LLM (httpx), schemas (pydantic), templates de prompt (`string.Template`), diff textual (`difflib`), CSV (`csv`), subprocesso com limites (`multiprocessing`, `resource`). OCR **não** entra (D002-03); se entrar, Tesseract (`por`) via ocrmypdf seria a candidata, com custo alto de CPU.

## 10. Estratégia de testes

Base do 001, mais:
- adaptador `fixo` ou `AdaptadorEspiao` (conta chamadas);
- servidor falso do `llama-server` (stdlib `http.server`), que valida o corpo (`response_format.json_schema`), simula atraso e conexão recusada e registra quantas requisições correm ao mesmo tempo;
- PDFs de NT gerados por reportlab nas fixtures.

**Nenhum teste usa LLM real nem portal real.** A suíte `llm_real` (T18) roda à mão na VM, fora do CI.

| CA | Tipo | Como testar |
| --- | --- | --- |
| 01 | unidade + integração | Unidade: tabela título → tipo (inclui "NT 2025.002 v1.30" e casos que não podem casar). Integração: evento `documento_nova_versao` de item do Portal NF-e com esse título; classificação `tipo = nota_tecnica`, atributo `origem = regra`; o schema enviado ao espião tem `tipo` fixado em `null`; o tipo não é solicitado ao espião. |
| 02 | integração | Ato conjunto fixture sobre split payment; o `fixo` devolve tributos [CBS, IBS] e tema `split_payment` com trechos presentes no texto. Atributos gravados com `origem = llm` e trecho; `classificacao.concluida` publicado. |
| 03 | unidade + integração | O `fixo` devolve o tema `agro_xyz`, fora do perfil fake. `descarte_ia` com `tema_inexistente`, log WARN em JSON; os demais temas preservados. |
| 04 | integração | O `fixo` devolve JSON inválido 3 vezes. `trabalho.estado = falhou`, 3 `trabalho_tentativa` com `saida_invalida`, `item_situacao = classificacao_pendente`, evento `classificacao.pendente`, **0** linhas em `classificacao.classificacao` para o item. |
| 05 | unidade + integração | Parser pt-BR: "1º de janeiro de 2027" → 01/01/2027. Regra de vigência sobre "Esta Resolução entra em vigor em 1º de janeiro de 2027": `data` `vigencia` com o trecho contendo a frase, `origem = regra`, sem LLM. |
| 06 | integração | Texto sem datas; o `fixo` devolve `datas: []`. `vigencia_estado = nao_identificada`; o item aparece em `classificacao.fila_revisao`; evento `vigencia_nao_identificada`. |
| 07 | unidade + integração | O `fixo` devolve `2027-03-01` com o trecho "a partir de 1º de janeiro de 2027". `descarte_ia` com `data_nao_literal`; o item vai para `vigencia_nao_identificada`. |
| 08 | integração | Serviço `corrigir` (e CLI) com data e justificativa → classificação nº 2, `origem = humano`, `anterior_id` = nº 1; nº 1 intacta (UPDATE recusado pelo gatilho); `nucleo.auditoria` com antes, depois e justificativa; sem justificativa → recusa em pt-BR. |
| 09 | integração | NT fictícia v1.20/v1.30 (reportlab): `cClassTrib` com tamanho 3 → 6 e campo novo. Seção `campo`: 2 entradas (`alterado/tamanho` e `incluido`), com `pagina_anterior` (quando houver) e `pagina_nova`. |
| 10 | integração | Mesmas fixtures: uma regra muda de condição e outra é incluída. Seção `regra` com texto anterior e novo e páginas. |
| 11 | integração | Produção 01/02/2027 → 01/03/2027 na seção de cronograma. Seção `data`: `producao` com as duas datas; `producao_nova` no evento. |
| 12 | integração | Mesmo conteúdo com fonte, espaçamento e quebras de página diferentes. As três seções vazias, `sem_alteracao_estrutural = true`, `diff_textual_sha256` presente e legível. |
| 13 | integração | PDF só com imagem (reportlab `drawImage`). `extracao` com `texto_nao_extraivel`, evento `classificacao.extracao_falhou` da categoria `conteudo`, nenhum trabalho de classificação, `item_situacao = extracao_falhou`. PDF protegido → `pdf_protegido`. |
| 14 | integração | 20 itens. `enfileirar` retorna em < 50 ms cada. O servidor falso registra **no máximo 1** requisição simultânea. A 3ª requisição atrasa além do `timeout_s` → tentativa `timeout`, nova tentativa e sucesso. Segunda instância do laço `ia` → falha ao obter o lock e encerra. Arrendamento vencido → trabalho volta a `pendente`. O vigia publica `fila.atrasada` com relógio falso. |
| 15 | unidade + integração | Cronograma "ambiente de homologação a partir de 05/01/2027" e "produção a partir de 01/02/2027". Duas datas tipadas com seus trechos, `origem = regra`. Variante em que só o LLM (`fixo`) acha as datas: mesma saída, `origem = llm`. |
| 16 | integração | CSV v1/v2 (formato suposto, D001-12): um código incluído, uma descrição alterada. `diff_tabela_entrada` com `incluido` e `alterado/descricao` com valor anterior e novo; **0** chamadas no espião; classificação `tabela`, [CBS, IBS], `cclasstrib`, `origem = regra`. |
| 17 | integração | Evento `item_criado` com natureza `proposicao` (Câmara e Senado). `tipo = proposicao`, `origem = regra`, `vigencia_estado = nao_aplicavel`, **0** chamadas no espião. |

Testes de base (sem CA):
- imutabilidade das novas tabelas (também como dono);
- `ia_artefato` recusa versão com hash diferente;
- teste de contrato schema JSON = pydantic;
- `GuardaPrivacidade` recusa prompt com CNPJ válido;
- `externo` não sobe sem as duas flags; `fixo` recusado em produção;
- o adaptador local envia `json_schema` e fecha a conexão no timeout;
- o consumidor não duplica trabalho quando o mesmo evento é relido;
- o `trabalhador` não importa `coleta.coletores`.

## 11. Ordem de implementação

Um commit por tarefa, em pt-BR, com teste junto. Nada começa antes da aprovação da spec 002 e deste plano.

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T00 | `0003_nucleo_trabalho_ia.sql` (`trabalho`, `trabalho_tentativa`, `ia_artefato`, `ia_chamada`, visão `metrica_trabalho`) + testes de imutabilidade | base | T02/T05 do plano 001 |
| T01 | `nucleo.fila`: `enfileirar`, tomada com SKIP LOCKED, arrendamento, espera crescente, falha definitiva, registro `@tarefa`, lock por fila | 14 (núcleo) | T00 |
| T02 | `nucleo.eventos.consumir` (consumo transacional) | base | T04 do plano 001 |
| T03 | Processo `trabalhador` (três laços, batimentos, `trabalhador executar`, CLI `fila listar`) + vigia (batimento e `fila.atrasada`) + serviço no Compose | 14 | T01, T02, T20 do plano 001 |
| T04 | `nucleo.texto`: normalização para comparação, `contem_trecho`, parser de datas pt-BR (absolutas e relativas fechadas) | 05, 07, 15 (unidade) | D002-07 (só relativas) |
| T05 | `nucleo.ia`: interface, `ServicoIA`, artefatos com hash, especialização de schema, `GuardaPrivacidade`, adaptadores `fixo` e espião, gravação em `ia_chamada` | 03, 04 (base) | T00 |
| T06 | Adaptador `local` (httpx, `json_schema`, streaming com cancelamento, `/health`, `ia.indisponivel`/`ia.normalizada`) + servidor falso + serviço `llm` no Compose | 14 | T05 |
| T07 | Adaptador `externo` desligado, com guardas de configuração | P4 | D005-02 (só para ligar) |
| T08 | `0004_classificacao.sql` (tabelas e visões da §5.2) | base | T00 |
| T09 | Extração HTML (seletor da fonte), XML INLABS e texto de capítulo; evento `texto_extraido` | base 05 | T08 |
| T10 | Extração PDF (pdfplumber em subprocesso, limites, `texto_nao_extraivel`, `pdf_protegido`) + gerador de fixtures reportlab | 13 | T08; D002-03 (só OCR) |
| T11 | Consumidor `classificacao`: mapa evento → trabalhos, linha de base e prioridades | 14 | T02, T09 |
| T12 | Regras: tipo (natureza, papel, fonte, `artType`, título), número e versão de NT, proposição, tabela, tributos e temas por palavra-chave, datas por padrão; `config/classificacao.yaml`; leitor do Perfil Fiscal (porta + fake) | 01, 05, 15, 17 | D002-01, D002-02 (suposições); leitor real depende da 003 |
| T13 | Tarefa `classificar_llm`: prompt e schema v1, validação de domínio, `descarte_ia`, `divergencia`, persistência, `pendente` e eventos | 02, 03, 04, 06, 07 | T05, T12 |
| T14 | Correção humana (serviço + CLI com ator e justificativa + auditoria) e visão `fila_revisao` | 06, 08 | T13 |
| T15 | Parser estrutural de NT (tabelas de leiaute e de regras, cronograma tipado, `estrutura_parcial`) | 09, 10, 11, 15 | **D002-06** (fixture real para validar) |
| T16 | Diff de NT (ligação por `nt_numero`, comparação por chave, páginas e trechos, diff textual, evento) | 09–12 | T15; D002-12 |
| T17 | Diff de tabela SVRS (leitor por formato, chave = código, evento) | 16 | **D001-12** |
| T18 | Benchmark em CPU (script `painel ia avaliar`, suíte `llm_real`), escolha final do modelo, `config/ia.yaml`, runbook (copiar o GGUF, conferir o hash, subir o `llm`) | volume, ADR-16 | Tamanho da VM (D002-16) |
| T19 | (Opcional) Fallback de LLM no diff de NT, sobre trechos alterados com `estrutura_parcial` | 09, 10 (robustez) | Só se T15 com NT real mostrar tabelas não reconhecidas |

Prioridade: T00 a T06 primeiro, porque destravam 004 e 005 (fila e IA). Depois T08 a T14, e por fim T15 a T18. A T16 pode escorregar até a NT de novembro (ata).

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| R1 Volume em CPU: dia de DOU cheio + NT longa + 004 e 005 na mesma fila `ia` | SLA de 1 h da 005 estoura | Estimativa abaixo; regra primeiro; uma chamada por item; janela de 2.500 tokens; cache de prefixo; prioridade por etapa; linha de base em 90; pré-filtro INLABS (D001-15); `fila.atrasada` aos 45 min; externo como contingência só se D005-01/02 autorizarem |
| R2 Formato real das NTs (tabelas sem bordas, cabeçalhos variados, NFS-e diferente de NF-e) | Diff estrutural vazio ou errado | Aliases em configuração; `estrutura_parcial` visível na tela; diff textual sempre disponível; validação com a NT de novembro (D002-06); T19 como fallback |
| R3 Datas relativas e prazos escritos de muitas formas | Muitos itens em `vigencia_nao_identificada` | Padrões relativos fechados (D002-07); a fila de revisão mostra o trecho candidato; métrica de taxa de não identificados por fonte |
| R4 Qualidade do modelo de 8B em pt-BR jurídico | Temas errados, descartes frequentes | Validação de domínio descarta sem inventar; benchmark T18; troca de modelo é só configuração e fica registrada |
| R5 Gramática de JSON Schema não cobre todas as palavras-chave (ex.: `pattern` complexo) | Saída fora do schema | Camadas 2 e 3 validam sempre; schema mantido simples (enums, `maxLength`) |
| R6 Chat da 007 disputa o único slot do `llama-server` | Pergunta espera o trabalho em curso (minutos) | Decisão no plano 007: `--parallel 2` com um slot reservado ao interativo, ou pausa da fila `ia` durante a sessão de chat; a fila continua "um por vez" |
| R7 Timeout não interrompe a geração no servidor | Slot ocupado depois do timeout | Streaming + fechamento da conexão + `max_tokens`; conferir na T06 com o servidor real (fora do CI) |
| R8 PDF malicioso ou gigante | Trava ou estoura a memória | Subprocesso com limites (ADR-21) |
| R9 Perfil Fiscal (003) atrasa | Temas sem validação | Porta de leitura com fake; em produção, classificação só sobe com o perfil v0 carregado (falha alta se faltar) |
| R10 RAM da VM insuficiente para banco + modelo | OOM ou swap | 8B Q4 com cerca de 6 GB; limites de memória no Compose; T18 mede |

**Estimativa de custo por item** (hipótese: 16 vCPU com AVX2, 8B Q4_K_M; geração de 6 a 10 tokens/s e leitura de 60 a 120 tokens/s; **a medir na T18**):

| Trabalho | Entrada / saída | 8B | 4B (plano B) |
| --- | --- | --- | --- |
| Classificação só por regra | — | < 1 s | < 1 s |
| Classificação com LLM | cerca de 2.000 tokens (cerca de 800 em cache) / 250 | 40–70 s | 20–35 s |
| Extração de PDF de 100 páginas (fila `geral`) | — | 30–120 s | — |
| Parser + diff de NT (fila `geral`) | — | 5–30 s | — |
| Diff de tabela | — | < 5 s | — |
| Dia típico: 15 a 60 itens oficiais com LLM | — | 10–70 min de fila `ia` só na 002 | 5–35 min |
| Linha de base: 300 a 800 itens | — | 3–14 h em prioridade 90 (madrugada e ociosidade) | 2–7 h |

## 13. Suposições e dúvidas

| ID | Situação | Suposição do plano | Se a resposta for outra |
| --- | --- | --- | --- |
| D002-01 | aberta | Tipo `outro` + `tipo_detalhe` literal (portaria, IN, parecer, P&R, XSD, comunicado, versão da Calculadora) | Ampliar a lista = migração de CHECK + regras; mapear para tipo existente = só regras; reclassificação gera versão nova |
| D002-02 | aberta | `transicao` é marcador combinável em `tributos` (ex.: [CBS, transicao]) | Se for tributo exclusivo: validação no schema e nas regras; nenhuma tabela muda |
| D002-03 | aberta | Sem OCR: PDF sem texto = `texto_nao_extraivel` + alerta ao fiscal | OCR no MVP: Tesseract via ocrmypdf na fila `geral` (cerca de 2 a 10 s por página em CPU), `metodo = pdf_ocr`; dependência nova e imagem maior |
| D002-04 | aberta | Diff de NT para todo item classificado `nota_tecnica` com número e versão reconhecidos, de qualquer fonte oficial (NF-e, NFS-e, CGIBS, Suframa); XSD fora | Restringir = lista de fontes em `config/classificacao.yaml`; incluir XSD = novo parser (estrutura de elementos), sem mudar tabelas |
| D002-06 | aberta | Fixtures fictícias até a NT de novembro/2026 (ata) | Com NT real: ajustar os aliases (T15) antes de declarar o CA002-09 a 11 aceito em dados reais |
| D001-12 | aberta (001) | CSV/XLSX; PDF só com risco | PDF: tabelas pelo pdfplumber, com o mesmo `diff_tabela`, mas sujeito a R2 |
| D001-14 | proposta (001) | Linha de base: extrai e classifica (LLM em prioridade 90), eventos marcados, sem alerta (ADR-23) | Alerta do histórico: a 009 ignora a marca; nada muda na 002 |
| D001-15 | proposta (001) | Pré-filtro INLABS por termos reduz o DOU a dezenas de matérias por dia | Sem filtro: centenas de matérias por dia; a 002 classifica todas por regra e o LLM só as que tiverem termo da reforma (exige D002-13 estendida às oficiais) |
| D004-09 | aberta (004) | A 002 entrega `producao` tipada; a escolha da data é da 004 | — |
| D005-01/02 | abertas (005) | Sem contingência externa automática | Autorizado: regra de desvio na fila (`fila.atrasada` → adaptador externo para tarefas marcadas), registrada em `ia_chamada.adaptador` |
| **D002-07** | **nova** (registrada na spec) | Datas relativas a partir de padrões fechados, calculadas por código a partir de `publicado_em`, com trecho (ADR-22) | Se só valer data literal: os relativos vão para a revisão humana (mais volume em `vigencia_nao_identificada`) |
| **D002-08** | **nova** (registrada na spec) | `tributos = []` permitido, significando "nenhum tributo da reforma identificado" (DOU, proposições de IR, manchetes) | Se for obrigatório "um ou mais": esses itens vão para `classificacao_pendente`, com volume alto de revisão |
| **D002-09** | **nova** (registrada na spec) | `vigencia_estado = nao_aplicavel` para `manchete`, `proposicao`, `versao_calculadora` e `tabela` | Se a vigência for exigida de todos: a fila de revisão enche de itens sem vigência possível |
| **D002-10** | **nova** (registrada na spec) | Linha de base aparece na fila de revisão, agrupada e recolhida | Ocultar da revisão: filtro na visão `fila_revisao` |
| **D002-11** | **nova** (registrada na spec) | Nova versão do Perfil Fiscal não reclassifica itens antigos; reprocessamento sob demanda (`painel classificacao reprocessar --item/--desde`), com versão nova | Reclassificação automática: trabalho em lote de prioridade 80 por evento `perfil.nova_versao` (custo alto em CPU) |
| **D002-12** | **nova** (registrada na spec) | NT ligada pela 002 por `nt_numero` (ex.: `2025.002`), independentemente da chave canônica da 001; a regra de chave da 001 para NT deve **incluir** a versão (cada versão é um item) | Se a chave excluir a versão (mesmo item, documento novo): a 002 funciona igual; só muda a origem do `item_anterior_id` |
| **D002-13** | **nova** (registrada na spec) | Complementares (manchetes, proposições) classificados só por regra, sem LLM | LLM para manchetes: mais cerca de 30 a 60 chamadas por dia na fila `ia`, só configuração |
| **D002-14** | **nova** (registrada na spec) | Tipo de data `prazo` para "prazo de adequação" e demais prazos do RF07 (além de vigência, homologação e produção) | Outra taxonomia: enum + migração de CHECK |
| **D002-15** | **nova** (registrada na spec) | A correção humana de data aceita `observacao` (fonte da informação) opcional, sem trecho obrigatório | Trecho obrigatório: o serviço valida o trecho no texto extraído |
| **D002-16** | **nova** (registrada na spec) | VM com pelo menos 16 vCPU (AVX2) e 32 GB de RAM; GGUF entregue offline | Menos recursos: modelo de 4B (plano B) e revisão da estimativa e do SLA da 005 |
| — | resolvida (29/10/2026) | Spec 009 ajustada: falhas de processamento de conteúdo vão ao fiscal; `ia.indisponivel`, `fila.atrasada` e processo parado vão ao fiscal e à equipe ClearAI | — |
| — | suposição | Antes da 008 e da 010, correção humana e consulta à fila de revisão pela CLI, com `ator` informado (como o catálogo do 001) | Tela da 008/010 chama o mesmo serviço |

## Adendo (29/10/2026) — mudanças na base propostas por planos posteriores

| Origem | Mudança | Onde está descrita |
| --- | --- | --- |
| Plano 003 | `GuardaPrivacidade` reconhece também o CNPJ alfanumérico | Plano 003 §2 |
| Plano 004 (M1) | Nova tentativa de IA com variação controlada (temperatura e seed registradas) | Plano 004 §2 |
| Plano 004 (M2) | CNPJ/CPF em texto de norma são mascarados em vez de recusados; recusa mantida no contexto da ClearIT | Plano 004 §2 |
| Plano 004 (M3, M4) | Tarefas periódicas no `trabalhador`, vigiadas pelo `vigia` | Plano 004 §2 |
| Plano 004 (M5) | Evento `classificacao.diff_nt_falhou` quando o diff de NT falha | Plano 004 §2 (implementado na tarefa T03 do plano 004) |
| Plano 005 (M6) | `nucleo.fila.repriorizar`: só sobe a prioridade de trabalho pendente | Plano 005 §2 |
| Plano 005 (M7) | Monitor do prazo de 1 h dos diagnósticos no `vigia` | Plano 005 §2 |
| Plano 007 | `llama-server` com `--parallel 2` (um slot reservado ao chat), `gerar_estruturado_stream` no adaptador e resultado `cancelada` em `ia_chamada`; pausa cooperativa no laço `ia`; segundo `llama-server` para embeddings | Plano 007, ADR-81 e ADR-86 |
| Plano 007 | Evento `classificacao.texto_extraido` ganha `capitulo_versao_id` (extensão compatível) | Plano 007 §6 |
| Plano 009 | Processo novo `despachante` (em vez de despachar no `vigia`, para que o `vigia` parado também gere alerta); fila `alertas` em `nucleo.trabalho` | Plano 009, ADR-70 e ADR-71 |

## Adendo (25/11/2026) — respostas do fiscal às dúvidas D002

| Dúvida | Resposta | Efeito no plano |
| --- | --- | --- |
| D002-01 | Tipo `outro`, fiscal avalia | Mantida a suposição (`outro` + `tipo_detalhe`). A visão `fila_revisao` passa a incluir itens com `tipo = outro` sem correção humana posterior (motivo `tipo_outro`) |
| D002-02 | Marcador combinável | Mantida a suposição |
| D002-03 | OCR entra | Nova extração `pdf_ocr`: PDF sem texto → páginas renderizadas por **pypdfium2** (Apache-2.0/BSD, roda sem binário do SO) e lidas pelo **Tesseract** (`tesseract-ocr` + `tesseract-ocr-por` na imagem Docker), chamado por subprocesso com timeout. Limites próprios: `ocr_max_paginas` (padrão 50), `ocr_timeout_s` por página (60) e 300 dpi. Sem texto mesmo com OCR → `texto_nao_extraivel`. Tesseract ausente no ambiente com OCR ligado → o processo não sobe (falhar alto). Estimativa: 3 a 10 s por página em CPU, fila `geral` |
| D002-04 | CGIBS e Suframa em stand-by | Diff de NT só para itens das fontes listadas em `config/classificacao.yaml` → `diff_nt.fontes` (padrão: `nfe-notas-tecnicas`, `nfse-documentacao-tecnica`); as demais NTs são classificadas, mas sem diff |
| D002-06 | Não há NT real | Fixtures fictícias (reportlab) seguem sendo a referência; a validação com NT real fica para quando houver |
| D002-07 a 12, 14, 16 | "Sim, segue a proposta" | Suposições do §13 viram decisões |
| D002-13 | Regra destacada para validação | Implementada como proposta; mudar para LLM é só configuração (`ia.yaml` → `classificacao.complementares_llm: false`) |
| D002-15 | **Trecho obrigatório** | `corrigir` exige `trecho` em toda data informada; o trecho precisa estar no texto extraído do item (`contem_trecho`) ou, se o item não tem extração (manchete, proposição), no título ou na ementa. Senão, recusa em pt-BR (CA002-20). `observacao` continua opcional |

Dependências novas: `pypdfium2` (renderização para OCR) e o binário `tesseract` na imagem (infraestrutura).

## Notas de implementação (26/11/2026)

| # | Ajuste | Motivo |
| --- | --- | --- |
| N1 | Migrações renumeradas: `0003` fila/IA, `0007` fila `alertas`, `0008` classificação (`0004`–`0006` foram os ajustes da 001) | Ordem real de entrega |
| N2 | `extracao` com dois índices únicos parciais (documento e capítulo) e `pdf_ocr` no CHECK | Revisão do arquiteto (I9, I12) |
| N3 | `classificacao` guarda `nt_portal`; o diff liga versões por (portal, número) | NT da NF-e e da NFS-e podem ter o mesmo número (I11) |
| N4 | A marca de linha de base vem do evento/captura, não do item | Revisão I1 |
| N5 | Versão de documento que tem capítulos (texto compilado do Planalto) não é extraída inteira; os capítulos alterados viram itens | Revisão I8 |
| N6 | Sem Perfil Fiscal carregado, as tarefas de classificação falham alto (`FalhaDefinitiva`) | Risco R9 (a 003 traz o leitor real) |
| N7 | Numeração da classificação com `pg_advisory_xact_lock` por item | Revisão R11 |
| N8 | `fila_revisao` inclui itens `tipo = outro` sem correção humana | D002-01 |
| N9 | Correção humana confere o trecho no texto extraído (ou título/ementa) e a data no trecho | D002-15 |
| N10 | Tarefas de IA e de extração em módulos feitos em paralelo por agentes geradores, integrados por merge com os contratos do arquiteto | Organização do trabalho |
| Pendente | `indisponivel` do LLM ainda consome tentativa (R8) e os eventos `ia.indisponivel`/`ia.normalizada` não são publicados pelo laço `ia`; serviço `llm` no Compose e T18 dependem da VM definitiva | — |

### Correções pelas revisões de 26/11/2026 (code-review e security-auditor)

| Origem | Correção |
| --- | --- |
| Segurança (alta) | Classificação automática nunca grava por cima de correção humana (P3); `corrigir` pega a trava do item antes de ler |
| Segurança | Linhas `###` no texto da norma são neutralizadas antes de montar as mensagens (injeção de prompt); a prova do trecho do LLM vale só na janela enviada (mascarada); variações de CNPJ/CPF (espaços, prefixo colado, caixa) mascaradas com dígito verificador; subprocesso do PDF com ambiente mínimo e resposta em JSON com limite (sem pickle); `painel_app` só altera colunas de estado da fila (0009); auditoria da correção com tributos, temas, usuário do SO e host |
| Código | `Adiar`: Perfil Fiscal ausente e LLM indisponível não consomem tentativa (resolve R8); `ao_falhar` isolado em savepoint; batimento dentro do `try`; `extrair` com prazo do pior caso de OCR, nova tentativa em `erro_interno`, unicidade só para extração bem-sucedida (0009) e `ao_falhar` que grava a falha e alerta; chave do texto compilado inclui a versão; schema do LLM só abre o que `faltando` indica; correção preserva a origem de tipo, tributos e temas não alterados |
| Pendente | Eventos `ia.indisponivel`/`ia.normalizada` no laço `ia`; caminho absoluto do tesseract fixado na subida; `llama-server` em rede interna quando entrar no Compose; retenção zero do provedor externo é declaração de configuração (documentar no contrato) |

## Decisões de 26/11/2026 — OCR, Docling e origem do modelo (aprovadas pelo usuário)

**ADR-24 OCR continua no Tesseract; Docling só como extrator alternativo de NT, decidido por benchmark.**
- Contexto: o Docling (conversor de documentos com análise de layout e reconstrução de tabelas) reconstrói
  tabelas melhor que o pdfplumber, o que ataca o risco R2 do diff de NT. Por outro lado, exige PyTorch e modelos
  de algumas centenas de MB, consome alguns GB de RAM e segundos de CPU por página, disputando a VM com o LLM
  (P6), e baixa modelos do Hugging Face na primeira execução.
- Decisão:
  1. OCR padrão segue com Tesseract `por` (D002-03), leve e suficiente para normas digitalizadas;
  2. Docling entra só na T19, como extrator alternativo de NT para as páginas marcadas `estrutura_parcial`,
     atrás do mesmo contrato `ResultadoExtracao`;
  3. a adoção depende de benchmark com NTs reais (a NT de novembro ou 2 a 3 NTs antigas do Portal NF-e indicadas
     pelo fiscal), medindo campos e regras reconhecidos, tempo por página e RAM;
  4. se adotado, os modelos do Docling são copiados offline e conferidos por SHA-256 (sem download em execução).
- Consequência: nenhuma dependência nova agora; T19 passa a ter critério de entrada claro.

**ADR-25 Modelo: GGUF instruct genérico do Hugging Face servido pelo llama.cpp; especialização só por benchmark.**
- Contexto: modelos "fiscais/jurídicos" em pt-BR publicados no Hugging Face costumam ser pequenos, sem avaliação
  pública confiável, com licenças variadas e anteriores à LC 214/2025. A tarefa da 002 é classificar e copiar
  trechos literais em JSON; o conhecimento de domínio vem das regras, do Perfil Fiscal e do texto oficial.
- Decisão:
  1. pesos baixados do Hugging Face em GGUF (padrão: família Qwen3 ~8B instruct, Apache 2.0, Q4_K_M), copiados
     offline para o volume `modelos` e conferidos por SHA-256 na subida;
  2. servidor `llama-server` (ADR-15), não Ollama. Trocar para Ollama continua possível só pelo adaptador `local`
     (API compatível com OpenAI), se a equipe de infraestrutura preferir operar Ollama;
  3. qualquer modelo especializado é avaliado no mesmo benchmark da T18, com os mesmos critérios;
  4. caminho de especialização futuro: as correções humanas (trecho + justificativa) formam um conjunto rotulado
     real da ClearIT; com algumas centenas de casos, avaliar ajuste fino leve (LoRA) do modelo genérico.
- Consequência: nenhuma mudança de código; T18 ganha o conjunto de avaliação a partir das correções humanas.

## Nota de implementação (20/12/2026) — lote pelo gateway LiteLLM do GX10

Decisão do usuário: a IA do lote (002/004/005) pode usar o gateway, com chave própria (`PAINEL_LLM_CHAVE`). Detalhes em
`src/painel/nucleo/ia/configuracao.py`. Pontos que mudam este plano:

- **Modo servidor** do adaptador `local`: `PAINEL_LLM_URL` + `PAINEL_LLM_MODELO` + `PAINEL_LLM_REVISAO`, sem arquivo
  nem SHA-256; a revisão vai para `ia_chamada.parametros.modelo_revisao` (`modelo_sha256` fica nulo). Fora de dev/demo,
  exige `https://` e chave.
- **"Um por vez" (§6.3, P6)**: `PAINEL_LLM_WORKERS` (padrão 1, que mantém o plano) põe N laços da fila `ia` no único
  processo que tem o lock, com teto `PAINEL_LLM_SIMULTANEAS` (padrão 4; `WORKERS ≤ SIMULTANEAS`).
  PRESUMIDO(ti-lote-gateway-workers): com 4 workers a constituição (P6) precisa ser revista. Resultados atrasados
  (extração/classificação mais antiga) são descartados na gravação.
- **HTTP 429 ou teto local cheio**: `Adiar("indisponivel")` com o `Retry-After` (1–900 s) ou 60 s, sem consumir
  tentativa; a origem (`http_429`/`teto_local`) fica em `ia_chamada.parametros.ocupada_origem`.
- **Mudanças no modo arquivo**: `/v1` final da URL é removido; o teto de simultâneas também vale; `MODELO`/`REVISAO`
  junto com `MODELO_ARQUIVO`/`SHA256` impede a subida; com chave, o corpo de erro não vai para mensagens nem logs.
- `CORPO_EXTRA` (lote e chat) aceita só `chat_template_kwargs`, `top_k`, `min_p`, `repetition_penalty`,
  `presence_penalty` e `frequency_penalty`.
