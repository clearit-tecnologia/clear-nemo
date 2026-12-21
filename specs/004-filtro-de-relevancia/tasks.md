# Tarefas 004 — Filtro de relevância em duas camadas

Status: **rascunho** · Spec: 004 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026 ·
demo 01/12: implementado em modo demonstração (ver adendo do plano)

**Pré-requisito:** nenhuma tarefa começa antes da aprovação da spec 004 e do plano 004. Depende do
plano 002 (T00 a T06, T08, T12, T13 e, para a T03, a T16) e da fase A do plano 010 (T00 a T06).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `004-T07: consolidação e sinalização`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- **Nenhum teste usa LLM real.** O CI usa o adaptador `fixo` e o espião; a suíte com o modelo real
  roda à mão na VM (T13).
- Relógio injetável em todos os testes de prazo; "hoje" é sempre o dia em America/Sao_Paulo.
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.
- `[P]` = pode ser feita em paralelo com outras `[P]` da mesma fase, com as dependências prontas.

## Fase 1 — Base e mudanças compartilhadas

### T00 — Migração `relevancia`
- **Entregas:** `NNNN_relevancia.sql` com `avaliacao`, `motivo`, `trecho_ia`, `descarte_ia`,
  `sinalizacao` e `decisao_sinalizacao` (todas imutáveis) e as visões `vigente`, `item_situacao`,
  `descartados` e `sinalizacao_pendente`.
- **Testes:** integração — teste de catálogo; CHECK de justificativa em avaliação humana; relevância
  final nunca abaixo da camada, exceto avaliação humana.
- **Depende de:** plano 002 T08.

### T01 — Novas tentativas variadas e máscara de identificadores (M1, M2) `[P]`
- **Entregas:** `ServicoIA` com temperatura 0 só na primeira tentativa e variação controlada nas
  seguintes, gravada em `ia_chamada.parametros`; `GuardaPrivacidade` com dois tipos de variável:
  contexto da ClearIT (recusa CNPJ/CPF) e texto de norma (CNPJ/CPF trocados por `[CNPJ]`/`[CPF]`);
  `contem_trecho` sobre o texto mascarado.
- **Testes:** unidade — a segunda tentativa usa outros parâmetros e fica registrada; ato público com
  CNPJ é processado com máscara; CNPJ no contexto continua recusado.
- **CA:** base de CA004-06 e CA004-11.
- **Depende de:** plano 002 T05.

### T02 — Tarefas periódicas e vigilância (M3, M4) `[P]`
- **Entregas:** `@periodica(tipo, hora_local)` no consumidor do `trabalhador`, com chave
  `<tipo>:<aaaa-mm-dd>` (idempotente); o `vigia` publica `fila.periodica_atrasada` quando a
  periódica do dia não termina até 2 h depois da hora configurada.
- **Testes:** integração com relógio falso — a periódica é enfileirada uma vez por dia; atraso gera um
  evento por episódio.
- **CA:** base de CA004-08.
- **Depende de:** plano 002 T03.

### T03 — Evento de falha do diff de NT (M5)
- **Entregas:** na spec 002, o `ao_falhar` do diff de NT publica `classificacao.diff_nt_falhou`.
- **Testes:** integração — diff que falha de vez publica o evento com causa e tentativas.
- **CA:** base de CA004-14.
- **Depende de:** plano 002 T16.

### T04 — Configuração, contrato do perfil e data de referência
- **Entregas:** `config/relevancia.yaml` (termos da reforma, limites de 30, 90 e 365 dias, hora da
  reavaliação, limites do conjunto); `regras_versao` = versão + SHA-256; leitor do perfil com temas,
  exclusões (código e palavras-chave) e termos da trilha Zona Franca; função
  `datas.data_referencia()` compartilhada com a 005 (produção para NT, senão vigência; a futura mais
  próxima).
- **Testes:** unidade — tabela de casos da data de referência.
- **Depende de:** T00; plano 003 T02 (leitor real) ou o fake do plano 002.
- **Bloqueio:** D004-09 e D004-14 (suposições; não bloqueiam).

## Fase 2 — Camadas e consolidação

### T05 — Camada 1 e consumidor
- **Entregas:** consumidor `relevancia` (eventos da 002); tarefa `relevancia.avaliar` na fila
  `geral`; regras na ordem trilha Zona Franca → exclusão ("tema principal" no título ou na ementa) →
  sem termos da reforma; motivo com regra, termo e trecho; evento `relevancia.avaliada`.
- **Testes:** unidade e integração — CA004-01 (Zona Franca vence exclusão; exclusão nem é avaliada),
  CA004-02 (fonte da trilha → `alta` sem LLM), CA004-03 (`exclusao:combustiveis` sem LLM), CA004-04
  (emissão pelo Simples excluída; crédito na aquisição de fornecedor do Simples vai à camada 2).
