# Tarefas 002 — Normalização, classificação e diff

Status: **em implementação (25/11/2026)** · Spec: 002 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026

**Pré-requisito:** nenhuma tarefa começa antes da aprovação da spec 002 e do plano 002. Depende da
base do plano 001 (T00 a T05) e, para o vigia, da T20 do plano 001.

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `002-T05: serviço de IA e adaptador fixo`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- **Nenhum teste usa LLM real nem portal real.** O CI usa o adaptador `fixo` (respostas gravadas) e
  um servidor de LLM falso. A suíte `llm_real` roda à mão na VM (T18).
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.
- `[P]` = pode ser feita em paralelo com outras `[P]` da mesma fase, com as dependências prontas.

## Fase 1 — Peças compartilhadas (destravam 004, 005 e 007)

### T00 — Migração da fila e do registro de IA
- **Status:** ✅ feita
- **Entregas:** `0003_nucleo_trabalho_ia.sql` com `nucleo.trabalho` (estado mutável, exceção
  declarada), `nucleo.trabalho_tentativa`, `nucleo.ia_artefato` e `nucleo.ia_chamada` (imutáveis) e a
  visão `metrica_trabalho`.
- **Testes:** integração — imutabilidade das tabelas marcadas "I" (teste de catálogo do plano 001).
- **Depende de:** plano 001 T02 e T05.

### T01 — Fila de trabalho `nucleo.fila`
- **Status:** ✅ feita
- **Entregas:** `enfileirar` idempotente por chave; tomada com `FOR UPDATE SKIP LOCKED`;
  arrendamento para recuperar trabalho de processo morto; espera crescente entre tentativas; falha
  definitiva → estado pendente + evento; registro de tarefas (`@tarefa`); lock que garante **um
  trabalho de IA por vez** em todo o sistema; prioridade numérica.
- **Testes:** integração — dois consumidores concorrentes nunca pegam o mesmo trabalho; arrendamento
  vencido devolve o trabalho à fila; mesma chave não duplica; timeout gera nova tentativa e, no
  limite, estado pendente com evento.
- **CA:** núcleo de CA002-14.
- **Depende de:** T00.

### T02 — Consumo transacional de eventos `[P]`
- **Status:** ✅ feita
- **Entregas:** `nucleo.eventos.consumir(consumidor, tipos, tratar)`: enfileira o trabalho e grava
  `evento_consumo` na mesma transação.
- **Testes:** integração — falha no tratamento não marca o evento como consumido; evento confirmado
  fora de ordem não se perde.
- **Depende de:** plano 001 T04.

### T03 — Processo `trabalhador`
- **Status:** ✅ feita (fila `alertas` aceita desde já, migração 0007)
- **Entregas:** três laços em threads (consumidor, fila `geral`, fila `ia`) com batimentos próprios;
  `painel trabalhador executar` e `painel fila listar`; serviço `trabalhador` no Compose; o `vigia`
  passa a conferir os batimentos do trabalhador e a idade do trabalho mais antigo
  (`fila.atrasada` aos 45 min); `coleta.processo_parado` aceita `trabalhador`.
- **Testes:** integração — CA002-14 (20 itens processados um por vez na fila `ia`, com timeout e
  nova tentativa; a extração na fila `geral` não espera a fila `ia`); trabalhador parado gera evento
  no `vigia`.
- **CA:** CA002-14.
- **Depende de:** T01, T02; plano 001 T20.

### T04 — Utilitários de texto e datas `[P]`
- **Status:** ✅ feita (agente gerador, revisada)
- **Entregas:** `painel.nucleo.texto` com normalização para comparação, `contem_trecho` e parser de
  datas em pt-BR (absolutas e relativas de padrões fechados, calculadas a partir da publicação).
- **Testes:** unidade — "1º de janeiro de 2027" → 01/01/2027; "na data de sua publicação" usa a data
  de publicação; trecho com espaços e acentos diferentes ainda é encontrado; data que não está no
  trecho é recusada.
- **CA:** parte de CA002-05, CA002-07 e CA002-15.
- **Depende de:** T00 (plano 001).
- **Bloqueio:** D002-07 (só as datas relativas; as absolutas não dependem).

