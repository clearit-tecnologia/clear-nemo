# Tarefas 005 — Pré-diagnóstico da IA

Status: **rascunho** · Spec: 005 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026 · Semana prevista na spec: 09/11 a 13/11 ·
demo 01/12: implementado em modo demonstração (ver adendo do plano)

**Pré-requisito:** nenhuma tarefa começa antes da aprovação da spec 005 e do plano 005. As
dependências de outros planos estão na coluna "Depende de / bloqueio" de cada tarefa.

Gerado a partir das seções 10 e 11 do `plan.md`. Se o plano mudar, regenere este arquivo; não
edite as tarefas à mão sem atualizar o plano (constituição, regra de processo 6).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `005-T00: ...`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- Nenhum teste usa LLM real, portal real, tenant real ou canal real (Teams/e-mail): use os
  adaptadores `fixo`, os servidores falsos e o relógio injetável dos planos 001, 002 e 010.
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.

## Ordem e calendário (do plano)

Um commit por tarefa (`005-Tnn: ...`). Pré-requisitos: tarefas T00 a T08 do plano 004 (evento `relevancia.avaliada`, M1 a M4) e T00 a T06, T08, T12 e T16 do plano 002.

## Tarefas

### T00 — `NNNN_diagnostico.sql` + teste de catálogo
- **Entrega / CA:** base, CA010-06
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** 002 T08

### T01 — M6 (`repriorizar`)
- **Entrega / CA:** base
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** 002 T01

### T02 — Consumidor, pedido, prioridades e visão `buscar_ato_oficial`
- **Entrega / CA:** 02, 03
- **Testes:**
  - CA005-02 (integração): Eventos com `baixa` e `nao_se_aplica`: 0 pedidos e 0 trabalhos
  - CA005-03 (integração): Manchete complementar `alta`: 0 pedidos; item em `buscar_ato_oficial`; vínculo criado → sai da visão
- **Depende de / bloqueio:** 004 T05

### T03 — Schema e prompt v1, modelos pydantic, especialização, exemplos de contrato
- **Entrega / CA:** 15
- **Testes:**
  - CA005-15 (contrato): Exemplos válidos e inválidos (sem fundamento, com R$, campos faltando, `a_avaliar` sem pendência) por `validar_registro`; schema JSON = pydantic
- **Depende de / bloqueio:** —

### T04 — Montagem da entrada (janelas, diff, relacionados, contexto 003) + privacidade
- **Entrega / CA:** 11
- **Testes:**
  - CA005-11 (integração): Prompt renderizado com as fixtures da 003: nenhum CNPJ nem razão social; CNPJ no texto de norma sai como `[CNPJ]`
- **Depende de / bloqueio:** Leitores da 003 (fake)

### T05 — Validação P2 (etapas 1 a 6), `descarte`, falha definitiva
- **Entrega / CA:** 04, 05, 06, 12, 18, 19
- **Testes:**
  - CA005-04 (integração): `fixo` com `fundamento: []` (sem gramática): `descarte` com `sem_fundamento`, log WARN, 0 versões
  - CA005-05 (integração): Único trecho inexistente: trecho removido e saída descartada
  - CA005-06 (unidade + integração): "impacto estimado de R$ 120 mil" em `como_afeta`: `valor_monetario`; tabela de casos do detector (R$, %, "por cento", data e número de artigo não disparam)
  - CA005-12 (integração): Servidor falso estoura o timeout 3 vezes: 3 tentativas, `diagnostico.falhou` com `timeout`
  - CA005-18 (integração): `a_avaliar` com pendências: versão válida, efeito "A avaliar" e pendências no registro
  - CA005-19 (integração): `a_avaliar` sem pendências: `saida_invalida`, 2ª tentativa com temperatura 0,3 (M1)
- **Depende de / bloqueio:** T03; D005-05 (suposição)

### T06 — Regras por código: prazos, matriz, baixa confiança
- **Entrega / CA:** 07, 08, 22
- **Testes:**
  - CA005-07 (unidade): Vigência 01/01/2027 e −30 → 02/12/2026; sem vigência → `null` + `vigencia_pendente`
  - CA005-08 (unidade): Tabela da matriz (9 casos); urgência alta × esforço alto → nível configurado e justificativa com a regra
  - CA005-22 (integração): `confianca = 0,45` sem contorno jurídico: `baixa_confianca = true`, `requer_juridico = false`, versão gravada
- **Depende de / bloqueio:** D005-03 (suposição)

### T07 — Jurídico (categoria + termos + IA) e divergências
- **Entrega / CA:** 20, 21
- **Testes:**
  - CA005-20 (unidade + integração): `envolve = [revisao_preco_contrato_publico]` e IA `false`: `requer_juridico = true`, origem `regra`, divergência
  - CA005-21 (unidade + integração): "propor aditivo de reequilíbrio ao contrato" e `envolve` vazio: `true`, origem `termo`, divergência com o termo "aditivo"
