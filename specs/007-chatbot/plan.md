# Plano 007 — Chatbot

Status: **rascunho** · Spec: 007 (CHECKPOINT 1) · Constituição: v1.1 · Base: planos 001, 002 e 010 · Data: 29/10/2026

> Nota (18/12/2026): telas Jinja2 do chatbot removidas em 18/12/2026; endereços antigos levam ao React (ADR-100,
> plano 008; D006-31). `GET /chat` → `/app/chat` (mesma consulta, inclusive `pergunta=<id>`) e `GET /chat/historico`
> → `/app/chat?historico=1` (mantém `escopo`); o `POST /chat` saiu. Resposta gravada por id:
> `GET /api/chat/perguntas/{id}` (só a dona).

> Este plano reutiliza a base técnica do plano 001, a fila de trabalho e o adaptador de IA do plano 002 e a base web do plano 010. Ele **muda a base** nos seguintes pontos, todos justificados na §2:
> 1. o `llm` passa a ter dois slots, o que resolve o R6 do plano 002;
> 2. o adaptador ganha fluxo estruturado e o resultado `cancelada`;
> 3. o chatbot recebe prioridade interativa e capacidade reservada, respeitando o SLA da fila 005;
> 4. o payload de `classificacao.texto_extraido` ganha `capitulo_versao_id`;
> 5. entra um serviço `embed`, com a mesma imagem do `llm`;
> 6. entra a extensão `unaccent`;
> 7. entram o limite de fila, os controles de perfil por login, o histórico individual e o acesso administrativo ao histórico global.
>
> Ele também oferece à 005 o contrato de busca semântica (§6.4).

## 1. Resumo

- **Base de conhecimento** no schema `chatbot`. Entram os trechos do texto extraído (002) de itens **oficiais**, de todas as versões, com a vigente marcada, e os trechos de diagnósticos **aprovados ou ajustados** na versão vigente. Cada trecho tem embedding (pgvector, HNSW) e `tsvector` em português sem acento.
- **Indexação incremental por eventos.** O consumidor `chatbot` consome `classificacao.texto_extraido` e o evento de diagnóstico aprovado da 006 e enfileira tarefas na fila `geral` do plano 002. Só o novo é indexado, e o histórico do outbox serve de carga inicial.
- **Embeddings:** Qwen3-Embedding-0.6B (GGUF Q8_0, 1.024 dimensões, Apache 2.0) num segundo `llama-server` (`embed`), com escolha confirmada por benchmark (T01). Plano B: multilingual-e5-small.
- **Busca híbrida.** São 30 candidatos vetoriais (cosseno) e 30 textuais (`websearch_to_tsquery`), fundidos por RRF. Um trecho só conta como "recuperado" se passar no **limiar** (§5.4). Sem trecho recuperado, a resposta é a mensagem fixa "Não encontrei base nas fontes coletadas para responder.", **sem chamar o LLM**.
- **Resposta em JSON em fluxo.** O schema `chat_resposta.v1` tem `frases[{texto, citacoes[n]}]`. A gramática limita `citacoes` aos números dos trechos enviados. O servidor lê o JSON aos poucos e envia o texto por SSE assim que chega.
- **Validação pós-resposta por código:**
  - cada frase precisa citar trecho recuperado;
  - não pode haver R$;
  - percentuais e números precisam constar dos trechos citados.
  Se falhar, a resposta exibida é **substituída** pela mensagem de "não sei" (CA007-03).
- **Recusa de cálculo por regra.** Padrões fechados detectam o pedido de cálculo. O código antepõe "O painel não calcula tributos nem estima valores no MVP." e o LLM só pode citar as regras (CA007-06).
- **Prioridade do chat e perfis.** A cada login, as permissões são carregadas do perfil autenticado:
  cada usuária pode consultar seu próprio histórico e administradoras podem consultar o histórico
  global. O perfil não altera a prioridade: perguntas do chat têm prioridade interativa.
- **Convivência com a fila de IA (R6).** O `llm` passa a ter dois slots (`--parallel 2`):
  - a fila `ia` continua **um trabalho por vez** (lock do plano 002);
  - o chat atende **uma pergunta por vez** (lock próprio), com slot dedicado para não esperar por
    trabalho em lote;
  - nunca há mais de duas gerações simultâneas;
  - a fila de perguntas do chat aceita até 5 perguntas e no máximo uma aguardando por usuária;
  - o roteamento preserva o slot do chat; a T13 valida que a fila 005 continua dentro do prazo de 1 h.
- **Histórico e auditoria.** Perguntas, trechos recuperados e respostas ficam em tabelas imutáveis
  por 5 anos. Cada usuária acessa seu próprio histórico; administradoras também acessam o histórico
  global (D007-03).

## 2. Contexto técnico

**Reusa sem mudança**

| Item | Uso na 007 |
| --- | --- |
| Python 3.12, PostgreSQL 16 + pgvector, psycopg 3 + SQL explícito, migrações numeradas, `nucleo.tornar_imutavel()` (001) | Schema `chatbot`, todas as tabelas imutáveis |
| `nucleo.evento` + `nucleo.eventos.consumir` (001/002) | Consumidor `chatbot` no processo `trabalhador` |
| `nucleo.trabalho`, `@tarefa`, fila `geral` (002) | Tarefas `chatbot.indexar_extracao` e `chatbot.indexar_diagnostico` |
| `ServicoIA`, `GuardaPrivacidade`, `nucleo.ia_artefato`, `nucleo.ia_chamada`, adaptadores `local`/`fixo`/`externo` (002) | Tarefa `chat_resposta`, prompt e schema versionados, custo de IA (RNF17/RNF21) |
| `painel.nucleo.texto` (002) | Normalização (NFC, espaços, hífen de quebra) na validação de números e no fatiamento |
| Extração por página `{paginas:[{n, texto}]}` em `nucleo.arquivo` (002) | Entrada do fatiador; página citada |
| `painel.web`, `base.html`, `exige(Permissao.USAR_CHATBOT)`, CSRF, `resposta_em_fluxo`, `estatico/fluxo.js` (010) | Rotas `/chat`, SSE, aviso de espera, `aria-live` |
| `nucleo.tempo` (São Paulo), `nucleo.logs`, `nucleo.config` | Datas `dd/mm/aaaa`, logs JSON, variáveis |

**Acrescenta**

| Item | Escolha |
| --- | --- |
| Pacote | `painel/chatbot/{indice (fatiador, tarefas, consumidor), busca (híbrida, limiar), resposta (intencao, prompt, leitor_json, validacao, persistencia), web (rotas, templates)}` |
| Embeddings | `painel/nucleo/ia/embeddings.py`: `AdaptadorEmbeddings` (`local` → `POST /v1/embeddings` do serviço `embed`; `fixo` determinístico para testes) |
| Serviço | `embed`: mesma imagem do `llama-server` (digest fixado no 002), `--embeddings --pooling last`, GGUF fixado por SHA-256 |
| Busca textual | Configuração `painel_pt` (portuguese + `unaccent`), coluna gerada `tsv`, índice GIN |
| Recursos de IA | `recursos_ia/prompts/chat_resposta/v1.txt`, `recursos_ia/schemas/chat_resposta/v1.json` |
| Configuração | `config/chatbot.yaml` (fatiador, busca, limiar, padrões de cálculo, mensagens fixas, concorrência) + tarefa `chat_resposta` em `config/ia.yaml` |

**Mudanças na base (justificadas)**