### T05 — Serviço de IA e adaptador fixo
- **Status:** ✅ feita (agente gerador)
- **Entregas:** `painel.nucleo.ia`: interface `AdaptadorLLM`; `ServicoIA` (montagem do prompt,
  validação em três camadas, registro em `ia_chamada`); prompts e schemas versionados com hash em
  `ia_artefato`; especialização do schema (ex.: temas do perfil vigente como enum);
  `GuardaPrivacidade` (nenhum CNPJ ou razão social sai para a IA); adaptadores `fixo` e espião.
- **Testes:** unidade e integração — saída fora do schema é rejeitada, nunca consertada; o registro
  guarda versões de prompt, schema, modelo e perfil; um prompt com CNPJ das tabelas de referência é
  barrado.
- **CA:** base de CA002-03 e CA002-04.
- **Depende de:** T00.

### T06 — Adaptador local e serviço `llm`
- **Status:** ✅ feita (servidor falso; `llama-server` real e serviço `llm` no Compose pendentes da T18)
- **Entregas:** cliente httpx para o `llama-server` com `response_format` `json_schema`, streaming
  com cancelamento no timeout e `max_tokens`; consulta a `/health`; eventos `ia.indisponivel` e
  `ia.normalizada`; servidor de LLM falso para os testes; serviço `llm` no Compose com imagem fixada
  por digest e o arquivo do modelo conferido por SHA-256 (sem download em tempo de execução).
- **Testes:** integração com o servidor falso — timeout fecha a conexão e conta tentativa; servidor
  fora do ar gera `ia.indisponivel` uma vez e `ia.normalizada` na volta.
- **CA:** parte de CA002-14.
- **Depende de:** T05.

### T07 — Adaptador externo (desligado) `[P]`
- **Status:** ✅ feita (desligado por padrão)
- **Entregas:** adaptador `externo` desligado por padrão, com guardas de configuração (sem chave,
  sem flag explícita ou fora da lista de provedores permitidos → não liga) e a mesma
  `GuardaPrivacidade`.
- **Testes:** unidade — com a configuração padrão, o serviço nunca usa o `externo`.
- **Depende de:** T05.
- **Bloqueio:** D005-02 (só para ligar em algum ambiente).

## Fase 2 — Classificação

### T08 — Schema `classificacao`
- **Status:** ✅ feita (migração 0008)
- **Entregas:** `0004_classificacao.sql` com as tabelas e visões do plano §5.2 (classificação
  versionada, datas tipadas, diffs), imutáveis.
- **Testes:** integração — imutabilidade; correção cria versão N+1 com referência à anterior.
- **Depende de:** T00.

### T09 — Extração de HTML, XML e capítulos `[P]`
- **Status:** ✅ feita
- **Entregas:** extração de HTML pelo mesmo seletor da fonte, do XML do INLABS (sem resolver
  entidades nem acessar a rede) e do texto de capítulo; texto extraído gravado como arquivo
  endereçado por conteúdo; evento `texto_extraido`.
- **Testes:** integração — o texto fica ligado à versão do documento (hash).
- **CA:** base de CA002-05.
- **Depende de:** T08.

### T10 — Extração de PDF `[P]`
- **Status:** ✅ feita (OCR testado com tesseract falso; o real só na imagem Docker)
- **Entregas:** pdfplumber em subprocesso com timeout e limites de páginas e memória
  (`limite_excedido`); falhas `texto_nao_extraivel` e `pdf_protegido` com alerta; gerador de PDFs
  fictícios com reportlab (só dev).
- **Testes:** integração — CA002-13 (PDF só com imagem → `texto_nao_extraivel` com evento, sem item
  vazio); PDF gigante não trava a fila `geral`.
- **CA:** CA002-13.
- **Depende de:** T08.
- **OCR (D002-03, resolvida):** PDF sem texto passa por OCR (pypdfium2 + Tesseract `por`); CA002-18.

### T11 — Consumidor `classificacao`
- **Status:** ✅ feita
- **Entregas:** mapa de eventos `coleta.*` → trabalhos; prioridades por etapa; itens de linha de base
  com prioridade 90 e eventos marcados `linha_de_base` (sem alerta na 009).
- **Testes:** integração — cada tipo de evento da 001 gera o trabalho certo; item de linha de base vai
  para o fim da fila de IA.
- **CA:** parte de CA002-14.
- **Depende de:** T02, T09.

