# Tarefas 007 — Chatbot

Status: **rascunho** · Spec: 007 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026 · Semana prevista na spec: 23/11 a 30/11 ·
demo 01/12: implementado em modo demonstração (ver adendo do plano)

**Pré-requisito:** nenhuma tarefa começa antes da aprovação da spec 007 e do plano 007. As
dependências de outros planos estão na coluna "Depende de / bloqueio" de cada tarefa.

Gerado a partir das seções 10 e 11 do `plan.md`. Se o plano mudar, regenere este arquivo; não
edite as tarefas à mão sem atualizar o plano (constituição, regra de processo 6).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `007-T00: ...`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- Nenhum teste usa LLM real, portal real, tenant real ou canal real (Teams/e-mail): use os
  adaptadores `fixo`, os servidores falsos e o relógio injetável dos planos 001, 002 e 010.
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.

## Ordem e calendário (do plano)

Um commit por tarefa, em pt-BR, com teste junto (`007-Tnn: …`). Nada começa antes da aprovação da spec 007 e deste plano.
**Calendário.** A ata pôs o chatbot como prioritário, mas a spec o mantém em 23 a 30/11. Proponho fazer T00 a T06 na semana de 09 a 13/11: elas destravam a busca da 005 (spec 005 §5.2), e a carga inicial do índice roda na madrugada antes da semana do chat. T07 a T13 ficam em 23 a 30/11.

## Tarefas

### T00 — Conjunto ouro (perguntas × trechos esperados sobre fixtures e LC 214) + script `painel chatbot avaliar`
- **Entrega / CA:** ADR-80, ADR-84
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** —

### T01 — Serviço `embed` no Compose + benchmark na VM (Qwen3-Embedding-0.6B × e5-small): recall, tokens/s, RAM; fixa modelo e dimensão
- **Entrega / CA:** ADR-80, ADR-81
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** D002-16 (VM); GGUF entregue offline

### T02 — `nucleo.ia.embeddings`: `AdaptadorEmbeddings` (`local`, `fixo`), `/health`, `ia.indisponivel` com `adaptador = embed`
- **Entrega / CA:** base
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T05/T06 do 002

### T03 — Migração `NNNN_chatbot.sql` (`unaccent`, `painel_pt`, tabelas, HNSW, GIN, visões) + stub do contrato 006 + imutabilidade
- **Entrega / CA:** base
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T01 (dimensão); T08 do 002

### T04 — Fatiador de normas (página, artigo, capítulo) e de diagnóstico
- **Entrega / CA:** 08 (parte)
- **Testes:**
  - CA007-08 (integração): Base com 50 trechos indexados. O evento de aprovação gera **1** trabalho; o espião de embeddings recebe só os trechos novos; as linhas de `vetor` existentes ficam iguais (ids e `criado_em`); o novo é recuperável. Reentrega do mesmo evento → nenhum trabalho ou trecho novo.
- **Depende de / bloqueio:** —

### T05 — Consumidor `chatbot`, tarefas `indexar_extracao`/`indexar_diagnostico`, idempotência, carga pelo outbox, `painel chatbot reindexar`, payload `texto_extraido` + `capitulo_versao_id`, `chatbot.indexacao_falhou`
- **Entrega / CA:** 04, 05, 08
- **Testes:**
  - CA007-04 (integração): Manchete RSS sobre split payment, sem ato oficial. `texto_extraido` com `papel = complementar` → `indexacao` `ignorado/complementar`. Um trecho inserido à força (dono, só no teste) não aparece em `trecho_buscavel` → `sem_base`, 0 chamadas ao LLM.
  - CA007-05 (integração): Diagnóstico `aguardando_revisao` (stub) com trecho inserido à força → fora de `trecho_buscavel`, sem chamada ao LLM com ele. Depois do evento de aprovação: indexado, recuperado e exibido com "Diagnóstico aprovado por Bianca em 20/11/2026".
  - CA007-08 (integração): Base com 50 trechos indexados. O evento de aprovação gera **1** trabalho; o espião de embeddings recebe só os trechos novos; as linhas de `vetor` existentes ficam iguais (ids e `criado_em`); o novo é recuperável. Reentrega do mesmo evento → nenhum trabalho ou trecho novo.
- **Depende de / bloqueio:** T09/T11 do 002; evento da 006 (stub até lá)

### T06 — Busca híbrida, limiar, deduplicação por versão vigente, `buscar_trechos` (contrato da 005), `painel chatbot buscar`
- **Entrega / CA:** 02, 04, 05
- **Testes:**
  - CA007-02 (unidade + integração): Base sem IPVA; pergunta "regras do IPVA". Nenhum candidato acima do limiar → texto exato da mensagem `sem_base`; espião do LLM com **0** chamadas; `resultado = sem_base_limiar`. Unidade: tabela de casos do critério de recuperado.
  - CA007-04 (integração): Manchete RSS sobre split payment, sem ato oficial. `texto_extraido` com `papel = complementar` → `indexacao` `ignorado/complementar`. Um trecho inserido à força (dono, só no teste) não aparece em `trecho_buscavel` → `sem_base`, 0 chamadas ao LLM.
  - CA007-05 (integração): Diagnóstico `aguardando_revisao` (stub) com trecho inserido à força → fora de `trecho_buscavel`, sem chamada ao LLM com ele. Depois do evento de aprovação: indexado, recuperado e exibido com "Diagnóstico aprovado por Bianca em 20/11/2026".
- **Depende de / bloqueio:** T03