| Mudança | Por quê |
| --- | --- |
| `llm` sobe com `--parallel 2` e `--ctx-size 16384` (8.192 por slot, como hoje) | Um slot reservado ao chat impede espera atrás de trabalho em lote; o outro atende a fila 005. Custo: cerca de 1,2 GB a mais de cache KV (dentro da D002-16); priorizar qualidade; MVP só em CPU, com a GPU preparada só por configuração e sem prioridade agora (D007-19); otimização de latência fica para etapa posterior |
| `AdaptadorLLM.gerar_estruturado_stream(PedidoEstruturado) -> Iterator[str]` e `ServicoIA.executar_fluxo(...)` | O chat precisa de JSON validado (P2) **e** de fluxo (P6). A interface do 002 só tem `gerar_texto_stream` sem schema. É extensão compatível, porque `gerar_estruturado` não muda |
| `ia_chamada.resultado` aceita `cancelada` | Cancelamento de pergunta na fila remove-a imediatamente; cancelamento durante geração interrompe o fluxo e registra a chamada como cancelada |
| Slot interativo reservado ao chat e política de prioridade do agendador | Evita que perguntas esperem atrás de trabalhos em lote; a fila 005 mantém seu limite de 1 h em capacidade independente, validada na T13 |
| Payload de `classificacao.texto_extraido` ganha `capitulo_versao_id` (NULL) | Itens `alteracao_capitulo` precisam citar o capítulo e a versão do documento; campo novo opcional, sem `versao_esquema` nova |
| Extensão `unaccent` (contrib, já na imagem `pgvector/pgvector:pg16`) | Busca textual que ignora acento ("vigencia" = "vigência") |
| Serviço `embed` no Compose | O modelo de embeddings é outro GGUF; o `llama-server` carrega um modelo por processo (ADR-81) |

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | Só entram no índice trechos de itens com `coleta.item.papel = 'oficial'` e diagnósticos aprovados vigentes fundamentados exclusivamente em itens oficiais (verificado na indexação). A visão `chatbot.trecho_buscavel` repete o filtro na consulta. Manchetes e proposições complementares ficam fora desta entrega (D007-02). |
| P2 A IA interpreta, não calcula | A saída é JSON pelo schema `chat_resposta.v1`, validado por pydantic; nada é "consertado". A recusa de cálculo é decidida **por código** (padrões fechados), e a mensagem fixa é inserida por código. A validação pós-resposta recusa R$ e números ausentes dos trechos citados. O limiar e o "não sei" são regra, não LLM. Prompt, schema, modelos de LLM e de embeddings e a versão do fatiador ficam registrados em cada resposta. |
| P3 Humano no circuito | Diagnóstico só entra no índice depois do evento de aprovação da 006 e só é buscável enquanto for o aprovado vigente (CA007-05). O chat não executa ações (spec §7). |
| P4 Privacidade | Tabelas de referência nunca entram no índice. A `GuardaPrivacidade` mascara CPF, CNPJ e nomes de clientes e fornecedores (reconhecidos por consulta local à lista das tabelas de referência, trocados por "[cliente do setor público/privado]" ou "[fornecedor]"; D007-18) antes de qualquer chamada e grava apenas a versão mascarada (D007-08). CNPJ, CPF e nomes pessoais presentes em trechos são mascarados no prompt e na exibição. Sobre clientes, só pode ser informado se pertencem ao setor público ou privado. O adaptador externo segue desligado (D005-02). O histórico individual é restrito à própria usuária; administradoras podem consultar o global. |
| P5 Falhar alto | `embed` ou `llm` fora → mensagem clara na tela ("O assistente está indisponível no momento"), log ERROR e `ia.indisponivel` com `adaptador = embed` (publicado pelo `trabalhador`). Indexação que falha de vez → evento `chatbot.indexacao_falhou`. A tela do chat mostra a cobertura do índice ("1.238 de 1.240 documentos indexados"), sem silêncio sobre a base incompleta. |
| P6 Qualidade primeiro | A qualidade da resposta e das citações tem prioridade. O MVP roda só em CPU; a GPU fica preparada só por configuração, sem mudar o desenho e sem prioridade agora (D007-19). Manter indexação em fila assíncrona, streaming com aviso de espera, k pequeno (6 trechos) e prefixo do prompt em cache. Latência será medida como referência e otimizada em fase posterior, sem SLA de geração no MVP. O SLA de 1 h da fila 005 permanece obrigatório. |
| P7 Rastreabilidade | Cada citação liga trecho → item → `documento_versao` (hash, data de captura) → fonte e página. Cada resposta grava trechos recuperados, pontuações, citações e versões. Tudo imutável. |
| P8 Simplicidade | Vetores e texto no mesmo PostgreSQL; sem serviço de busca externo; fila do plano 002; mesma imagem do `llama-server` para `embed`; leitor de JSON incremental com a stdlib. Dependências novas: só o artefato GGUF e a extensão contrib (§9). |
| P9 pt-BR | Prompt, mensagens fixas, eventos e tela em pt-BR; datas `dd/mm/aaaa` em São Paulo; `tsvector` em português. |
| P10 Cada informação a quem age | `chatbot.indexacao_falhou` e `ia.indisponivel` são operacionais, com payload fechado e sem texto de norma nem pergunta. O conteúdo do chat não gera alerta. |

## 4. Arquitetura

```mermaid
flowchart LR
  subgraph VM["VM on-prem (Nutanix) - Docker Compose"]
    subgraph TRB["processo trabalhador (002)"]
      CONS["Consumidor 'chatbot'"]
      FG["Fila geral: indexar_extracao, indexar_diagnostico"]
      FIA["Fila ia: 1 por vez; slot de lote"]
    end
    subgraph WEB["processo web (010)"]
      ROT["/chat: POST pergunta, GET fluxo (SSE)"]
      INT["Intenção de cálculo + GuardaPrivacidade"]
      BUS["Busca híbrida + limiar"]
      RES["Prompt numerado, leitor JSON incremental, validação pós-resposta"]
      LCK["Lock do chat: 1 pergunta por vez"]
    end
    EMB["serviço embed: llama-server --embeddings (Qwen3-Embedding-0.6B)"]
    LLM["serviço llm: llama-server --parallel 2"]
    DB[("PostgreSQL: chatbot (trechos, vetores HNSW, tsvector), coleta, classificacao, diagnóstico/revisão")]
    CONS -- "texto_extraido, diagnóstico aprovado" --> FG
    FG -- "trechos" --> EMB
    FG --> DB
    ROT --> INT --> BUS
    BUS -- "embedding da pergunta" --> EMB
    BUS --> DB
    BUS -- "sem trecho acima do limiar: não sei, sem LLM" --> ROT
    BUS --> RES --> LCK
    LCK -- "slot do chat" --> LLM
    FIA -- "slot da fila" --> LLM
    RES --> DB
  end
  U["Navegador"] -- "HTTPS, CSRF, SSE" --> ROT
  ROT -- "citação: /itens/id (008)" --> U
```

**Fluxo de uma pergunta**

1. `POST /chat/perguntas` (CSRF, `exige(USAR_CHATBOT)`): obtém o perfil da sessão autenticada no servidor, mascara nomes identificáveis, CPF e CNPJ antes de qualquer persistência, valida o tamanho (≤ 1.000 caracteres) e grava somente o texto mascarado em `chatbot.pergunta`. Com JS, responde `202` com o id; sem JS, renderiza a resposta completa ao fim (melhoria progressiva).
2. `GET /chat/perguntas/{id}/fluxo` (SSE, mesma sessão; senão 404). O servidor envia logo o aviso de espera; não há meta de latência da geração no MVP.
3. A interface avisa quando a pergunta foi mascarada. A busca, o prompt, a resposta e o histórico nunca recebem o identificador original. Para perguntas relacionadas a clientes, a resposta pode informar apenas se pertencem ao setor público ou privado.
4. Intenção de cálculo ou de consulta CST/cClassTrib por padrões (`config/chatbot.yaml`) → `pedido_calculo` ou resposta fixa de limitação com o link oficial SVRS, sem busca no índice ou chamada ao LLM para tabelas SVRS.
5. Embedding da pergunta (com a instrução de consulta do modelo) → busca híbrida → limiar. Assim que a busca termina, envia `documentos` com os documentos encontrados (ou lista vazia), antes de qualquer chamada ao LLM. Nada recuperado → `final` com a mensagem fixa (com o prefixo de cálculo, se houver), resultado `sem_base_limiar`, **0 chamadas ao LLM**.
6. Lock do chat (§8, ADR-86). Uma pergunta já em geração e até 5 aguardando; cada usuária pode ter no máximo uma aguardando. Acima do limite ou em duplicidade, recusa com aviso para tentar mais tarde; as demais recebem `posicao`.
7. Prompt com até 6 trechos numerados [1]…[6] → `ServicoIA.executar_fluxo("chat_resposta", …)` com o schema especializado (citações ∈ 1..k).
8. O leitor JSON incremental emite `parcial` (texto da frase em curso) e `frase` (frase completa com citações), ambos marcados como "em verificação".
9. Fim da geração → validação pós-resposta (§7.4) → `final` com o HTML renderizado no servidor: resposta validada com as citações ligadas, **ou** a mensagem de substituição. Grava `resposta`, `recuperado` e `ia_chamada` numa transação.
10. `DELETE /chat/perguntas/{id}` cancela a pergunta da sessão dona. Se estiver aguardando, remove-a imediatamente e recalcula as posições; se a geração começou, interrompe o fluxo do `llm` imediatamente. Em ambos os casos registra `cancelada` na resposta e em `ia_chamada`. Desconexão do navegador também cancela a geração.