### T12 — Regras determinísticas
- **Status:** ✅ feita (`config/classificacao.yaml`); leitor real do Perfil Fiscal depende da 003
- **Entregas:** tipo por natureza, papel, fonte, `artType` do XML e padrões de título; número e
  versão de NT; tipos `proposicao` e `tabela`; tributos e temas por palavras-chave do Perfil Fiscal,
  com o termo como trecho; datas por padrão; `config/classificacao.yaml` versionado; leitor do
  Perfil Fiscal por porta, com implementação falsa até a 003.
- **Testes:** unidade e integração — CA002-01 (NT por regra, sem chamar o LLM), CA002-05 (vigência
  encontrada com trecho), CA002-15 (datas tipadas da NT), CA002-17 (proposição por regra, sem LLM).
- **CA:** CA002-01, CA002-05, CA002-15, CA002-17.
- **Depende de:** T04, T09.
- **Bloqueio:** D002-01 e D002-02 (suposições do plano); leitor real do perfil depende da 003.

### T13 — Classificação por LLM
- **Status:** ✅ feita
- **Entregas:** tarefa `classificar_llm` com prompt e schema v1, só para o que a regra não resolveu,
  numa chamada por item e janela de até 2.500 tokens; validação de domínio (tema do perfil, trecho
  literal, data no trecho); descarte do campo inválido; divergência entre regra e LLM registrada (vale
  a regra); persistência; estados pendentes com eventos.
- **Testes:** integração com o adaptador `fixo` — CA002-02 (tributos e tema `split_payment` com
  trecho), CA002-03 (tema fora do perfil rejeitado e registrado), CA002-04 (schema inválido no limite
  de tentativas → `classificacao_pendente` com alerta), CA002-06 (sem data → `vigencia_nao_identificada`
  na fila de revisão), CA002-07 (data fora do trecho → rejeitada).
- **CA:** CA002-02, 03, 04, 06, 07.
- **Depende de:** T05, T12.

### T14 — Correção humana e fila de revisão
- **Status:** ✅ feita (CLI `painel classificacao revisao|corrigir`)
- **Entregas:** serviço `corrigir` (e CLI, com ator e justificativa, até a tela da 008/010) que cria a
  versão N+1 com origem `humano` e auditoria; visão `fila_revisao` (vigência não identificada,
  classificação pendente; linha de base agrupada).
- **Testes:** integração — CA002-08 (nova versão `humano`, anterior preservada, auditoria com
  justificativa); CA002-06 (item aparece na fila de revisão).
- **CA:** CA002-06, CA002-08.
- **Depende de:** T13.
- **D002-15 (resolvida):** trecho obrigatório e conferido no texto do item; CA002-20. Itens `outro`
  entram na fila de revisão (D002-01, CA002-19).

## Fase 3 — Diffs

### T15 — Parser estrutural de NT
- **Status:** ✅ feita com NT fictícia (D002-06)
- **Entregas:** tabelas de leiaute e de regras extraídas por página, com aliases de cabeçalho em
  configuração; cronograma com datas tipadas; marca `estrutura_parcial` quando uma página com cara de
  leiaute não for reconhecida.
- **Testes:** integração com NTs fictícias geradas por reportlab — campos, regras e datas
  reconhecidos com a página de origem.
- **CA:** base de CA002-09, 10, 11 e 15.
- **Depende de:** T10.
- **Bloqueio:** **D002-06** (NT real para validar os aliases; validação prevista com a NT de
  novembro/2026).

### T16 — Diff de NT
- **Status:** ✅ feita
- **Entregas:** ligação das versões pelo número da NT (`nt_numero`); comparação por chave; seções
  "Campos alterados", "Regras de validação alteradas" e "Datas alteradas", com página e trecho das
  duas versões; diff textual por página como apoio; evento de diff pronto.
- **Testes:** integração — CA002-09 (`cClassTrib` com tamanho alterado e campo novo, com páginas),
  CA002-10 (regra com condição alterada e regra incluída, com texto anterior e novo), CA002-11
  (produção 01/02/2027 → 01/03/2027), CA002-12 (só formatação → "sem alterações estruturais" e diff
  textual disponível).
- **CA:** CA002-09, 10, 11, 12.
- **Depende de:** T15.
- **Bloqueio:** D002-12 (chave canônica de NT na 001; a ligação por número funciona nos dois casos).