- **Depende de / bloqueio:** D005-15 (suposição)

### T08 — Briefing (diff e template) e RN19
- **Entrega / CA:** 09, 10, 16, 17
- **Testes:**
  - CA005-09 (integração): NT v1.20 → v1.30 com `cClassTrib` alterado: `campos_afetados` vindos do diff, prazos de homologação e produção, `texto_pronto` em pt-BR
  - CA005-10 (integração): Item sem efeito em sistema, `fixo` com `null`: `briefing = null`, `tem_briefing = false`
  - CA005-16 (integração): NT com produção em 01/02/2027: ação `regra_rn19`, `fornecedor_sistema`, prazo 17/01/2027, briefing anexado, mesmo com `o_que_fazer` vazio da IA
  - CA005-17 (integração): Produção em 10 dias: prazo = data de geração, `rn19_prazo_esgotado = true`
- **Depende de / bloqueio:** 002 T16; D005-10, D005-11

### T09 — Tarefa `diagnostico.gerar` ponta a ponta + eventos + sugestões de benefício
- **Entrega / CA:** 01, 14
- **Testes:**
  - CA005-01 (integração): Item `alta` capturado às 10h00 (relógio); cadeia 002 → 004 → 005 com `fixo`: versão 1 válida criada antes das 11h00 e `situacao.estado_revisao = aguardando_revisao`
  - CA005-14 (integração): `beneficios_afetados` com IPI `extinto`: linha em `sugestao_beneficio`; status do mapa inalterado
- **Depende de / bloqueio:** T02 a T08

### T10 — M7 (SLA no vigia) + `diagnostico.atrasado`
- **Entrega / CA:** 13
- **Testes:**
  - CA005-13 (integração): Pedido das 10h00 sem diagnóstico; vigia às 11h05 (relógio): um `diagnostico.atrasado` com etapa; 2º ciclo sem repetição
- **Depende de / bloqueio:** 002 T03

### T11 — Serviços `solicitar_diagnostico` e `nova_versao_humana` + CLI
- **Entrega / CA:** base 006
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** 010 T05/T06

### T12 — Medição na VM (suíte `llm_real`): tempo por diagnóstico e cenários de lote; resultado anexado à D005-01
- **Entrega / CA:** SLA
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** 002 T18

### T13 — Marca de substituição: `substitui_diagnostico_id` (atualização de 16/12/2026)
- **Entrega / CA:** base 006 (CA006-20), 007, 008 (CA008-21), 009 (T18); plano, atualização de 16/12/2026
- **Testes:**
  - Integração: segundo diagnóstico do mesmo item → `substitui_diagnostico_id` = primeiro, em `situacao`,
    `vigente` e no payload de `diagnostico.gerado`; o primeiro fica nulo.
  - Integração: apontar para diagnóstico que não é do item → recusado (`P0002`) antes da FK.
- **Depende de / bloqueio:** — (aprovada pela Rachel, dona da spec 005, em 16/12/2026; commit com os testes
  passando). A T09 da 006, a T02 da 008 e a T18 da 009 esperam esta tarefa.

## Cobertura dos critérios de aceite

| CA | Tarefas |
| --- | --- |
| CA005-01 | T09 |
| CA005-02 | T02 |
| CA005-03 | T02 |
| CA005-04 | T05 |
| CA005-05 | T05 |
| CA005-06 | T05 |
| CA005-07 | T06 |
| CA005-08 | T06 |
| CA005-09 | T08 |
| CA005-10 | T08 |
| CA005-11 | T04 |
| CA005-12 | T05 |
| CA005-13 | T10 |
| CA005-14 | T09 |
| CA005-15 | T03 |
| CA005-16 | T08 |
| CA005-17 | T08 |
| CA005-18 | T05 |
| CA005-19 | T05 |
| CA005-20 | T07 |
| CA005-21 | T07 |
| CA005-22 | T06 |

## Tarefas com dependência ou bloqueio

| Tarefa | Depende de / bloqueio |
| --- | --- |
| T00 | 002 T08 |
| T01 | 002 T01 |
| T02 | 004 T05 |
| T04 | Leitores da 003 (fake) |
| T05 | T03; D005-05 (suposição) |
| T06 | D005-03 (suposição) |
| T07 | D005-15 (suposição) |
| T08 | 002 T16; D005-10, D005-11 |
| T09 | T02 a T08 |
| T10 | 002 T03 |
| T11 | 010 T05/T06 |
| T12 | 002 T18 |
| T13 | — (aprovada pela Rachel em 16/12/2026) |