## 5. Modelo de dados

Schema `chatbot`, migração `NNNN_chatbot.sql` (número global atribuído no commit). Todas as tabelas são imutáveis (`nucleo.tornar_imutavel`). Todo `*_em` é `timestamptz` UTC.

### 5.1 Busca textual

```sql
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE TEXT SEARCH CONFIGURATION chatbot.painel_pt (COPY = pg_catalog.portuguese);
ALTER TEXT SEARCH CONFIGURATION chatbot.painel_pt
  ALTER MAPPING FOR hword, hword_part, word WITH unaccent, portuguese_stem;
```

### 5.2 Tabelas

| Tabela | Conteúdo / chaves |
| --- | --- |
| `geracao` | `id`, `modelo_embedding`, `modelo_sha256`, `dimensao`, `fatiador_versao`, `instrucao_consulta`, `criado_em`. UNIQUE (`modelo_sha256`, `fatiador_versao`). A geração ativa é a que casa com a configuração vigente, criada na subida se não existir. |
| `trecho` | `id` bigserial, `origem` (`norma`/`diagnostico`), `item_id`, `extracao_id` NULL, `documento_versao_id` NULL, `capitulo_versao_id` NULL, `diagnostico_versao_id` NULL, `pagina` NULL, `ordem`, `rotulo` NULL (ex.: "Art. 12", "Capítulo V"), `texto`, `texto_sha256`, `tokens_aprox`, `fatiador_versao`, `tsv tsvector GENERATED ALWAYS AS (to_tsvector('chatbot.painel_pt', texto)) STORED`, `criado_em`. CHECK: `norma` exige `extracao_id`; `diagnostico` exige `diagnostico_versao_id`. UNIQUE (`extracao_id`, `fatiador_versao`, `ordem`) e (`diagnostico_versao_id`, `fatiador_versao`, `ordem`). |
| `vetor` | PK (`trecho_id`, `geracao_id`), `embedding vector(1024)` (dimensão fixada pela T01), `criado_em`. |
| `indexacao` | `id`, `origem`, `extracao_id` NULL, `diagnostico_versao_id` NULL, `geracao_id`, `fatiador_versao`, `resultado` (`sucesso`/`ignorado`/`falha`), `motivo` (`complementar`/`sem_texto`/`nao_aprovado`/`fundamento_nao_oficial`/`erro_embed`/…), `trechos`, `duracao_ms`, `trabalho_id`, `criado_em`. Índice único parcial `WHERE resultado = 'sucesso'` por (`extracao_id`, `geracao_id`) e por (`diagnostico_versao_id`, `geracao_id`): idempotência. |
| `pergunta` | `id` uuid, `sessao_id`, `ator`, `ator_id`, `perfil` (obtido no servidor), `texto` (sempre mascarado antes de persistir), `criado_em`. |
| `resposta` | `pergunta_id` PK, `resultado` (`respondida`/`sem_base_limiar`/`sem_base_modelo`/`substituida_citacao`/`substituida_calculo`/`ocupado`/`cancelada`/`erro`), `pedido_calculo`, `texto_exibido`, `frases` jsonb (validadas, com citações), `motivo_substituicao` NULL, `ia_chamada_id` NULL, `geracao_id`, `prompt_versao`, `schema_versao`, `modelo`, `config_sha256` (`chatbot.yaml`), `espera_ms`, `primeira_frase_ms`, `total_ms`, `criado_em`. |
| `recuperado` | PK (`pergunta_id`, `posicao`), `trecho_id`, `similaridade`, `rank_vetor` NULL, `rank_texto` NULL, `rrf`, `acima_limiar` bool, `numero_no_prompt` NULL, `citado` bool. Gravado junto com a `resposta`. |

**Índices**

```sql
CREATE INDEX vetor_hnsw ON chatbot.vetor USING hnsw (embedding vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);
CREATE INDEX trecho_tsv  ON chatbot.trecho USING gin (tsv);
CREATE INDEX trecho_item ON chatbot.trecho (item_id);
-- na consulta: SET LOCAL hnsw.ef_search = 100; SET LOCAL hnsw.iterative_scan = relaxed_order;
```

### 5.3 Visões

- `chatbot.trecho_buscavel`: une dois conjuntos.
  - Trechos `norma` de itens `papel = 'oficial'`, com `vigente` (a `documento_versao` é a última do documento), `fonte_nome`, `titulo`, `sha256`, `capturado_em` e `url`.
  - Trechos `diagnostico` cuja `diagnostico_versao_id` é a **aprovada vigente** pela visão-contrato da 006 (§6.2), e cujos fundamentos são exclusivamente itens oficiais, com `aprovado_por_nome` e `aprovado_em`.
  Nada fora dessas duas condições é buscável, ainda que exista na tabela.
- `chatbot.cobertura`: extrações oficiais com sucesso × indexadas na geração ativa; diagnósticos aprovados vigentes com fundamentos oficiais × indexados. Alimenta o aviso de cobertura na tela.
- `chatbot.metrica`: por dia, perguntas por `resultado`, p50/p95 de `primeira_frase_ms` e `total_ms`, taxa de "não sei" e tokens (via `ia_chamada`).

### 5.4 Busca híbrida e limiar (contrato de consulta)

```sql
WITH qv AS (            -- vizinhos pelo índice HNSW, sem filtro
  SELECT trecho_id, embedding <=> %(q)s::vector AS dist
    FROM chatbot.vetor WHERE geracao_id = %(g)s
   ORDER BY embedding <=> %(q)s::vector LIMIT 60),
v AS (SELECT b.id, row_number() OVER (ORDER BY qv.dist) AS r
        FROM qv JOIN chatbot.trecho_buscavel b ON b.id = qv.trecho_id LIMIT 30),
l AS (SELECT b.id, row_number() OVER (ORDER BY ts_rank_cd(b.tsv, q) DESC) AS r,
             numnode(q) > 0 AND b.tsv @@ q AS todos_termos
        FROM chatbot.trecho_buscavel b, websearch_to_tsquery('chatbot.painel_pt', %(texto)s) q
       WHERE b.tsv @@ q ORDER BY ts_rank_cd(b.tsv, q) DESC LIMIT 30)
SELECT id, coalesce(1.0/(60+v.r),0) + coalesce(1.0/(60+l.r),0) AS rrf, v.r, l.r, l.todos_termos
  FROM v FULL JOIN l USING (id) ORDER BY rrf DESC LIMIT 30;
-- a similaridade de cosseno de cada candidato é calculada em seguida (30 linhas)
```

- **Recuperado** = `similaridade ≥ limiar_semantico` **ou** (`todos_termos` e `similaridade ≥ limiar_piso`). Os valores iniciais `0,55` e `0,35` são **provisórios** e calibrados pela T13 no conjunto ouro.
- Ordenação final pelo RRF.
- Deduplicação: trechos com o mesmo `texto_sha256` ficam só na versão **vigente**, com a nota "também nas versões anteriores".
- Trechos que existem só em versão não vigente (alterados ou removidos pela nova) e trechos de norma revogada totalmente ficam fora de `trecho_buscavel` (D007-21).
- No máximo 3 trechos por documento e `k_prompt = 6`.

## 6. Contratos com outras features

### 6.1 Eventos consumidos (consumidor `chatbot`, no processo `trabalhador`)

| Evento | Ação |
| --- | --- |
| `classificacao.texto_extraido` (002) | `papel = 'oficial'` → `chatbot.indexar_extracao` (fila `geral`, prioridade 50; 95 com `linha_de_base`). Complementar → `indexacao` com `ignorado/complementar` (CA007-04) |
| Diagnóstico aprovado (006; definido no plano 006 como `revisao.decidida`, filtrando `decisao` = aprovado ou ajustado, payload `diagnostico_id`, `diagnostico_versao_id`, `item_id`, `estado` `aprovado`/`ajustado`, `decidido_por`, `decidido_em`) | `chatbot.indexar_diagnostico` (prioridade 40), apenas se os fundamentos apontarem exclusivamente para itens oficiais; caso contrário registra `ignorado/fundamento_nao_oficial` |
| `classificacao.extracao_falhou` | Não consumido; o item sem texto aparece como não coberto em `chatbot.cobertura` |