### T17 — Diff de tabela SVRS `[P]`
- **Status:** ✅ feita para CSV (D001-12 em aberto)
- **Entregas:** leitor por formato, chave = código, códigos incluídos, removidos e alterados com valor
  anterior e novo, sem LLM; evento de diff pronto.
- **Testes:** integração — CA002-16 (código incluído e descrição alterada, sem chamar o LLM).
- **CA:** CA002-16.
- **Depende de:** T08, T11.
- **Bloqueio:** **D001-12** (formato do arquivo).

## Fase 4 — Validação em CPU

### T18 — Benchmark e escolha do modelo
- **Status:** ⛔ não iniciada: precisa da VM definitiva com o GGUF e o `llama-server` (D002-16). Modelo: GGUF genérico do Hugging Face no llama.cpp; especializado só se ganhar no benchmark (ADR-25). Conjunto de avaliação inclui as correções humanas
- **Entregas:** `painel ia avaliar` e suíte `llm_real` (manual, na VM); medição de tokens/s e acertos
  no conjunto de fixtures; escolha final do modelo em `config/ia.yaml`; runbook (copiar o GGUF,
  conferir o hash, subir o serviço `llm`).
- **Testes:** relatório do benchmark anexado ao commit; estimativa de fila do plano (§12) confirmada
  ou revista.
- **Depende de:** T06, T13.
- **Bloqueio:** **D002-16** (tamanho da VM).

### T19 — (Opcional) Fallback de LLM no diff de NT
- **Status:** ⏸ não iniciada. Candidato: Docling como extrator alternativo das páginas `estrutura_parcial`, adotado só se ganhar no benchmark com NTs reais (ADR-24)
- **Entregas:** chamada de LLM só sobre os trechos alterados das páginas com `estrutura_parcial`.
- **Depende de:** T16, T18.
- **Bloqueio:** só entra se a T15 com a NT real mostrar tabelas não reconhecidas.

## Ordem sugerida

1. **T00 a T07** primeiro: fila, trabalhador e IA destravam as specs 004 e 005.
2. **T08 a T14**: classificação.
3. **T15 a T17**: diffs. A T16 pode esperar a NT de novembro (ata de 27/10/2026).
4. **T18** assim que a VM estiver disponível; **T19** só se necessário.

## Cobertura dos critérios de aceite

| CA | Tarefas | CA | Tarefas |
| --- | --- | --- | --- |
| CA002-01 | T12 | CA002-10 | T15, T16 |
| CA002-02 | T13 | CA002-11 | T15, T16 |
| CA002-03 | T05, T13 | CA002-12 | T16 |
| CA002-04 | T05, T13 | CA002-13 | T10 |
| CA002-05 | T04, T09, T12 | CA002-14 | T01, T03, T06, T11 |
| CA002-06 | T13, T14 | CA002-15 | T04, T12, T15 |
| CA002-07 | T04, T13 | CA002-16 | T17 |
| CA002-08 | T14 | CA002-17 | T12 |
| CA002-09 | T15, T16 | | |

## Tarefas bloqueadas por dúvidas

| Tarefa | Dúvida | Efeito |
| --- | --- | --- |
| T15, T16 | D002-06 | Validação com NT real (a NT de novembro) |
| T17 | D001-12 | Formato do arquivo SVRS |
| T18 | D002-16 | Escolha do modelo depende da VM |
| T07 | D005-02 | Só para ligar o adaptador externo |
| T04 | D002-07 | Só as datas relativas |
| T10 | D002-03 | Só se o OCR entrar |
| T12 | D002-01, D002-02 | Suposições; não bloqueiam |
| T14 | D002-15 | Só se o trecho virar obrigatório |

## Nota (20/12/2026) — lote pelo gateway

Fora das tarefas T01–T18: modo servidor do adaptador `local` (gateway LiteLLM), workers da fila `ia`, 429 adiado e
`painel ia verificar` com sonda de `json_schema`. Mudanças de comportamento no modo arquivo e o conflito com P6
("um por vez") estão na nota de 20/12/2026 do `plan.md`. Testes: `tests/integracao/test_ia_lote_gateway.py`,
`tests/unidade/test_ia_configuracao.py`.