### T07 — Intenção de cálculo, prompt v1, schema v1 + especialização, máscara de CNPJ, validação pós-resposta, mensagens fixas
- **Entrega / CA:** 03, 06
- **Testes:**
  - CA007-03 (unidade + integração): O `fixo` devolve `citacoes: [7]` com k = 5 → `substituida_citacao` e mensagem `sem_base`. Variantes: frase sem citação, JSON inválido. O corpo enviado ao servidor falso tem `items.enum = [1..5]`.
  - CA007-06 (unidade + integração): Pergunta "quanto vou pagar de CBS na revenda de um servidor de R$ 50 mil?" → `pedido_calculo`, mensagem fixa antes das frases, instrução no prompt. O `fixo` com "R$ 6.000" → `substituida_calculo`. O `fixo` com regras citadas e sem valores → resposta válida com a mensagem fixa. A varredura do HTML não acha R$ fora de `.trecho-fonte`.
- **Depende de / bloqueio:** T05 do 002

### T08 — `gerar_estruturado_stream` no adaptador `local`/`fixo`, `ServicoIA.executar_fluxo`, cancelamento, `ia_chamada.resultado = cancelada`, leitor JSON incremental
- **Entrega / CA:** 07 (núcleo)
- **Testes:**
  - CA007-07 (integração + e2e): O cliente SSE recebe `aguarde` antes de o servidor falso registrar a requisição (que espera 2 s até o 1º token); ≥ 2 eventos `parcial` e depois `final`. Playwright: aviso visível em < 1 s, região `aria-live="polite"` e texto crescendo; axe sem violações A/AA nos dois temas.
- **Depende de / bloqueio:** T06 do 002

### T09 — Convivência: `llm --parallel 2`, lock do chat, `posicao`, gancho `antes_de_tomar()` no laço `ia`, testes de concorrência
- **Entrega / CA:** R6
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T03 do 002

### T10 — Rotas `POST /chat/perguntas` e `GET …/fluxo`, eventos SSE, persistência, retomada idempotente, modo sem JS
- **Entrega / CA:** 01, 07
- **Testes:**
  - CA007-01 (integração): Ato conjunto fictício sobre split payment (PDF reportlab → extração 002 → `texto_extraido` → indexação). O LLM `fixo` devolve uma frase com `[1]`. O `final` traz o link `/itens/<id>?versao=<dv>`, a fonte, o hash curto, a data de captura `dd/mm/aaaa` e o trecho; `recuperado.citado = true`; `resposta.resultado = respondida`.
  - CA007-07 (integração + e2e): O cliente SSE recebe `aguarde` antes de o servidor falso registrar a requisição (que espera 2 s até o 1º token); ≥ 2 eventos `parcial` e depois `final`. Playwright: aviso visível em < 1 s, região `aria-live="polite"` e texto crescendo; axe sem violações A/AA nos dois temas.
- **Depende de / bloqueio:** T07, T08, T09; fase A da 010

### T11 — Tela `/chat`: histórico da sessão, citações (fonte, versão, captura, trecho), rótulo de diagnóstico, aviso de cobertura; Playwright + axe; varredura de R$
- **Entrega / CA:** 01, 06, 07
- **Testes:**
  - CA007-01 (integração): Ato conjunto fictício sobre split payment (PDF reportlab → extração 002 → `texto_extraido` → indexação). O LLM `fixo` devolve uma frase com `[1]`. O `final` traz o link `/itens/<id>?versao=<dv>`, a fonte, o hash curto, a data de captura `dd/mm/aaaa` e o trecho; `recuperado.citado = true`; `resposta.resultado = respondida`.
  - CA007-06 (unidade + integração): Pergunta "quanto vou pagar de CBS na revenda de um servidor de R$ 50 mil?" → `pedido_calculo`, mensagem fixa antes das frases, instrução no prompt. O `fixo` com "R$ 6.000" → `substituida_calculo`. O `fixo` com regras citadas e sem valores → resposta válida com a mensagem fixa. A varredura do HTML não acha R$ fora de `.trecho-fonte`.
  - CA007-07 (integração + e2e): O cliente SSE recebe `aguarde` antes de o servidor falso registrar a requisição (que espera 2 s até o 1º token); ≥ 2 eventos `parcial` e depois `final`. Playwright: aviso visível em < 1 s, região `aria-live="polite"` e texto crescendo; axe sem violações A/AA nos dois temas.
- **Depende de / bloqueio:** T02 da 008 (página do item)

### T12 — `/chat/historico` (`VER_AUDITORIA`), `chatbot.metrica`, runbook (GGUF do `embed`, reindexação, troca de modelo)
- **Entrega / CA:** auditoria
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** **D007-03**

### T13 — Suíte `llm_real`: tempo até a 1ª frase, calibração dos limiares e ajuste de `k_prompt` e threads
- **Entrega / CA:** D007-04
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T10; VM real

## Cobertura dos critérios de aceite

| CA | Tarefas |
| --- | --- |
| CA007-01 | T10, T11 |
| CA007-02 | T06 |
| CA007-03 | T07 |
| CA007-04 | T05, T06 |
| CA007-05 | T05, T06 |
| CA007-06 | T07, T11 |
| CA007-07 | T08, T10, T11 |
| CA007-08 | T04, T05 |

## Tarefas com dependência ou bloqueio

| Tarefa | Depende de / bloqueio |
| --- | --- |
| T01 | D002-16 (VM); GGUF entregue offline |
| T02 | T05/T06 do 002 |
| T03 | T01 (dimensão); T08 do 002 |
| T05 | T09/T11 do 002; evento da 006 (stub até lá) |
| T06 | T03 |
| T07 | T05 do 002 |
| T08 | T06 do 002 |
| T09 | T03 do 002 |
| T10 | T07, T08, T09; fase A da 010 |
| T11 | T02 da 008 (página do item) |
| T12 | **D007-03** |
| T13 | T10; VM real |