O consumo começa do início do outbox: os eventos anteriores à implantação viram a carga inicial, sem script à parte. Uma nova versão de documento gera uma nova extração e novos trechos; os trechos antigos continuam e perdem a marca `vigente`.

### 6.2 Contrato exigido da 005/006 (o plano 006 fixa os nomes)

| Contrato | Colunas mínimas |
| --- | --- |
| Visão do diagnóstico aprovado vigente (no plano 006: `revisao.diagnostico_situacao`, filtrada por estado aprovado ou ajustado) | `item_id`, `diagnostico_id`, `diagnostico_versao_id`, `estado`, `efeito`, `pendencias_avaliacao`, `como_afeta`, `o_que_fazer`, `fundamento`, `decidido_por_id`, `decidido_em`; os fundamentos devem referenciar somente itens oficiais |
| Evento de aprovação | Ver §6.1; publicado na transação da decisão |

Enquanto a 006 não existe, os testes usam um stub em `tests/apoio/contratos_007.sql`.

### 6.3 Eventos publicados

| Evento | Categoria | Payload | Consumidor |
| --- | --- | --- | --- |
| `chatbot.indexacao_falhou` | operacional | `origem`, `item_id`, `extracao_id` ou `diagnostico_versao_id`, `motivo`, `tentativas` (sem texto) | 009 (equipe ClearAI e fiscal, como falha de infraestrutura de processamento) |
| `ia.indisponivel` / `ia.normalizada` (esquema do 002) | operacional | `adaptador = embed` | 009 |

Perguntas e respostas **não** geram evento.

### 6.4 Contrato oferecido à 005 (itens relacionados, spec 005 §5.2)

```python
def buscar_trechos(cur, consulta: str, *, origens: set[Literal["norma", "diagnostico"]] = {"norma", "diagnostico"},
                   k: int = 6, excluir_item: UUID | None = None) -> list[TrechoRecuperado]: ...
# TrechoRecuperado: trecho_id, item_id, documento_versao_id | diagnostico_versao_id, pagina, rotulo, texto, similaridade, vigente
```

Só fontes oficiais e diagnósticos aprovados vigentes fundamentados exclusivamente nelas, pelo mesmo
`trecho_buscavel`. A 005 deve solicitar ambas as origens para cumprir o RF33 e citar os diagnósticos
recuperados no novo parecer; a 007 fornece o contrato, não transfere a responsabilidade do RF33.

### 6.5 Web (010) e página do item (008)

| Rota | Permissão | Observação |
| --- | --- | --- |
| `GET /chat` | `USAR_CHATBOT` | Formulário, conversa corrente, histórico da própria usuária e aviso de cobertura |
| `POST /chat/perguntas` | `USAR_CHATBOT` + CSRF | Cria a pergunta |
| `GET /chat/perguntas/{id}/fluxo` | `USAR_CHATBOT` | SSE por `resposta_em_fluxo`; só a sessão dona; se já respondida, envia `final` armazenado (idempotente) |
| `DELETE /chat/perguntas/{id}` | `USAR_CHATBOT` + CSRF | Cancela pergunta aguardando ou geração da sessão dona; operação idempotente |
| `GET /chat/historico` | `USAR_CHATBOT`; escopo global adicional `VER_AUDITORIA` | Usuária consulta somente o próprio histórico; administradora pode consultar globalmente |

**Eventos SSE:** `aguarde`, `documentos` {`itens` com fonte, título, data e link}, `posicao`, `parcial` {`frase`, `delta`}, `frase` {`n`, `texto`, `citacoes`}, `final` {`resultado`, `html`}, `erro` {`mensagem`}. `documentos` é emitido logo após a busca, inclusive quando vazio, e antes da chamada ao LLM. O `fluxo.js` (010) já trata o aviso e o `aria-live`; a 007 acrescenta a apresentação antecipada dos documentos e a troca do rascunho pelo `final`.

Todas as rotas revalidam no servidor o perfil/permissão da sessão autenticada; não aceitam perfil informado pelo navegador como autorização. A permissão `USAR_CHATBOT` é comum a `leitura` e administradoras; usuárias só acessam registros cujo `ator_id` corresponde à própria sessão. Administradoras com `VER_AUDITORIA` podem consultar o histórico global.

**Citações:**
- Cada `[n]` liga para `/itens/{item_id}?versao={documento_versao_id}#pagina-{p}` (página do item, plano 008).
- O bloco da citação mostra, já no chat, a fonte, o ato, a versão (hash curto), a data de captura `dd/mm/aaaa hh:mm` e o trecho em `<blockquote class="trecho-fonte">` (marcação do CA008-11).
- Diagnóstico aparece com o rótulo, gerado por código, "Diagnóstico aprovado por <nome> em <dd/mm/aaaa>" e liga para o diagnóstico (006).

## 7. Configuração, prompts e schemas

### 7.1 Variáveis de ambiente (prefixo `PAINEL_`)

| Variável | Uso | Ausente |
| --- | --- | --- |
| `EMBED_ADAPTADOR` | `local` (padrão) / `fixo` | `local` |
| `EMBED_URL` | `http://embed:8080` | `web` e `trabalhador` não sobem com `local` |
| `EMBED_MODELO_ARQUIVO`, `EMBED_MODELO_SHA256` | GGUF no volume `modelos` (somente leitura), conferido na subida | não sobe |
| `LLM_URL` (002) | Agora também usada pelo processo `web` | — |

### 7.2 `config/chatbot.yaml` (versionado; o SHA-256 vai para `resposta.config_sha256`)

```yaml
versao_formato: 1
fatiador: { versao: 1, alvo_tokens: 320, maximo_tokens: 480, sobreposicao_tokens: 48,
            cortes: ['^Art\. ?\d+', '^CAPÍTULO ', '^Seção ', '^§ ?\d+'] }
busca: { k_vetor: 30, k_texto: 30, rrf_k: 60, k_prompt: 6, max_por_documento: 3,
         limiar_semantico: 0.55, limiar_piso: 0.35 }        # provisórios; calibrados na T13
concorrencia: { max_perguntas_fila: 5, max_por_usuaria: 1,
                chat_slot_reservado: true }
pergunta: { max_caracteres: 1000 }
pedido_calculo:                                             # casamento sem acento e sem caixa
  - 'quanto (vou|vamos|devo|devemos|a clear(it)? vai) pagar'
  - '\bcalcul(e|ar|o|a)\b'
  - 'r\$'
  - 'qual (o|a) valor'
  - 'quanto (fica|custa|d[aá])'
mensagens:
  sem_base: "Não encontrei base nas fontes coletadas para responder."
  calculo: "O painel não calcula tributos nem estima valores no MVP."
  ocupado: "O assistente está atendendo outra pergunta. Tente novamente em instantes."
  indisponivel: "O assistente está indisponível no momento. A equipe responsável foi avisada."
  privacidade: "Nomes, CPF e CNPJ identificáveis são mascarados. Sobre clientes, só é informado se pertencem ao setor público ou privado."
```

`config/ia.yaml` ganha a tarefa:

```yaml
  chat_resposta:
    prompt: { nome: chat_resposta, versao: 1 }
    schema: { nome: chat_resposta, versao: 1 }
    max_tokens_entrada: 2600
    max_tokens_saida: 700
    timeout_s: 180
    temperatura: 0.0
    fila: nenhuma          # interativo; não passa por nucleo.trabalho
```

**Compose:**
- `llm`: `--parallel 2 --ctx-size 16384`.
- `embed`: mesma imagem do `llama-server` com `--embeddings --pooling last --ctx-size 8192 --parallel 2 --threads 4`, `-m` com o GGUF do volume. O número de threads é ajustado na T01.

### 7.3 Prompt `chat_resposta` v1 (resumo; o texto fica no arquivo)

