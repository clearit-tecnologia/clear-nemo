# Tarefas 008 — Dashboard

Status: **aprovado em 15/12/2026** (Kaike) · Spec: 008 (aprovada) · Plano: `plan.md` (aprovado) · Constituição: v1.2 ·
Data: 15/12/2026 · Prazo: até 23/12/2026 ·
demo 01/12: validação demonstrativa, não corresponde à versão final nem ao MVP

**Pré-requisito:** aprovação da spec 008 e do plano 008 atendida em 15/12/2026. As tarefas continuam
podendo estar bloqueadas por dependências de outras specs, listadas na coluna "Depende de / bloqueio" de cada uma.

Gerado a partir das seções 10 e 11 do `plan.md` (v2). Substitui a versão de 29/10/2026, que seguia o plano
anterior (Jinja2 e funções SQL). Se o plano mudar, regenere este arquivo; não edite as tarefas à mão sem
atualizar o plano (constituição, regra de processo 6).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `008-T01: ...`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- Nenhum teste usa LLM real, portal real, tenant real ou canal real (Teams/e-mail): use os
  adaptadores `fixo`, os servidores falsos e o relógio injetável dos planos 001, 002 e 010.
- A interface oficial é o React (`web/`) sobre a API `/api` (ADR-100). Toda regra fica no Python; o React não
  calcula ordem, janela nem contagem. Nenhuma funcionalidade nova nas telas Jinja2.
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.

## Ordem (do plano)

Um commit por tarefa, em pt-BR, com teste junto. Nada começa antes da aprovação da spec 008 e deste plano.
Prioridade: T01, T03 a T07, T10 e T13 primeiro (sem bloqueio). A T02 espera o campo de substituição,
que o Vinicius cria na 005. A T08 fecha o React e a T12 remove o Jinja2 por último.

Janela e ordem das Prioridades (D008-02 e D008-05) foram validadas pelo fiscal em 15/12/2026. A T01 tira o
marcador `PRESUMIDO(fis-d008)` do código e o selo da tela.

## Tarefas

### T01 — `/api/estado` sem renovar a sessão; teste de R$ removendo todo `.trecho-fonte`; sem o selo de presumido
- **Entrega / CA:** 01 (selo), 11; ADR-94, ADR-95
- **Testes:**
  - CA008-11 (integração + React): semeador com "R$" em trechos de norma, em título de manchete e em ementa.
    Varredura de todas as rotas GET e das respostas da API, removendo **todo** elemento com a classe
    `trecho-fonte` (`span`, `q`, `blockquote`, `figure`) com lxml: 0 ocorrências. Teste negativo: R$ fora da
    marcação → falha. O teste do React (`web/src/testes/sem-reais.test.tsx`) segue a mesma regra.
  - Sem CA: chamar `/api/estado` não altera `ultimo_uso_em` da sessão (D010-03).
  - D008-02 e D008-05 validadas pelo fiscal (15/12/2026): as Prioridades (Jinja2 e React) não têm mais
    `data-presumido="fis-d008"` nem o selo; `PRESUMIDO(fis-d008)` some de `dashboard/servico.py` (o teste
    `test_dashboard_administradora` passa a conferir a ausência). Saiu da T02, que está bloqueada.
- **Depende de / bloqueio:** —

### T02 — Prioridades: ordem da 006 entre ações, diagnóstico substituto com selo, página `/prioridades`
- **Entrega / CA:** 01, 21; ADR-96
- **Testes:**
  - CA008-01 (unidade + integração): 2 itens `alta` com data de referência nos próximos 7 dias, 1 diagnóstico
    aguardando revisão, 1 ação vencendo em 3 dias e 1 ação atrasada → os 5 nas Prioridades, a atrasada primeiro e
    os demais por prazo, relevância e data de criação, cada um com o tipo e o motivo da posição.
  - CA008-21 (unidade + integração): 3 ações abertas na janela (1 atrasada) e 1 diagnóstico que substitui outro,
    aguardando revisão → as ações na mesma ordem relativa do bloco "Plano de ação" (`ordem_sugerida()` da 006,
    espiã: chamada, não recalculada); o diagnóstico logo depois das atrasadas, com o selo "substitui diagnóstico
    anterior". Diagnóstico que aponta para um anterior não aprovado nem ajustado → ordem comum, sem selo
    (D006-28).
  - `/prioridades` lista o mesmo conteúdo do bloco, sem o limite de 15.
- **Depende de / bloqueio:** marca `substitui_diagnostico_id` (uuid, opcional, aponta para o diagnóstico anterior do mesmo item) em `diagnostico.vigente`/`situacao` e no payload de `diagnostico.gerado`
  (D008-12; formato combinado em 15/12/2026), criado na 005 pelo Vinicius (D006-29, combinado com a Ágatha em 15/12/2026)

