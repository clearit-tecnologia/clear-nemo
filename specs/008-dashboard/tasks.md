# Tarefas 008 — Dashboard

Status: **rascunho** · Spec: 008 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026 · Semana prevista na spec: 16/11 a 20/11 ·
demo 01/12: implementado em modo demonstração (ver adendo do plano)

**Pré-requisito:** nenhuma tarefa começa antes da aprovação da spec 008 e do plano 008. As
dependências de outros planos estão na coluna "Depende de / bloqueio" de cada tarefa.

Gerado a partir das seções 10 e 11 do `plan.md`. Se o plano mudar, regenere este arquivo; não
edite as tarefas à mão sem atualizar o plano (constituição, regra de processo 6).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `008-T00: ...`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- Nenhum teste usa LLM real, portal real, tenant real ou canal real (Teams/e-mail): use os
  adaptadores `fixo`, os servidores falsos e o relógio injetável dos planos 001, 002 e 010.
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.

## Ordem e calendário (do plano)

Um commit por tarefa, em pt-BR, com teste junto (`008-Tnn: …`). Nada começa antes da aprovação da spec 008 e deste plano.
**Calendário.** A semana de 16 a 20/11 tem 006, 008, 009 e a fase B da 010. Proponho fazer T00 a T04 entre 10 e 13/11, sobre stubs; elas não dependem de 004 a 006. Se a 006 atrasar, a T11 escorrega para 23/11 sem bloquear o resto.

## Tarefas

### T00 — Contratos de leitura (§6.2) + stubs `tests/apoio/contratos_008.sql` + teste de contrato
- **Entrega / CA:** base
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** Revisão pelos planos 003–006

### T01 — Semeador de 12 meses (`painel dev semear`) + utilitário de medição
- **Entrega / CA:** RNF04 (base)
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T08 do 002

### T02 — Página do item + rota do original (sandbox) + macros `link_item` e `trecho_fonte`
- **Entrega / CA:** 08
- **Testes:**
  - CA008-08 (integração): Para cada bloco e página "Ver tudo", o teste extrai todos os itens exibidos e confere `href` para `/itens/{id}`. Em cada página de item: URL da fonte, hash da versão, data de captura e, se houver, link do diagnóstico. Complementar: captura e aviso do Princípio 1. O original responde com `nosniff` (e `sandbox` para HTML).
- **Depende de / bloqueio:** T05 do 001; T08 do 002

### T03 — Migração `NNNN_dashboard.sql` (`item_resumo`, funções `p_hoje`) + índices faltantes
- **Entrega / CA:** base
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T00; migrações de 003–006 (stubs até lá)

### T04 — Esqueleto do dashboard: grid, "Ir para o bloco", seções, abas do celular, `<details>`, `/painel/estado` + `atualizacao.js` sem renovar sessão
- **Entrega / CA:** 07, 09, 10
- **Testes:**
  - CA008-07 (integração + e2e): Todas as rotas GET da 008 (percorridas por `app.routes`) mostram "Atualizado em dd/mm/aaaa hh:mm (horário de São Paulo)" coerente com `coleta.ultima_atualizacao`; com uma fonte `com_falha`, o aviso aparece em todas.
  - CA008-09 (e2e): Playwright a 375 px (e 360 px): `document.scrollingElement.scrollWidth <= innerWidth` em `/`, nas páginas "Ver tudo" e na página do item; blocos legíveis (sem texto cortado por `overflow` oculto).
  - CA008-10 (e2e): `colorScheme: 'dark'` → atributo de tema escuro aplicado e tokens escuros; o botão de alternância troca para claro e a escolha persiste no recarregamento (cookie da 010).
- **Depende de / bloqueio:** T01/T02 da 010

### T05 — Bloco e página de saúde (`/coleta/saude`): fontes + falhas de processamento
- **Entrega / CA:** 07
- **Testes:**
  - CA008-07 (integração + e2e): Todas as rotas GET da 008 (percorridas por `app.routes`) mostram "Atualizado em dd/mm/aaaa hh:mm (horário de São Paulo)" coerente com `coleta.ultima_atualizacao`; com uma fonte `com_falha`, o aviso aparece em todas.
- **Depende de / bloqueio:** D008-07 (parte de processamento)

### T06 — Feeds Governo × Mercado: filtros, efeito e pendências, selo Congresso, ato oficial, paginação
- **Entrega / CA:** 02, 14, 15
- **Testes:**
  - CA008-02 (integração): Itens oficiais e complementares semeados. Cada id aparece só no feed do seu papel; todo item do Mercado tem o aviso "fonte complementar — não fundamenta diagnóstico" e o indicador "ato oficial encontrado/buscando" coerente com `item_pendente_ato_oficial`.
  - CA008-14 (integração): Diagnósticos aprovados com efeito `negativo` e `a_avaliar` (stub). O Feed Governo mostra "Negativo" e "A avaliar" em texto, as pendências do `a_avaliar` listadas, e `?efeito=a_avaliar` retorna só ele. Diagnóstico não aprovado não mostra efeito.
  - CA008-15 (integração): Proposição da Câmara com evento de aprovação em plenário (`relevante = true`). Só no Feed Mercado, com "Congresso — ainda não é norma", a situação (último evento) e o evento listado.
- **Depende de / bloqueio:** Contratos 004/005; D004-02, D008-08, D008-09

### T07 — Prioridades da semana + `/prioridades`
- **Entrega / CA:** 01
- **Testes:**
  - CA008-01 (integração): 2 itens `alta` na janela, 1 diagnóstico `aguardando_revisao` e 1 ação com prazo em 3 dias. O bloco "Prioridades da semana" tem os 4, na ordem do ADR-96 (verificada pela posição no HTML), com tipo e motivo. Unidade da função: atrasada antes de alta; empate por prazo.