```
Você é o assistente do Painel Tributário da ClearIT. Responda em português do Brasil.
Regras:
1. Use SOMENTE os trechos numerados abaixo. Não use conhecimento próprio.
2. Cada frase deve citar, pelo número, ao menos um trecho que a sustente.
3. Se os trechos não bastarem, responda com tipo "sem_base" e nenhuma frase.
4. Nunca calcule tributo, alíquota, base de cálculo ou valor em R$, nem estime valores.
5. Trechos marcados "Diagnóstico aprovado" são análises internas do time fiscal, não normas: diga isso ao usá-los.
6. Use só informação em vigor; nunca cite trecho marcado como não vigente (D007-21).
$instrucao_calculo
Trechos:
$trechos        # "[n] <fonte> · <ato> · versão vigente · capturado em dd/mm/aaaa · p. X\n<texto>"
Pergunta: $pergunta
```

- Regras fixas no início, para o cache de prefixo do slot do chat.
- `$instrucao_calculo` só é preenchida quando `pedido_calculo`: "A pergunta pede cálculo. Não calcule; apenas indique as regras aplicáveis presentes nos trechos."
- Nomes pessoais, CNPJ e CPF nos trechos são mascarados no prompt e na exibição (`[NOME]`, `[CNPJ]`,
  `[CPF]`). Para perguntas relacionadas a clientes, a resposta só pode informar o setor público/privado.

### 7.4 Schema `chat_resposta.v1` e validação pós-resposta

```json
{ "type": "object", "additionalProperties": false, "required": ["tipo", "frases"],
  "properties": {
    "tipo":   { "enum": ["resposta", "sem_base"] },
    "frases": { "type": "array", "maxItems": 12, "items": {
      "type": "object", "additionalProperties": false, "required": ["texto", "citacoes"],
      "properties": {
        "texto":    { "type": "string", "minLength": 1, "maxLength": 600 },
        "citacoes": { "type": "array", "minItems": 1, "maxItems": 4,
                      "items": { "enum": "[1..k] — especializado a cada pergunta" } } } } } } }
```

| Verificação (código, nesta ordem) | Se falhar |
| --- | --- |
| Pydantic `extra="forbid"`, tipos estritos (o `fixo` e o `externo` não têm gramática) | `sem_base_modelo` → mensagem `sem_base` |
| `tipo = sem_base` | Mensagem `sem_base` (o texto do LLM é ignorado) |
| `tipo = resposta` com 0 frases, ou frase sem citação | `substituida_citacao` → `sem_base` |
| Citação fora de 1..k (CA007-03) | `substituida_citacao` → `sem_base` |
| "R$", "reais" junto de número ou padrão monetário no `texto` | `substituida_calculo` → `calculo` + `sem_base` |
| Percentual (`\d+(,\d+)?\s?%`) ou número com separador de milhar ou decimal que não consta, normalizado, dos trechos citados **por aquela frase** | `substituida_calculo` → `calculo` + `sem_base` |

- Com `pedido_calculo`, o código antepõe a mensagem `calculo` à resposta validada (CA007-06).
- Sem nova tentativa: o uso é interativo.
- O rótulo "Diagnóstico aprovado por…" é sempre inserido por código.

## 8. Decisões técnicas (ADRs curtos)

**ADR-80 Modelo de embeddings: Qwen3-Embedding-0.6B (Q8_0, 1.024 dimensões), confirmado por benchmark.**
- Contexto: texto jurídico em pt-BR, prioridade de qualidade, licença permissiva, coerência com o ADR-16 (família Qwen3). Roda só em CPU no MVP; a GPU fica preparada por configuração (D007-19); otimização de latência fica para etapa posterior.
- Decisão: Qwen3-Embedding-0.6B. Motivos:
  - multilíngue forte;
  - contexto de 32 mil tokens, que evita truncar trechos;
  - GGUF oficial;
  - Apache 2.0;
  - instrução de consulta ("Instruct: Dada uma pergunta sobre a reforma tributária, recupere trechos de normas que a respondam\nQuery: …").
  A T01 prioriza recall@6 e qualidade da recuperação no conjunto ouro; tokens/s e RAM são registrados como referência, não critério de escolha prioritário.
- Alternativas:
  - multilingual-e5-small (118 M, 384 dimensões, MIT, limite de 512 tokens): alternativa se a qualidade de recuperação for equivalente ou superior; a velocidade não é o critério primário nesta etapa;
  - bge-m3 (568 M, 1.024 dimensões, MIT): qualidade parecida e custo maior;
  - EmbeddingGemma (licença com restrições, como no ADR-16);
  - APIs externas (P4/D005-02).
- Consequência: a dimensão fica fixada na migração depois da T01. Trocar de modelo = nova `geracao` e reindexação completa (com o fatiador, horas na madrugada).

**ADR-81 Embeddings num segundo `llama-server` (`embed`).**
- Decisão: serviço próprio, com a imagem do `llm` fixada por digest e `--embeddings --pooling last`. É chamado por httpx pelo `trabalhador` (indexação) e pelo `web` (pergunta).
- Alternativas:
  - o mesmo `llama-server` do LLM (carrega um modelo por processo);
  - em processo, com sentence-transformers (PyTorch, imagem de vários GB);
  - fastembed/ONNX (dependência nova e modelos baixados em tempo de execução).
- Consequência: cerca de 0,8 GB de RAM; um serviço a mais, sem imagem nova; o vigia confere `/health` como no `llm`.

**ADR-82 Fatiamento por estrutura jurídica dentro da página.**
- Decisão:
  - corte preferencial em "Art.", "§", "CAPÍTULO" e "Seção"; senão, em parágrafo;
  - alvo de cerca de 320 tokens, máximo de 480, sobreposição de 48;
  - o trecho não atravessa página, para citar a página exata;
  - `rotulo` com o artigo ou capítulo;
  - diagnóstico vira texto renderizado (efeito, pendências, como afeta, o que fazer, fundamento) em 1 a 3 trechos.
  - A contagem de tokens é aproximada por caracteres (fator calibrado na T01 com `/tokenize`).
- Alternativa: janelas fixas de N tokens (cortam artigos ao meio e pioram a citação).
- Consequência: `fatiador_versao` em cada trecho; mudar a regra exige nova geração.

**ADR-83 pgvector HNSW + `tsvector` português + RRF.**
- Decisão:
  - HNSW (`m = 16`, `ef_construction = 64`, `ef_search = 100`, varredura iterativa relaxada);
  - GIN sobre `tsv` com `unaccent`;
  - fusão por RRF (k = 60);
  - filtros pela visão `trecho_buscavel` depois do índice.
- Alternativas:
  - IVFFlat (exige treinar as listas com dados existentes e degrada com inserção incremental em tabela que começa vazia);
  - só vetorial (perde termos exatos como "cClassTrib", "NT 2025.002" e "art. 138");
  - soma ponderada de pontuações (escalas incomparáveis).
- Consequência: até cerca de 100 mil trechos em 5 anos (cerca de 400 MB de vetores) sem ajuste; o HNSW aceita inserção incremental (CA007-08).

**ADR-84 Limiar por regra e "não sei" sem LLM.**
- Decisão: o critério de "recuperado" é o da §5.4. O RRF ordena, mas não decide. Sem recuperado → mensagem fixa, 0 chamadas ao LLM. Os limiares ficam em configuração com hash registrado e são calibrados no conjunto ouro (T13), minimizando resposta com base errada antes de minimizar "não sei" indevido.
- Alternativa: deixar o LLM decidir sempre (gasta CPU e abre espaço para invenção).

**ADR-85 Saída JSON em fluxo com validação pós-resposta.**
- Contexto: a P2 exige JSON validado; a P6 e o CA007-07 exigem texto em partes.
- Decisão:
  - schema `chat_resposta.v1` imposto por gramática, com `citacoes` especializado para 1..k;
  - leitor incremental da stdlib (contador de chaves e aspas + `json.JSONDecoder.raw_decode` por frase), que emite `parcial` e `frase` como **rascunho em verificação**;
  - no fim, validação completa e `final` substitui o rascunho pelo HTML validado ou pela mensagem de "não sei".
- Alternativas:
  - texto livre com `[n]` por regex (viola a P2);
  - guardar tudo e mostrar só no fim (viola o CA007-07);
  - validar e liberar frase a frase (uma frase inválida depois exigiria retratar as anteriores do mesmo jeito).
- Consequência: em casos raros, a usuária vê o rascunho ser substituído. A tela explica ("A resposta não passou na verificação de fontes"). Com o adaptador `local`, citação inválida é impossível pela gramática.