### T03 — Feeds: filtros por efeito, fonte e relevância; selo Congresso e evento de tramitação
- **Entrega / CA:** 02, 14, 15, 22
- **Testes:**
  - CA008-02 (integração): itens oficiais e complementares → cada id só no feed do seu papel; todo item do
    Mercado com o aviso "fonte complementar — não fundamenta diagnóstico" e o indicador "ato oficial
    encontrado / buscando".
  - CA008-14 (integração): diagnósticos aprovados com efeito `negativo` e `a_avaliar` → o Feed Governo mostra o
    efeito em texto, as pendências do `a_avaliar`, e `?efeito=a_avaliar` devolve só ele. Diagnóstico não
    aprovado não mostra efeito.
  - CA008-15 (integração): proposição da Câmara com evento de aprovação em plenário → só no Feed Mercado, com
    "Congresso — ainda não é norma", a situação e o evento.
  - CA008-22 (integração + React): itens de duas fontes, `alta` e `media` → filtrar por uma fonte e por `alta`
    mostra só os `alta` daquela fonte, nos dois feeds; `/api/feed` aceita `fonte`, `relevancia` e `efeito`.
- **Depende de / bloqueio:** —

### T04 — Cartões por tema: diagnósticos pendentes por tema; contagem leva à lista
- **Entrega / CA:** 04, 20
- **Testes:**
  - CA008-04 (integração): 3 itens `split_payment` (1 descartado) → o cartão mostra 2 e o último item com link;
    um cartão por tema do Perfil vigente; tema novo do Perfil vira cartão; sem novidades em 7 dias → recolhido.
  - CA008-20 (integração + React): clicar na contagem do cartão lista os mesmos itens, cada um com link para
    fonte, versão e data de captura.
- **Depende de / bloqueio:** —

### T05 — Linha do tempo + `/vigencias`
- **Entrega / CA:** 05
- **Testes:**
  - CA008-05 (integração): vigências em 15/11 e 01/12/2026 (hoje = 10/11/2026) e 1 item com vigência não
    identificada → ordem cronológica, as duas em "Próximos 30 dias" e o não identificado em seção própria,
    com link para a revisão da 002.
- **Depende de / bloqueio:** —

### T06 — Blocos Zona Franca, Plano de ação e Descartados
- **Entrega / CA:** 03, 06; spec §5.1 item 7
- **Testes:**
  - CA008-03 (integração): Mapa versão 0 (003) + item da Suframa → o bloco lista ICMS, IPI, PIS e Cofins com
    "Em dúvida" e o item da Suframa com link.
  - CA008-06 (integração): ações `a_fazer`, `em_andamento` (uma atrasada), `concluida` e `cancelada` → status,
    responsável, prazo `dd/mm/aaaa`, "Atrasada" em texto e ícone, a ordem da `ordem_sugerida()` da 006 (espiã) e
    "Comece por aqui" na primeira; "minhas ações" filtra pela usuária. O filtro por status fica na tela de ações;
    filtro por área fora do MVP (Kaike, 15/12/2026).
  - Descartados: bloco recolhido mostra a contagem e as sinalizações de prazo (spec 004 §5.4), com link para a
    aba da 004; sem botões de decisão para `leitura`.
- **Depende de / bloqueio:** contratos 003, 004 e 006 (existem)

### T07 — Rota do original arquivado em sandbox
- **Entrega / CA:** 08; ADR-92
- **Testes:**
  - CA008-08 (integração): todo item de todo bloco e de toda página "Ver tudo" leva a `/itens/{id}`; a página
    mostra URL da fonte, hash da versão, data de captura e, se houver, o diagnóstico.
    `GET /itens/{id}/versoes/{versao_id}/original` confere que a versão é do item (senão 404), responde com
    `nosniff` e, para HTML, com CSP `sandbox` e como anexo.
- **Depende de / bloqueio:** —

### T08 — Blocos que faltam no React: Zona Franca, linha do tempo, plano de ação, descartados, `/prioridades` e `/vigencias`
- **Entrega / CA:** 03, 05, 06 (no React)
- **Testes:** os testes de integração de T02, T05 e T06 repetidos sobre a API, mais um teste de componente por
  bloco no React (renderiza o que a API devolve, sem recalcular ordem nem contagem).
- **Depende de / bloqueio:** T02, T05, T06

