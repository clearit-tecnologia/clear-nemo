# Tarefas 007 — Chatbot

Status: **rascunho** · Spec: 007 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026 · Prazo: até 23/12/2026 ·
demo 01/12: implementado em modo demonstração (ver adendo do plano)

> Nota (18/12/2026): telas Jinja2 do chatbot removidas em 18/12/2026; endereços antigos levam ao React (ADR-100,
> plano 008; D006-31). `GET /chat` → `/app/chat` (mesma consulta, inclusive `pergunta=<id>`) e `GET /chat/historico`
> → `/app/chat?historico=1` (mantém `escopo`); o `POST /chat` saiu. Resposta gravada por id:
> `GET /api/chat/perguntas/{id}` (só a dona).

> Nota (20/12/2026): `chat_resposta` passa a prompt v3 + schema v2 (`config/ia.yaml`): `frases` antes de `tipo` (o
> modelo escreve e só depois decide) e regra de responder quando qualquer trecho tratar do assunto, mesmo em parte,
> ignorando trechos irrelevantes; resultados (`respondida`, `sem_base_modelo`, substituídas) sem mudança.
> PRESUMIDO(fis-d007-prompt-v3), aguardando validação do fiscal.

> Nota (20/12/2026): `chat_resposta` passa a prompt v4 (schema continua v2; v1–v3 intactas): escrever para quem
> perguntou, sem "trecho 1"/"o texto fornecido" (pode nomear a norma) e, quando as normas tratam do assunto sem a
> informação pedida, dizer isso numa frase objetiva, sem inventar o valor. Validação pós-resposta: o número da frase
> pode estar também no título, na fonte ou no rótulo de capítulo do trecho citado (ex.: "A LC 214/2025 ..."); captura,
> página, versão e trechos não citados continuam fora, e a regra de valor em R$ não mudou.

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
**Calendário.** Prazo definido pela liderança em 15/12/2026: até 23/12/2026. T00 a T06 vêm primeiro: elas destravam a busca da 005 (spec 005 §5.2), e a carga inicial do índice roda na madrugada antes das tarefas do chat (T07 a T13).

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
- **Entrega / CA:** 02, 04, 05, 16
- **Testes:**
  - CA007-02 (unidade + integração): Base sem IPVA; pergunta "regras do IPVA". Nenhum candidato acima do limiar → texto exato da mensagem `sem_base`; espião do LLM com **0** chamadas; `resultado = sem_base_limiar`. Unidade: tabela de casos do critério de recuperado.
  - CA007-04 (integração): Manchete RSS sobre split payment, sem ato oficial. `texto_extraido` com `papel = complementar` → `indexacao` `ignorado/complementar`. Um trecho inserido à força (dono, só no teste) não aparece em `trecho_buscavel` → `sem_base`, 0 chamadas ao LLM.
  - CA007-05 (integração): Diagnóstico `aguardando_revisao` (stub) com trecho inserido à força → fora de `trecho_buscavel`, sem chamada ao LLM com ele. Depois do evento de aprovação: indexado, recuperado e exibido com "Diagnóstico aprovado por Bianca em 20/11/2026".
  - CA007-16 (integração): versões 1.20 e 1.30 de uma NT; trecho que só existe na 1.20 fica fora de `trecho_buscavel`; trecho igual nas duas é citado pela 1.30 (D007-21).
- **Depende de / bloqueio:** T03

### T07 — Intenção de cálculo e de consulta CST/cClassTrib, prompt v1, schema v1 + especialização, máscara de CPF/CNPJ e de nomes de clientes/fornecedores, validação pós-resposta, mensagens fixas
- **Entrega / CA:** 03, 06, 10, 14, 15
- **Testes:**
  - CA007-03 (unidade + integração): O `fixo` devolve `citacoes: [7]` com k = 5 → `substituida_citacao` e mensagem `sem_base`. Variantes: frase sem citação, JSON inválido. O corpo enviado ao servidor falso tem `items.enum = [1..5]`.
  - CA007-06 (unidade + integração): Pergunta "quanto vou pagar de CBS na revenda de um servidor de R$ 50 mil?" → `pedido_calculo`, mensagem fixa antes das frases, instrução no prompt. O `fixo` com "R$ 6.000" → `substituida_calculo`. O `fixo` com regras citadas e sem valores → resposta válida com a mensagem fixa. A varredura do HTML não acha R$ fora de `.trecho-fonte`.
  - CA007-10 (integração): Pergunta sobre cClassTrib → intenção `tabelas_svrs` por padrões de `config/chatbot.yaml`; mensagem fixa de limitação com o link SVRS configurado (D001-12); 0 chamadas ao LLM e 0 trechos CST/cClassTrib no prompt.
  - CA007-14 (unidade + integração): CPF sem pontuação, CNPJ com pontuação e CNPJ alfanumérico → mascarados antes da busca, do prompt e da gravação; aviso à usuária; valor original ausente de `pergunta`, `ia_chamada` e logs.
  - CA007-15 (unidade + integração): nome de cliente do setor público presente na tabela de referência → trocado por "[cliente do setor público]" pela consulta local; a lista não é enviada ao índice nem à IA; nome não reconhecido permanece (D007-18).
- **Depende de / bloqueio:** T05 do 002