**ADR-86 Prioridade do chatbot e convivência com a fila de IA (D007-09).**
- Decisão:
  - `llm` com `--parallel 2`, com um slot reservado às perguntas interativas do chatbot e o
    segundo para a fila de processamento 005;
  - o chat usa lock próprio e atende uma pergunta por vez; fila máxima de 5 e uma pergunta
    aguardando por usuária;
  - a fila do chatbot tem prioridade interativa; a fila 005 mantém seu limite de 1 h usando o
    slot de processamento separado;
  - autenticação carrega o perfil no login. Toda rota verifica as permissões no servidor:
    `leitura` e administradoras podem usar o chat; cada usuária consulta o próprio histórico e
    apenas administradoras consultam o histórico global. O perfil é persistido como contexto da
    pergunta, não confiado a um campo enviado pelo navegador;
  - pergunta cancelada enquanto aguarda é removida imediatamente e as posições são recalculadas;
    durante geração, o fluxo é interrompido e o resultado fica `cancelada`.
- Alternativas:
  - compartilhar o mesmo slot entre chat e lote, fazendo a pergunta esperar pelo trabalho em curso;
  - usar a fila geral com prioridade numérica, sem reserva de capacidade;
  - permitir que perfil `leitura` consulte o histórico global.
- Consequência:
  - T09/T10 validam reserva de slot, limites, permissões e cancelamento;
  - T13 avalia a qualidade no hardware-alvo e registra latência como referência, sem meta de geração
    como bloqueio do MVP; o SLA de 1 h da 005 continua sendo verificado sob carga concorrente.

**ADR-87 Recusa de cálculo decidida por código.**
- Decisão: padrões fechados em configuração marcam `pedido_calculo`. O código antepõe a mensagem fixa e injeta a instrução no prompt. A validação recusa valores monetários e números ausentes dos trechos.
- Alternativa: pedir ao LLM que perceba e recuse (P2: regra por código).
- Consequência: pedido de cálculo escrito de forma não prevista ainda passa pela validação de saída, que barra qualquer valor gerado.

**ADR-88 Perguntas e respostas em tabelas imutáveis (D007-03).**
- Decisão: `pergunta`, `resposta` e `recuperado` imutáveis, com retenção de 5 anos. O histórico
  individual fica disponível à própria usuária em `/chat/historico`; administradoras com
  `VER_AUDITORIA` também podem consultar o histórico global.
  Não há linha em `nucleo.auditoria`, porque perguntar não altera dado; a trilha é a própria tabela.
- Alternativas: só memória do navegador (sem auditoria; e a `ia_chamada` do 002 já grava o prompt com a pergunta); permitir que qualquer perfil consulte o histórico global.
- Consequência: se a D007-03 pedir prazo curto ou "não guardar", é preciso exceção na `ia_chamada` (não gravar a entrada da tarefa `chat_resposta`) e um procedimento de expurgo com papel próprio (ADR-07 do 001).

**ADR-89 Cada pergunta é independente (suposição da D007-05).**
- Decisão: o histórico é exibido, mas não vai ao prompt.
- Alternativa: conversa com contexto (prompt maior em CPU, citações de rodadas anteriores difíceis de validar).
- Consequência: a usuária reformula a pergunta completa; para mudar, basta acrescentar o resumo da pergunta anterior à consulta (v2 do prompt).

## 9. Dependências

| Dependência | Justificativa (1 linha) | Alternativa descartada |
| --- | --- | --- |
| Qwen3-Embedding-0.6B GGUF Q8_0 (artefato, Apache 2.0) | Embeddings multilíngues pequenos em CPU, com GGUF oficial | multilingual-e5-small (plano B), bge-m3, EmbeddingGemma (ADR-80) |
| Serviço `embed` (imagem do `llama-server` já fixada no 002) | Executa o modelo de embeddings sem imagem nova | sentence-transformers/PyTorch, fastembed/ONNX (ADR-81) |
| Extensão `unaccent` (contrib do PostgreSQL) | Busca textual sem acento | Normalizar no Python e gravar coluna extra (duplica lógica) |

Sem dependência nova para:
- leitura de JSON em fluxo (stdlib `json`);
- vetores no psycopg (literal `'[…]'::vector`; o pacote `pgvector` é dispensável);
- SSE (010);
- cliente HTTP (httpx);
- templates (Jinja2).

## 10. Estratégia de testes

Base dos planos 001, 002 e 010, mais:
- `AdaptadorEmbeddings` `fixo`: vetor determinístico por *hashing* de lemas, que dá similaridade lexical estável;
- servidor falso do `llama-server` com fluxo token a token, atraso configurável e registro de requisições simultâneas por origem;
- stub da visão e do evento da 006.

**Nenhum teste usa modelo real.** A suíte `llm_real` roda à mão na VM.

| CA | Tipo | Como testar |
| --- | --- | --- |
| 01 | integração | Ato conjunto fictício sobre split payment (PDF reportlab → extração 002 → `texto_extraido` → indexação). O LLM `fixo` devolve uma frase com `[1]`. O `final` traz o link `/itens/<id>?versao=<dv>`, a fonte, o hash curto, a data de captura `dd/mm/aaaa` e o trecho; `recuperado.citado = true`; `resposta.resultado = respondida`. |
| 02 | unidade + integração | Base sem IPVA; pergunta "regras do IPVA". Nenhum candidato acima do limiar → texto exato da mensagem `sem_base`; espião do LLM com **0** chamadas; `resultado = sem_base_limiar`. Unidade: tabela de casos do critério de recuperado. |
| 03 | unidade + integração | O `fixo` devolve `citacoes: [7]` com k = 5 → `substituida_citacao` e mensagem `sem_base`. Variantes: frase sem citação, JSON inválido. O corpo enviado ao servidor falso tem `items.enum = [1..5]`. |
| 04 | integração | Manchete RSS sobre split payment, sem ato oficial. `texto_extraido` com `papel = complementar` → `indexacao` `ignorado/complementar`. Um trecho inserido à força (dono, só no teste) não aparece em `trecho_buscavel` → `sem_base`, 0 chamadas ao LLM. |
| 05 | integração | Diagnóstico `aguardando_revisao` (stub) com trecho inserido à força → fora de `trecho_buscavel`; aprovado com fundamento oficial → indexado, recuperado e exibido com o rótulo de aprovação; aprovado com fundamento não oficial → `ignorado/fundamento_nao_oficial`, fora da busca. |
| 06 | unidade + integração | Pergunta "quanto vou pagar de CBS na revenda de um servidor de R$ 50 mil?" → `pedido_calculo`, mensagem fixa antes das frases, instrução no prompt. O `fixo` com "R$ 6.000" → `substituida_calculo`. O `fixo` com regras citadas e sem valores → resposta válida com a mensagem fixa. A varredura do HTML não acha R$ fora de `.trecho-fonte`. |
| 07 | integração + e2e | `aguarde` e documentos são emitidos antes da resposta; pelo menos 2 eventos `parcial` e depois `final`. Playwright: aviso, documentos visíveis antes da resposta, região `aria-live="polite"` e texto crescendo; axe sem violações A/AA nos dois temas. O teste não impõe SLA de geração. |
| 08 | integração | Base com 50 trechos indexados. O evento de aprovação gera **1** trabalho; o espião de embeddings recebe só os trechos novos; as linhas de `vetor` existentes ficam iguais (ids e `criado_em`); o novo é recuperável. Reentrega do mesmo evento → nenhum trabalho ou trecho novo. |
| 09 | integração + e2e | Geração iniciada: cancelar interrompe o servidor e persiste `cancelada` em `resposta` e `ia_chamada`. Variante: pergunta ainda na fila é removida imediatamente e as posições são recalculadas. |
| 10 | integração + e2e | Pergunta sobre cClassTrib → mensagem de limitação e link SVRS configurado; 0 trechos CST/cClassTrib enviados ao LLM. O destino exato usa a configuração presumida de D001-12. |