- **Depende de / bloqueio:** D008-02, D008-05 (padrões assumidos)

### T08 — Cartões por tema + `/temas/{codigo}`
- **Entrega / CA:** 04
- **Testes:**
  - CA008-04 (integração): 3 itens com tema `split_payment` na janela (1 descartado). O cartão "Split payment" mostra **2**, o último item com link e o contador ligado a `/temas/split_payment`, que lista os mesmos 2.
- **Depende de / bloqueio:** D008-04 (padrão assumido)

### T09 — Linha do tempo + `/vigencias` + seção de vigência não identificada ligada à correção da 002
- **Entrega / CA:** 05
- **Testes:**
  - CA008-05 (integração): Vigências em 15/11/2026 e 01/12/2026 (`p_hoje` = 10/11/2026) + item `vigencia_nao_identificada`. Ordem cronológica, as duas na seção "Próximos 30 dias", o não identificado na seção própria com link de revisão (D008-07).
- **Depende de / bloqueio:** D008-07

### T10 — Zona Franca (mapa, sugestões pendentes, itens, alterações por capítulo)
- **Entrega / CA:** 03
- **Testes:**
  - CA008-03 (integração): Mapa versão 0 (stub 003) + item da Suframa. `/zona-franca` e o bloco listam ICMS, IPI, PIS e Cofins com o texto "Em dúvida" e o item da Suframa com link.
- **Depende de / bloqueio:** Contrato 003

### T11 — Bloco do plano de ação (ordem sugerida da 006, "Comece por aqui", "minhas ações")
- **Entrega / CA:** 06
- **Testes:**
  - CA008-06 (integração): Ações `a_fazer`, `em_andamento` (uma atrasada), `concluida`, `cancelada`. O bloco mostra status, responsável e prazo `dd/mm/aaaa`, "Atrasada" em texto e ícone, a ordem da `plano.ordem_sugerida()` (espiã: chamada, não recalculada) e "Comece por aqui" na primeira. "Minhas ações" filtra pelo `ator_id`.
- **Depende de / bloqueio:** **Plano/entrega 006**

### T12 — Bloco Descartados (contagem, sinalizações pendentes, link para a aba da 004)
- **Entrega / CA:** spec §5.1-7
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** Contrato 004

### T13 — `Exportavel` de itens; varreduras de R$ e de `leitura` em todas as rotas
- **Entrega / CA:** 11, 12
- **Testes:**
  - CA008-11 (integração): Semeador com "R$" em trechos de norma, em título de manchete e em ementa. Varredura de todas as rotas GET (inclui `/chat` quando a 007 existir), removendo `.trecho-fonte`: 0 ocorrências. Teste negativo: R$ injetado fora da marcação → falha.
  - CA008-12 (integração): Sessão `leitura`: o HTML de `/` e das páginas "Ver tudo" não tem `form[method=post]` nem botões ou links de decisão (exceções: Sair e tema); as sinalizações de Descartados aparecem sem "Confirmar/Reclassificar". O POST direto às rotas das features → 403 (010).
- **Depende de / bloqueio:** T01 do 010

### T14 — Acessibilidade e celular: axe, teclado, 360/375 px, dois temas
- **Entrega / CA:** 09, 10, 13
- **Testes:**
  - CA008-09 (e2e): Playwright a 375 px (e 360 px): `document.scrollingElement.scrollWidth <= innerWidth` em `/`, nas páginas "Ver tudo" e na página do item; blocos legíveis (sem texto cortado por `overflow` oculto).
  - CA008-10 (e2e): `colorScheme: 'dark'` → atributo de tema escuro aplicado e tokens escuros; o botão de alternância troca para claro e a escolha persiste no recarregamento (cookie da 010).
  - CA008-13 (e2e): axe (wcag2a, wcag2aa, wcag21a, wcag21aa) em `/`, nas páginas "Ver tudo" e na página do item, nos dois temas: 0 violações. Teclado: Tab percorre os blocos, o `<details>` abre com Enter e Espaço, o foco fica visível (contraste ≥ 3:1) e as abas do celular são operáveis.
- **Depende de / bloqueio:** T12 da 010

### T15 — Desempenho com 12 meses; ajuste de índices; decisão sobre visão materializada (ADR-91)
- **Entrega / CA:** RNF04
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T01, T03

## Cobertura dos critérios de aceite

| CA | Tarefas |
| --- | --- |
| CA008-01 | T07 |
| CA008-02 | T06 |
| CA008-03 | T10 |
| CA008-04 | T08 |
| CA008-05 | T09 |
| CA008-06 | T11 |
| CA008-07 | T04, T05 |
| CA008-08 | T02 |
| CA008-09 | T04, T14 |
| CA008-10 | T04, T14 |
| CA008-11 | T13 |
| CA008-12 | T13 |
| CA008-13 | T14 |
| CA008-14 | T06 |
| CA008-15 | T06 |

## Tarefas com dependência ou bloqueio

| Tarefa | Depende de / bloqueio |
| --- | --- |
| T00 | Revisão pelos planos 003–006 |
| T01 | T08 do 002 |
| T02 | T05 do 001; T08 do 002 |
| T03 | T00; migrações de 003–006 (stubs até lá) |
| T04 | T01/T02 da 010 |
| T05 | D008-07 (parte de processamento) |
| T06 | Contratos 004/005; D004-02, D008-08, D008-09 |
| T07 | D008-02, D008-05 (padrões assumidos) |
| T08 | D008-04 (padrão assumido) |
| T09 | D008-07 |
| T10 | Contrato 003 |
| T11 | **Plano/entrega 006** |
| T12 | Contrato 004 |
| T13 | T01 do 010 |
| T14 | T12 da 010 |
| T15 | T01, T03 |