### T09 — Acessibilidade e celular no React
- **Entrega / CA:** 09, 10, 13; ADR-98
- **Testes:**
  - CA008-09 (e2e): Playwright a 375 px e 360 px: `document.scrollingElement.scrollWidth <= innerWidth` no
    início, nas páginas "Ver tudo" e na página do item; blocos legíveis.
  - CA008-10 (e2e): `colorScheme: 'dark'` → tema escuro; a alternância troca para claro e a escolha persiste no
    recarregamento.
  - CA008-13 (e2e): axe (wcag2a, wcag2aa, wcag21a, wcag21aa) no início, nas páginas "Ver tudo" e na página do
    item, nos dois temas: 0 violações. Teclado: Tab percorre os blocos, os recolhidos abrem com Enter e Espaço, o
    foco fica visível (contraste ≥ 3:1) e as abas do celular são operáveis.
- **Depende de / bloqueio:** — (refazer a verificação depois da T08)

### T10 — Semeador de 12 meses + medição
- **Entrega / CA:** 16 (base)
- **Testes:** `painel dev semear --meses 12` gera o volume de referência de forma determinística; o utilitário
  de medição registra o tempo de carregamento inicial e o p95 do servidor.
- **Depende de / bloqueio:** —

### T11 — Desempenho: índices nas features donas; decisão sobre visão materializada
- **Entrega / CA:** 16; ADR-91
- **Testes:**
  - CA008-16 (desempenho): 12 meses semeados, VM conforme a D002-16 → carregamento inicial em até 3 s em pelo
    menos 95% das medições; servidor p95 ≤ 1 s. Visão materializada só se falhar, sem mudar as rotas.
- **Depende de / bloqueio:** T10

### T12 — Remover as telas Jinja2 do dashboard (rotas, templates e testes)
- **Entrega / CA:** ADR-100
- **Testes:** as rotas Jinja2 do dashboard deixam de existir (`GET /` leva ao React); `/saude` continua como
  healthcheck do Compose; toda a suíte passa sem os testes removidos, com os CAs cobertos pela API e pelo React.
- **Depende de / bloqueio:** T08, T09, T13

### T13 — Testes de aceite dos blocos que a demo já implementou (API e React)
- **Entrega / CA:** 07, 12, 17, 18, 19, 23
- **Testes:**
  - CA008-07 (integração + e2e): todas as rotas GET e a API mostram "Atualizado em dd/mm/aaaa hh:mm (horário de
    São Paulo)" coerente com a última atualização; com uma fonte `com_falha`, o aviso aparece em todas.
  - CA008-12 (integração + e2e): sessão `leitura` → sem botões de decisão nem o cartão "Pendências de
    processamento"; POST direto às rotas das features → 403 (010).
  - CA008-17 (integração): 2 itens com vigência não identificada, 1 falha de extração e 1 fonte suspensa →
    cada contagem no cartão de pendências leva à lista correspondente (só administradoras).
  - CA008-18 (integração): 1 item `alta` avaliado e 1 em avaliação → os dois no Feed Governo, o segundo com o
    selo "em avaliação", e só o primeiro na contagem de `alta`.
  - CA008-19 (integração): 3 itens de linha de base e 1 `alta` novo → o feed mostra o novo e "Linha de base (3
    itens)" recolhido; a linha de base fica fora das Prioridades e dos cartões.
  - CA008-23 (integração + React): 2 itens `alta` novos e 1 ação vencendo desde a última visita → uma frase para
    cada, sem R$, cada uma com link para o item ou a ação.
- **Depende de / bloqueio:** —

## Cobertura dos critérios de aceite

| CA | Tarefas |
| --- | --- |
| CA008-01 | T01 (selo), T02 |
| CA008-02 | T03 |
| CA008-03 | T06, T08 |
| CA008-04 | T04 |
| CA008-05 | T05, T08 |
| CA008-06 | T06, T08 |
| CA008-07 | T13 |
| CA008-08 | T07 |
| CA008-09 | T09 |
| CA008-10 | T09 |
| CA008-11 | T01 |
| CA008-12 | T13 |
| CA008-13 | T09 |
| CA008-14 | T03 |
| CA008-15 | T03 |
| CA008-16 | T10, T11 |
| CA008-17 | T13 |
| CA008-18 | T13 |
| CA008-19 | T13 |
| CA008-20 | T04 |
| CA008-21 | T02 |
| CA008-22 | T03 |
| CA008-23 | T13 |

## Tarefas com dependência ou bloqueio

| Tarefa | Depende de / bloqueio |
| --- | --- |
| T02 | `substitui_diagnostico_id` na 005 (Vinicius, D006-29) |
| T06 | contratos 003, 004 e 006 (existem) |
| T08 | T02, T05, T06 |
| T11 | T10 |
| T12 | T08, T09, T13 |