Testes de base (sem CA):
- imutabilidade das tabelas `chatbot.*`;
- teste de contrato schema JSON = pydantic e hash do prompt registrado;
- pergunta com nome identificável, CPF/CNPJ pontuado, não pontuado e CNPJ alfanumérico → máscara antes da persistência; original ausente da pergunta, prompt, resposta e histórico; aviso visível. Em consulta ligada a cliente, apenas a classificação público/privado pode aparecer;
- concorrência: duas perguntas simultâneas → a segunda recebe `posicao` e depois responde; o servidor falso registra ≤ 1 do chat, ≤ 1 da fila e ≤ 2 no total;
- cinco perguntas aguardando são aceitas, a seguinte é recusada; uma usuária não consegue manter duas aguardando;
- permissão `USAR_CHATBOT` para `leitura` e administradoras; cada usuária só lê seu próprio histórico e tentativa de acesso ao registro de outra retorna 404; administradora com `VER_AUDITORIA` acessa o histórico global;
- pergunta aguardando cancelada é removida imediatamente; cancelamento durante geração interrompe o processo e atualiza o histórico;
- navegador desconectado → fluxo do `llm` fechado e `cancelada` em `resposta` e `ia_chamada`;
- `GET …/fluxo` de outra sessão → 404;
- POST sem CSRF → 403;
- `embed` fora → mensagem `indisponivel` e log ERROR;
- trecho repetido em duas versões → só a vigente no prompt;
- leitor JSON incremental com escapes, acentos e fragmentação arbitrária.

Suíte `llm_real` (T13): conjunto ouro com cerca de 40 perguntas, entre elas 10 sem resposta na base. Avalia qualidade (recall@6, acerto de "não sei", precisão das citações e afirmações sustentadas) e calibra os limiares. Roda na VM só com CPU (CA007-17) e registra a latência como linha de base, sem limite de geração para aprovação do MVP. Confirma separadamente que o SLA de 1 h da fila 005 continua sendo cumprido.

## 11. Ordem de implementação

Um commit por tarefa, em pt-BR, com teste junto (`007-Tnn: …`). Nada começa antes da aprovação da spec 007 e deste plano.

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T00 | Conjunto ouro (perguntas × trechos esperados sobre fixtures e LC 214) + script `painel chatbot avaliar` | ADR-80, ADR-84 | — |
| T01 | Serviço `embed` no Compose + benchmark na VM (Qwen3-Embedding-0.6B × e5-small): priorizar qualidade de recuperação; registrar tokens/s e RAM em CPU como referência; fixa modelo e dimensão | ADR-80, ADR-81 | D002-16 (VM); GGUF entregue offline |
| T02 | `nucleo.ia.embeddings`: `AdaptadorEmbeddings` (`local`, `fixo`), `/health`, `ia.indisponivel` com `adaptador = embed` | base | T05/T06 do 002 |
| T03 | Migração `NNNN_chatbot.sql` (`unaccent`, `painel_pt`, tabelas, HNSW, GIN, visões) + stub do contrato 006 + imutabilidade | base | T01 (dimensão); T08 do 002 |
| T04 | Fatiador de normas (página, artigo, capítulo) e de diagnóstico | 08 (parte) | — |
| T05 | Consumidor `chatbot`, tarefas `indexar_extracao`/`indexar_diagnostico`, idempotência, carga pelo outbox, `painel chatbot reindexar`, payload `texto_extraido` + `capitulo_versao_id`, `chatbot.indexacao_falhou` | 04, 05, 08 | T09/T11 do 002; evento da 006 (stub até lá) |
| T06 | Busca híbrida, limiar, deduplicação por versão vigente, `buscar_trechos` (contrato da 005), `painel chatbot buscar` | 02, 04, 05 | T03 |
| T07 | Intenção de cálculo, prompt v1, schema v1 + especialização, máscara de nomes/CPF/CNPJ, validação pós-resposta, mensagens fixas | 03, 06 | T05 do 002 |
| T08 | `gerar_estruturado_stream` no adaptador `local`/`fixo`, `ServicoIA.executar_fluxo`, cancelamento, `ia_chamada.resultado = cancelada`, leitor JSON incremental | 07 (núcleo) | T06 do 002 |
| T09 | Convivência: capacidade reservada ao chat, lock, fila/posições, limite de 5 e 1 por usuária, permissões por perfil e testes de concorrência | R6, D007-01, D007-09 | T03 do 002 |
| T10 | Rotas `POST`, `GET …/fluxo` e `DELETE /chat/perguntas/{id}`, eventos SSE, persistência mascarada, cancelamento e retomada idempotente, modo sem JS | 01, 07, 09 | T07, T08, T09; fase A da 010 |
| T11 | Tela `/chat`: aviso de independência, cancelar pergunta, citações, rótulo de diagnóstico, limitação CST/cClassTrib com link SVRS, aviso de cobertura; Playwright + axe; varredura de dados pessoais/R$ | 01, 06, 07, 09, 10 | T02 da 008 (página do item) |
| T12 | Histórico individual e histórico global de administradoras (`VER_AUDITORIA`), `chatbot.metrica`, runbook (GGUF do `embed`, reindexação, troca de modelo) | auditoria, D007-03 | T10 |
| T13 | Suíte `llm_real`: qualidade da recuperação, resposta e citações; calibração dos limiares; execução só em CPU (CA007-17); registro da latência como referência e validação do SLA de 1 h da fila 005 | D007-04, D007-10, D007-09, D007-19 | T10; VM real |

**Calendário.** Prazo definido pela liderança em 15/12/2026: até 23/12/2026. T00 a T06 vêm primeiro: elas destravam a busca da 005 (spec 005 §5.2), e a carga inicial do índice roda na madrugada antes das tarefas do chat (T07 a T13).

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| R80 Latência alta na geração | Espera e abandono | Priorizar qualidade no MVP, só em CPU (D007-19); manter confirmação, lista de documentos antes da geração, aviso e opção de cancelar; registrar baseline e otimizar latência depois. Sem SLA de geração nesta entrega |
| R81 Limiar mal calibrado: "não sei" demais, ou resposta com base fraca | Perda de confiança | Conjunto ouro com perguntas sem resposta; prioridade a evitar base errada; limiares em configuração com hash em cada resposta |
| R82 Citação válida, mas a frase não é sustentada pelo trecho | Afirmação sem base com aparência de fundamentada | Temperatura 0; trecho exibido ao lado de cada `[n]`; números verificados contra o trecho; avaliação manual na T13; verificação lexical por frase como evolução |
| R83 Disputa de recursos entre chat, fila `ia` e `embed` | SLA de 1 h da 005 | Slot reservado ao chat e slot de lote; carga inicial do índice com prioridade 95, de madrugada; medir uso de CPU; T13 valida o SLA de 1 h; `fila.atrasada` (002) segue alertando |
| R84 Carga inicial (10 a 30 mil trechos) | Duração da indexação | Prioridade 95; selecionar embedding pela qualidade; métrica de cobertura visível; otimizar duração depois |
| R85 Injeção de instrução no texto de norma ou na pergunta | Saída fora das regras | Gramática + validação pós-resposta; sem ferramentas nem ações; o texto do LLM nunca vira HTML sem escape |
| R86 Dados de cliente digitados por nome (sem CNPJ) | Nome ou outros dados identificáveis gravados ou revelados | Mascarar nomes, CPF e CNPJ antes da persistência e do LLM; avisar a usuária; na resposta sobre cliente permitir somente a classificação público/privado; testes de saída e histórico |
| R87 Fechar a conexão não interrompe a geração no servidor (R7 do 002) | Slot do chat ocupado depois do cancelamento | `max_tokens` 700, `timeout_s`, verificação com servidor real na T08 |
| R88 Contrato da 006 diferente do stub | Diagnósticos fora do índice | Stub revisado no plano 006; teste de contrato quando a 006 entrar |

**Estimativa por pergunta** (hipótese do plano 002: 16 vCPU, 8B Q4_K_M; **a medir na T13**):

| Etapa | Tempo |
| --- | --- |
| Confirmação de recebimento | Meta de até 2 s |
| Embedding da pergunta + busca híbrida | 0,2–0,6 s |
| Lista de documentos | Emitida imediatamente após a busca, antes da chamada ao LLM |
| Leitura do prompt (cerca de 2.200 tokens, cerca de 500 em cache) | 14–28 s (mais, com trabalho da fila em curso) |
| Primeira frase visível (`parcial`) | +1–3 s → **15–30 s no total** |
| Resposta completa (cerca de 300 tokens) | +30–50 s |

## 13. Decisões consolidadas e validações pendentes