### T08 — `gerar_estruturado_stream` no adaptador `local`/`fixo`, `ServicoIA.executar_fluxo`, cancelamento imediato, `ia_chamada.resultado = cancelada`, leitor JSON incremental
- **Entrega / CA:** 07 (núcleo)
- **Testes:**
  - CA007-07 (integração + e2e): O cliente SSE recebe `aguarde` em até 2 s e `documentos` após a busca, mas antes da chamada ao servidor falso (que espera 2 s até o 1º token); ≥ 2 eventos `parcial` e depois `final`. Playwright: aviso visível em < 1 s, documentos visíveis antes da resposta, região `aria-live="polite"` e texto crescendo; axe sem violações A/AA nos dois temas.
  - CA007-09 (integração): Com a geração iniciada, cancelar interrompe o servidor imediatamente e grava `cancelada` em `resposta` e `ia_chamada`.
- **Depende de / bloqueio:** T06 do 002

### T09 — Convivência: slot reservado ao chat, lock, fila/posições, limites e permissões por perfil
- **Entrega / CA:** 11, 12, 13; R6, D007-01, D007-09
- **Testes:**
  - Duas perguntas simultâneas: uma gera; a outra recebe posição e é atendida depois; não há mais de uma geração de chat por vez.
  - CA007-11/12 (integração): até cinco perguntas aguardando; a próxima é recusada com aviso e registrada como recusada por fila cheia; cada usuária mantém no máximo uma aguardando, e a segunda dela é recusada.
  - CA007-13 (integração): cancelar a pergunta na posição 2 a retira da fila na hora, registra `cancelada` e move a da posição 3 para a 2.
  - `leitura` e administradoras usam o chat; apenas administradoras consultam o histórico global.
  - Sob carga, o slot reservado ao chat não bloqueia o processamento em lote; a T13 verifica o SLA de uma hora da 005.
- **Depende de / bloqueio:** T03 do 002

### T10 — Rotas `POST`, `GET …/fluxo` e `DELETE /chat/perguntas/{id}`, eventos SSE, persistência mascarada, retomada idempotente, modo sem JS
- **Entrega / CA:** 01, 07, 09
- **Testes:**
  - CA007-01 (integração): Ato conjunto fictício sobre split payment (PDF reportlab → extração 002 → `texto_extraido` → indexação). O LLM `fixo` devolve uma frase com `[1]`. O `final` traz o link `/itens/<id>?versao=<dv>`, a fonte, o hash curto, a data de captura `dd/mm/aaaa` e o trecho; `recuperado.citado = true`; `resposta.resultado = respondida`.
  - CA007-07 (integração + e2e): O cliente SSE recebe `aguarde` em até 2 s e `documentos` após a busca, mas antes da chamada ao servidor falso (que espera 2 s até o 1º token); ≥ 2 eventos `parcial` e depois `final`. Playwright: aviso visível em < 1 s, documentos visíveis antes da resposta, região `aria-live="polite"` e texto crescendo; axe sem violações A/AA nos dois temas.
  - Pergunta ainda aguardando: `DELETE` remove-a imediatamente e recalcula as posições; só a sessão dona pode cancelar.
- **Depende de / bloqueio:** T07, T08, T09; fase A da 010

### T11 — Tela `/chat`: aviso de independência e cancelamento, citações (fonte, versão, captura, trecho), rótulo de diagnóstico, aviso de cobertura; Playwright + axe; varredura de R$
- **Entrega / CA:** 01, 06, 07
- **Testes:**
  - CA007-01 (integração): Ato conjunto fictício sobre split payment (PDF reportlab → extração 002 → `texto_extraido` → indexação). O LLM `fixo` devolve uma frase com `[1]`. O `final` traz o link `/itens/<id>?versao=<dv>`, a fonte, o hash curto, a data de captura `dd/mm/aaaa` e o trecho; `recuperado.citado = true`; `resposta.resultado = respondida`.
  - CA007-06 (unidade + integração): Pergunta "quanto vou pagar de CBS na revenda de um servidor de R$ 50 mil?" → `pedido_calculo`, mensagem fixa antes das frases, instrução no prompt. O `fixo` com "R$ 6.000" → `substituida_calculo`. O `fixo` com regras citadas e sem valores → resposta válida com a mensagem fixa. A varredura do HTML não acha R$ fora de `.trecho-fonte`.
  - CA007-07 (integração + e2e): `documentos` aparece antes da primeira frase, com fonte, versão, data e link; aviso visível em < 1 s, texto crescente e axe sem violações A/AA nos dois temas.
- **Depende de / bloqueio:** T02 da 008 (página do item)

### T12 — Histórico global de administradoras (`VER_AUDITORIA`), `chatbot.metrica`, runbook (GGUF do `embed`, reindexação, troca de modelo)
- **Entrega / CA:** auditoria
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T10

### T13 — Suíte `llm_real`: latência, calibração dos limiares e validação simultânea do SLA da fila 005
- **Entrega / CA:** CA007-17; D007-04, D007-10, D007-19
- **Testes:** CA007-17: suíte inteira na VM só com CPU; GPU apenas por configuração, sem mudança de código. Medir como referência, sem bloquear a entrega: confirmação de recebimento, emissão da lista de documentos após a busca e antes do LLM, tempo até o primeiro trecho e aviso/cancelamento. Obrigatório: processamento em lote dentro de 1 h sob carga concorrente.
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
| CA007-09 | T08, T10, T11 |
| CA007-10 | T07, T11 |
| CA007-11 | T09 |
| CA007-12 | T09 |
| CA007-13 | T09, T10 |
| CA007-14 | T07, T10 |
| CA007-15 | T07 |
| CA007-16 | T06 |
| CA007-17 | T13 |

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
| T12 | T10 |
| T13 | T10; VM real; validar prazo de 1 h da 005 sob carga |