- **CA:** CA004-01, 02, 03, 04.
- **Depende de:** T04.
- **Bloqueio:** D004-03 e D004-17 (suposições; não bloqueiam).

### T06 — Camada 2
- **Entregas:** tarefa `relevancia.camada2` na fila `ia` (prioridades 30 oficial, 35 complementar, 90
  linha de base); prompt e schema `relevancia` v1; especialização (temas do perfil como enum;
  `leiaute` fora do enum quando o diff já resolveu); validação: trecho inventado em `trechos` rejeita a
  saída inteira, em `temas` e `alteracoes` só o elemento cai (`descarte_ia`); falha persistente →
  `relevancia_pendente` + evento.
- **Testes:** integração com o `fixo` — CA004-05 (justificativa e trecho literal), CA004-06 (trecho
  inventado três vezes → pendente com evento, parâmetros variados), CA004-11 (prompt só com resumo
  agregado; nenhum CNPJ ou razão social das fixtures), CA004-17 (alteração sem trecho é descartada e
  não eleva).
- **CA:** CA004-05, 06, 11, 17.
- **Depende de:** T01, T05.

### T07 — Consolidação: elevação e sinalização
- **Entregas:** funções puras de elevação (RN22 30 dias; RN10 alteração estrutural até 90 dias;
  91 a 365 dias → no mínimo `media`); só datas futuras; sem rebaixamento automático; item
  `nao_se_aplica` não sobe e recebe `sinalizacao` (só RN22 e RN10 de 90 dias), sem evento.
- **Testes:** unidade (tabela com 0, 30, 31, 90, 91, 365, 366 dias e data passada) e integração —
  CA004-07 (20 dias → `alta`), CA004-13 (crédito + 60 dias → `alta`), CA004-15 (200 dias → `media`),
  CA004-16 (exclusão + 20 dias → continua `nao_se_aplica`, sinalizado, sem evento nem pedido à 005),
  CA004-20 (exclusão + 200 dias → sem sinalização).
- **CA:** CA004-07, 13, 15, 16, 20.
- **Depende de:** T05.
- **Bloqueio:** D004-10, D004-11 e D004-12 (suposições; D004-12 pode mudar o volume da 005).

### T08 — NT espera o diff `[P]`
- **Entregas:** o consumidor não avalia NT com diff pendente e espera `diff_nt_gerado` ou
  `diff_nt_falhou`; diff não vazio de NT ou de tabela conta como `leiaute` por regra.
- **Testes:** integração — CA004-14 (sem avaliação antes do diff; depois, `alta` com produção em
  75 dias; o schema enviado não tem `leiaute` no enum); falha do diff libera a avaliação sem `leiaute`.
- **CA:** CA004-14.
- **Depende de:** T03, T07.

### T09 — Reavaliação diária `[P]`
- **Entregas:** periódica `relevancia.reavaliar_prazos` (padrão 00:30 de São Paulo), só com regras, que
  reaproveita a camada da avaliação vigente e grava nova versão só quando algo muda.
- **Testes:** integração — CA004-08 (31 dias hoje, 30 amanhã → `alta`; segunda execução no mesmo
  dia não duplica).
- **CA:** CA004-08.
- **Depende de:** T02, T07.

## Fase 3 — Decisões humanas, tela e avaliação

### T10 — Reclassificação e confirmação
- **Entregas:** serviços `reclassificar`, `confirmar_descarte` e `reprocessar`, com justificativa,
  controle otimista e auditoria na mesma transação; CLI com `--ator` até a tela.
- **Testes:** integração — CA004-10 (nova avaliação humana, auditoria, segue para a 005), CA004-18
  (confirmação tira da lista e não volta enquanto a data não mudar), CA004-19 (reclassificar para
  `alta` a partir da sinalização publica o evento).
- **CA:** CA004-10, 18, 19.
- **Depende de:** T07; plano 010 T05 e T06.

### T11 — Tela "Descartados" `[P]`
- **Entregas:** rota e template sobre a base web, com sinalizações no topo (texto e ícone), botões só
  para quem tem `RECLASSIFICAR`.
- **Testes:** integração web — CA004-09 (motivo, camada, regra ou trecho e data), CA004-21
  (`leitura` vê as sinalizações sem botões; POST direto → 403 e auditoria).
- **CA:** CA004-09, CA004-21.
- **Depende de:** T10; plano 010 T04.

### T12 — Conjunto de teste e script de avaliação `[P]`
- **Entregas:** `tests/conjuntos/relevancia/v1.yaml` (36 casos fictícios); `painel ia gravar-fixos`;
  `painel relevancia avaliar-conjunto` (precisão, cobertura, matriz, erros; código de saída 0, 1 ou
  2); `painel relevancia exportar-casos`.