| ID | Decisão registrada na spec | Reflexo no plano |
| --- | --- | --- |
| D007-01 | `leitura` pode usar o chatbot | `USAR_CHATBOT`; autorização conferida no servidor a cada requisição |
| D007-02 | Até 3 manchetes complementares no bloco final "Sinais de mercado (não oficial)"; nunca fundamentam a resposta principal | Montagem por código; cada manchete com fonte, data e link; resposta principal cita somente fonte oficial |
| D007-03 | Guardar por 5 anos; histórico global só para administradoras | Pergunta, trechos recuperados e resposta imutáveis; persiste somente pergunta mascarada; `/chat/historico` exige `VER_AUDITORIA` |
| D007-04 / D007-10 | Confirmação em até 2 s; lista documentos assim que a busca termina; primeiro trecho em até 30 s para 90% (15 s desejável); acima de 60 s, avisar e oferecer cancelamento | T13 mede os tempos no hardware de produção; as metas de performance não são consideradas comprovadas antes do benchmark |
| D007-05 | Cada pergunta é independente | Aviso fixo na interface; não enviar perguntas anteriores como contexto |
| D007-06 | Tabelas CST/cClassTrib do SVRS fora do MVP | Para essas perguntas, informar a limitação e apontar a consulta oficial |
| D007-07 | Só o diagnóstico aprovado vigente fica na base consultável; o anterior permanece no histórico e auditoria | Indexação da versão vigente e retirada da anterior da visão de busca |
| D007-08 | Mascarar CPF/CNPJ antes de processar e guardar; avisar a usuária; cobrir variações sem pontuação e CNPJ alfanumérico | Máscara ocorre antes da persistência, busca e envio ao modelo |
| D007-09 | Uma geração por vez; até 5 perguntas aguardando e no máximo uma por usuária; fila excedente recusada com aviso; chatbot prioritário; cancelamento imediato na fila ou durante geração | Capacidade reservada ao chat, cancelamento e recálculo de posição implementados e cobertos por testes; prioridade não depende do perfil |
| D005-01/02 | Adaptador externo não aprovado para o chatbot | Mantém-se execução local, sem fornecedor externo |
| D010-09 | A matriz de permissões e o perfil no login são mantidos pela 010 | A 007 valida permissões recebidas da sessão autenticada e não confia em campos do navegador |
| — | A 005 deve manter o prazo de processamento em lote de 1 h | T13 valida esse prazo junto com a latência do chat; se a arquitetura de dois slots não atender ambas as metas, a topologia precisa ser revista antes da implementação |
| — | Evento e visão de diagnóstico aprovado entregues pelo plano 006 (§6.2) | Contrato confirmado na tarefa T03; não duplicar tabelas da 006 |

As respostas de negócio da D007 estão consolidadas. Permanecem pendentes apenas as validações técnicas de latência, capacidade dos slots e cumprimento simultâneo do prazo da 005, a executar na T13.

> Nota (29/10/2026): nomes de eventos e visões de outras features alinhados aos planos que os publicam (004, 005, 003 e 006). As colunas exatas são confirmadas na primeira tarefa de contrato.

## Adendo (01/12/2026) — demo e respostas de 30/11

> **Exceção de processo.** O código da demo foi escrito antes da aprovação formal da spec e deste plano, como
> exceção autorizada pelo usuário em 30/11/2026, para a demo de 01/12/2026 (código até o commit `e3710b5`).
> Este adendo é registro histórico da demo, não fonte vigente de requisitos. Em caso de divergência, prevalecem
> a spec aprovada e as seções consolidadas acima; as decisões antigas abaixo não reabrem dúvidas já respondidas.
>
> **Presumidos.** O que depende do fiscal, do ADM do M365 ou da TI segue com valor presumido: `PRESUMIDO(<id>)` no
> código e na configuração e, na tela, o selo "Presumido · aguardando validação fiscal". Esses itens estão no
> checklist do time com o status "Aguardando validação fiscal".
>
> **Ambiente da demo.** Banco separado `painel_demo`, só dados fictícios (`painel demo semear`, etapas 003 a 009),
> `PAINEL_AMBIENTE=demo`, login de teste e IA pelo adaptador `fixo`. Roteiro: `docs/demo-roteiro.md`.

### Respostas de 30/11

| Dúvida | Resposta | Efeito no plano |
|---|---|---|
| D007-01 | `leitura` usa o chatbot | Uma linha na matriz (`USAR_CHATBOT`); feito |
| D007-02 | Manchetes complementares num bloco "Sinais de mercado (não oficial)", ao final, no máximo 3; sem fonte oficial, só o bloco de sinais | `painel/chatbot/sinais.py` (busca por código no título e no resumo); `sinais.maximo: 3`; resultado `sem_base_oficial`. Nunca no prompt nem como citação |
| D007-03 | Guardar por 5 anos; acesso ao histórico só para administradoras | `/chat/historico` exige `VER_AUDITORIA`. Diverge do plano ("a usuária vê os seus") |
| D007-04 / D007-10 | Retorno em até 2 s com a lista de documentos; 1º trecho em até 30 s em 90 % (meta de 15 s); aviso e cancelamento acima de 60 s | Depois da demo, com o LLM real (T13) |
| D007-05 | Cada pergunta é independente, com aviso fixo na tela | Feito (mensagem `independente`) |
| D007-06 | Tabelas do SVRS fora no MVP; apontar a consulta oficial | Intenção `tabelas_svrs` por código; link com `PRESUMIDO(fis-d001-12-svrs)` |
| D007-07 | Só o diagnóstico aprovado vigente fica na base | Sem mudança no plano; na demo, diagnósticos ainda não são indexados |
| D007-08 / D007-18 | Mascarar CPF/CNPJ (inclusive CNPJ alfanumérico) e nomes de clientes e fornecedores pela lista local, também no histórico | `GuardaPrivacidade().mascarar_norma` antes da busca, do prompt e da gravação; aviso na tela |
| D007-09 | Uma resposta por vez; fila de até 5; 1 por usuária | Depois da demo (no gerador extrativo não há fila) |

### Decisões da demo (diferem do plano)

- **Gerador extrativo no modo demo.** Sem LLM: `resposta.gerar_extrativo` copia a frase mais aderente de cada trecho
  recuperado (1 ou 2 frases), cada uma com a sua citação, e entrega o JSON ao `AdaptadorFixo`. A chamada passa
  pelo `ServicoIA` (`chat_resposta`) e pela validação pós-resposta reais. Tela com o selo "Modo demonstração".
- **Embeddings `fixo` lexicais** (`PAINEL_EMBED_ADAPTADOR=fixo`, padrão). O vetor é um hash dos lexemas, então a
  similaridade mede a sobreposição de palavras, não o sentido. O critério de "recuperado" passa a ser a cobertura
  de lexemas (`busca.cobertura_minima: 0.5`). Qwen3-Embedding e o serviço `embed` ficam para depois.
- **POST sem SSE.** `POST /chat` devolve a página inteira com a resposta. Não há fluxo (`resposta_em_fluxo`) nem
  aviso de espera em < 1 s. **O CA007-07 (streaming) não é atendido na demo.**
- **Sem `unaccent`.** A extensão não existe em todas as instalações (PostgreSQL local). A migração
  `0020_chatbot.sql` cria `chatbot.sem_acento()` (`translate`, IMMUTABLE), aplicada igual na indexação e na
  consulta. Trocar por `unaccent` exige nova migração.
- **Histórico só para administradoras** (D007-03), em `/chat/historico`.
- **Indexação pela semente** (etapa 007, `indice.indexar_oficiais`), não pelo consumidor `chatbot` no trabalhador.
- Busca textual com `tsquery` em OU dos lexemas + cobertura, no lugar de `websearch_to_tsquery`.

### Na demo

- Migração `0020_chatbot.sql`; `config/chatbot.yaml` (versão da demo).
- Máscara de CPF/CNPJ, recusa de cálculo por código, "não sei" sem chamar a IA, sinais de mercado, link do SVRS e
  histórico gravado.

### Cortes da demo

- LLM real, serviço `embed`, streaming (CA007-07), fila (D007-09), metas de tempo (D007-04), consumidor de eventos,
  indexação de diagnósticos aprovados (D007-07), eventos `chatbot.*`, cobertura do índice na tela.

### Presumidos desta feature

`fis-d001-12-svrs` (link da consulta de CST/cClassTrib).