- **Testes:** CA004-12 (com o `fixo`, uma resposta errada derruba a cobertura de `alta` abaixo de
  0,95 e o script sai com código 1).
- **CA:** CA004-12.
- **Depende de:** T06, T07.
- **Bloqueio:** D004-01 (limites padrão; não bloqueia).

### T13 — Avaliação com o modelo real (fora do CI)
- **Entregas:** execução do conjunto com `--adaptador local` na VM e registro do resultado.
- **Depende de:** T12; plano 002 T18.
- **Bloqueio:** D004-06 (conjunto real do fiscal) e tamanho da VM (D002-16).

### T14 — Trilha com termo, prompt v2 e manchete da IA (20/12/2026)
- **Entregas:** camada 1 com `lei_da_reforma` e fonte da trilha exigindo termo
  (`PRESUMIDO(fis-d004-trilha-com-termo)`); prompt e schema `relevancia` v2
  (`PRESUMIDO(fis-d004-prompt-relevancia-v2)`); manchete e impacto da IA na camada 2 e no trabalho
  `relevancia_manchete.gerar`, com validação de números, tabela `relevancia.manchete_ia` (0034), campos no
  `ItemFeed` da API e comando `painel relevancia manchetes` (`PRESUMIDO(fis-d004-manchete-ia)`).
- **Testes:** unidade — trilha sem termo não é `alta`, com ZFM/IBS é; nome do órgão não conta; salvaguarda;
  LC 214 com motivo de lei da reforma; razões; contrato dos schemas v2 e `relevancia_manchete` v1; versão em
  uso e prompts anteriores intactos; regras de segurança do prompt; validação de números da manchete.
  Integração — persistência da manchete (camada 2 e lote) e leitura no feed da API.
- **Pendente:** validação fiscal dos três presumidos; reprocessar as avaliações vigentes da homologação
  (D004-16: não mudam sozinhas); comparar a v1 e a v2 com o modelo real nos itens da aba Mercado.
- **Depende de:** T05, T06.

### T15 — Texto próprio da manchete e prompt `relevancia_manchete` v2 (21/12/2026)
- **Entregas:** `manchete.texto_para_manchete` e `limite_texto`; `manchete.max_caracteres` em
  `config/relevancia.yaml`; prompt e schema `relevancia_manchete` v2; `painel relevancia manchetes --refazer-vazias`
  (D004-20, adendo).
- **Testes:** unidade — sumário (inclusive entrada quebrada), números de página e cabeçalho repetido saem; ementa
  primeiro e sem repetição; pontilhado de ato que altera outro não apaga conteúdo; limite em linha inteira; item sem
  texto; teto pelos tokens; v1 intactos (SHA); regras do prompt v2. Integração — texto enviado pelo trabalho;
  regeração das vazias de prompt anterior uma vez por versão, sem duplicar trabalho pendente nem alterar linhas.
- **Pendente:** antes/depois com o modelo real no homolog3; rodar `--refazer-vazias` no homolog3; regra para
  estudos antigos da Suframa que entram `alta` pela trilha só com termo territorial (proposta, não implementada).
- **Depende de:** T14.

## Ordem sugerida (semana de 09 a 13/11, junto com a 005)

1. T00 a T05: destravam o evento `relevancia.avaliada`, que a 005 consome.
2. T06 a T09.
3. T10, T11 e T12 em paralelo; podem escorregar sem bloquear a 005.
4. T13 quando a VM estiver disponível.

## Cobertura dos critérios de aceite

| CA | Tarefas | CA | Tarefas |
| --- | --- | --- | --- |
| CA004-01 | T05 | CA004-12 | T12 |
| CA004-02 | T05 | CA004-13 | T07 |
| CA004-03 | T05 | CA004-14 | T03, T08 |
| CA004-04 | T05 | CA004-15 | T07 |
| CA004-05 | T06 | CA004-16 | T07 |
| CA004-06 | T01, T06 | CA004-17 | T06 |
| CA004-07 | T07 | CA004-18 | T10 |
| CA004-08 | T02, T09 | CA004-19 | T10 |
| CA004-09 | T11 | CA004-20 | T07 |
| CA004-10 | T10 | CA004-21 | T11 |
| CA004-11 | T01, T06 | | |

## Tarefas bloqueadas por dúvidas

| Tarefa | Dúvida | Efeito |
| --- | --- | --- |
| T07 | D004-12 | Volume de itens `media` e de diagnósticos da 005 |
| T13 | D004-06, D002-16 | Avaliação com dados e modelo reais |
| T07 | D004-10, D004-11 | Suposições; não bloqueiam |
| T05 | D004-03, D004-17 | Suposições; não bloqueiam |
| T04 | D004-09, D004-14 | Suposições; não bloqueiam |
| T12 | D004-01 | Limites padrão; não bloqueia |
