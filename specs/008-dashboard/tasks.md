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
Prioridade: T01, T03 a T07, T10 e T13 primeiro (sem bloqueio). A T02 usa o campo de substituição que o Vinicius
criou na 005 (T13 da 005, em 16/12/2026; o commit da T02 vem depois do dela). A T08 fecha o React e a T12 remove o
Jinja2 por último.

Janela e ordem das Prioridades (D008-02 e D008-05) foram validadas pelo fiscal em 15/12/2026. A T01 tira o
marcador `PRESUMIDO(fis-d008)` do código e o selo da tela.

## Tarefas

### T01 — `/api/estado` sem renovar a sessão; teste de R$ removendo todo `.trecho-fonte`; sem os presumidos já decididos
- **Entrega / CA:** 01 (selo), 11, 23 (janela); ADR-94, ADR-95
- **Testes:**
  - CA008-11 (unidade + integração + React): "R$" injetado no título de um item; nas páginas da 008 (início, feed
    e item) e nas respostas da API da 008, removendo **todo** elemento `.trecho-fonte` (`span`, `q`,
    `blockquote`, `figure`) com o `html.parser` da biblioteca padrão (`tests/apoio/texto_sistema.py`): o literal
    aparece, mas 0 ocorrências no texto do sistema (inclui `aria-label`, `title`, `alt`). Teste negativo: R$ fora
    da marcação → detectado (`tests/unidade/test_texto_sistema.py`). O teste do React
    (`web/src/testes/sem-reais.test.tsx`) já segue a mesma regra.
  - Sem CA (D010-03): 28 min só de `/api/estado` (a cada 2 min) não alteram `ultimo_uso_em`, e a sessão expira aos
    30 min sem uso real; `/api/sessao` continua renovando.
  - Janela do Resumo do dia definida (Kaike, 15/12/2026): `PRESUMIDO(prod-resumo-janela)` sai do código, das
    fixtures da API e do rodapé da tela de início.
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
- **Implementação (16/12/2026):** a 008 chama `revisao.ordem.ordenar` com a configuração da 006 e só redistribui as
  ações nas posições que o ADR-96 deu a elas; se a 006 recusar os dados, vale só o ADR-96 (com log). Campo
  `substitui_anterior` na linha (API e telas). `GET /api/prioridades` já entrega a lista completa para o React; a
  tela React de `/prioridades` fica na T08. Contrato OpenAPI e `tipos.ts` regenerados.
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
- **Implementação (16/12/2026):** filtros e dados novos em `relevancia.consultas` (código da 004, só acréscimos
  com padrão `None`): efeito e pendências só do diagnóstico aprovado ou ajustado; "ato oficial encontrado" pelo
  `coleta.vinculo`; Congresso pela `coleta.evento_tramitacao`. `efeito` no Mercado → 422 na API e ignorado na tela.
  As sementes da demo não têm proposição: o CA008-15 é testado criando uma proposição da Câmara com tramitação no
  teste; uma proposição na semente da 008 fica para quando a suíte rodar (a semente da 004 só aceita documento e
  manchete).
- **Depende de / bloqueio:** —

### T04 — Cartões por tema: diagnósticos pendentes por tema; contagem leva à lista
- **Entrega / CA:** 04, 20
- **Testes:**
  - CA008-04 (integração): 3 itens `split_payment` (1 descartado) → o cartão mostra 2 e o último item com link;
    um cartão por tema do Perfil vigente; tema novo do Perfil vira cartão; sem novidades em 7 dias → recolhido.
  - CA008-20 (integração + React): clicar na contagem do cartão lista os mesmos itens, cada um com link para
    fonte, versão e data de captura.
- **Implementação (16/12/2026):** a contagem levava ao feed do Governo filtrado pelo tema, sem a janela de 7 dias e
  sem o Mercado: a lista não batia com o número. Agora leva a `/temas/{codigo}` (e `/api/temas/{codigo}`, tela
  React `/app/temas/{codigo}`), com o mesmo filtro da contagem; "Ver no feed" continua indo ao feed. Versão = última
  `coleta.documento_versao` do item (notícia e proposição não têm documento). Os diagnósticos pendentes por tema já
  estavam no cartão (demo).
- **Depende de / bloqueio:** —

### T05 — Linha do tempo + `/vigencias`
- **Entrega / CA:** 05
- **Testes:**
  - CA008-05 (integração): vigências em 15/11 e 01/12/2026 (hoje = 10/11/2026) e 1 item com vigência não
    identificada → ordem cronológica, as duas em "Próximos 30 dias" e o não identificado em seção própria,
    com link para a revisão da 002.
- **Implementação (16/12/2026):** bloco "Linha do tempo de vigências" no Dashboard (próximos 30 dias, até 10 datas,
  e até 5 itens sem vigência, com as contagens) e página completa `/vigencias` (`GET /api/vigencias`) com as seções
  "Entraram em vigor nos últimos 30 dias", "Próximos 30 dias", "Depois" e "Vigência não identificada". Fonte:
  `classificacao.datas_vigentes` e `classificacao.fila_revisao` da 002, só itens oficiais fora da linha de base e
  sem os descartados (`nao_se_aplica`); todos os tipos de data da 002 (vigência, homologação, produção, prazo), com
  o trecho literal da fonte. Ordem: data, tipo, título, item. **Lacuna:** a fila de revisão da 002 não tem tela;
  o link do item sem vigência vai ao item (`/itens/{id}`). O CA008-05 com as datas exatas (15/11 e 01/12, hoje =
  10/11) está no teste de unidade da montagem; a integração usa a semente da 008 (vigência em +3 dias e um item
  sem vigência). O React do bloco e de `/vigencias` fica na T08.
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
- **Implementação (16/12/2026):** três blocos no Dashboard (Jinja e `GET /api/dashboard`), só leitura.
  - Zona Franca / Suframa: Mapa vigente pela `referencia.mapa.mapa_vigente` (status e base legal, link para o
    benefício), sugestões de status pendentes da 003 (a decisão fica em `/mapa`), itens da trilha e alterações da
    LC 214 por capítulo (`natureza = 'alteracao_capitulo'`), no mesmo recorte da aba `zona_franca` do feed da 004,
    sem descartados e sem linha de base. **Desvio do plano:** a tela do feed só aceita Governo e Mercado, então a
    contagem leva a uma lista própria da 008, `/zona-franca` (`GET /api/zona-franca`), sem mexer no código da 004.
  - Plano de ação: lista da 006 (`revisao.consultas.acoes`, que chama `revisao.ordem.ordenar`); a 008 não
    reordena, só corta em 8 e conta por status. Atrasada = situação `atrasada` ou `escalar` da 006, em texto e
    ícone. "Minhas ações" = ações em que a pessoa logada é a acompanhante (`acompanhante = ator`); no Jinja,
    `/?acoes=minhas`; na API vem em `plano_acao.minhas`.
  - Descartados: recolhido (`<details>`), com a contagem, as sinalizações de prazo mais urgentes (até 5) e o link
    para `/relevancia/descartados`; sem formulário nem botão. Os nomes dos esquemas são `ResumoDescartados` e
    `SinalizadoResumo` (o `Descartados` da API é o da tela da 004).
  - O React dos três blocos fica na T08.
- **Depende de / bloqueio:** contratos 003, 004 e 006 (existem)

### T07 — Rota do original arquivado em sandbox
- **Entrega / CA:** 08; ADR-92
- **Testes:**
  - CA008-08 (integração): todo item de todo bloco e de toda página "Ver tudo" leva a `/itens/{id}`; a página
    mostra URL da fonte, hash da versão, data de captura e, se houver, o diagnóstico.
    `GET /itens/{id}/versoes/{versao_id}/original` confere que a versão é do item (senão 404), responde com
    `nosniff` e, para HTML, com CSP `sandbox` e como anexo.
- **Implementação (16/12/2026):**
  - Rota `GET /itens/{id}/versoes/{versao_id}/original` (`web/rotas/original.py`): versão de documento de outro
    item → 404; conteúdo conferido pelo hash no armazenamento (ausente ou divergente → 404 e log). Só PDF, texto
    puro e imagens rasterizadas abrem na aba; HTML e qualquer outro tipo (SVG, XML…) vão como anexo com CSP
    `sandbox; default-src 'none'`. `nosniff` e `no-store` sempre.
  - Página do item (Jinja e React) e `GET /api/itens/{id}` ganham a seção "Documento arquivado e diagnóstico":
    cada versão com número, data de captura, hash SHA-256, o original e o endereço na fonte, mais o diagnóstico
    vigente com o estado da revisão e o link (`dashboard/origem.py`; campo `origem` no `DetalheItem`).
  - **Código de outras specs:** a rota e o template da página do item são da 004 (só acréscimos: o contexto
    `origem_item` e um `include`); o middleware de segurança é da 010: quando a rota já define uma CSP, a
    padrão passa a ser somada (o navegador aplica as duas), em vez de sobrescrever a da rota.
  - As sementes não arquivam documento: o teste de integração arquiva duas versões (PDF e HTML). (Desde a T14, a
    semente arquiva o original fictício dos itens oficiais; o teste arquiva mais um documento.)
- **Depende de / bloqueio:** —

### T08 — Blocos que faltam no React: Zona Franca, linha do tempo, plano de ação, descartados, `/prioridades` e `/vigencias`
- **Entrega / CA:** 03, 05, 06 (no React)
- **Testes:** os testes de integração de T02, T05 e T06 repetidos sobre a API, mais um teste de componente por
  bloco no React (renderiza o que a API devolve, sem recalcular ordem nem contagem).
- **Implementação (16/12/2026):** `web/src/componentes/BlocosPainel.tsx` (linha do tempo, Zona Franca, plano de
  ação com o filtro "Minhas ações" em botões `aria-pressed`, descartados recolhido) no Painel; "Ver todas as N
  prioridades" quando o bloco corta; telas `/app/prioridades`, `/app/vigencias` e `/app/zona-franca`
  (`PrioridadesPagina`, `Vigencias`, `ZonaFrancaPagina`) e o mapeamento das rotas do servidor em
  `util/rotas.ts`. Fixtures novas `pagina_prioridades.json`, `vigencias.json` e `zona_franca.json` (validadas em
  `test_api_contrato.py`). Testes de componente em `painel.test.tsx` (8, com axe nas três páginas). A API é a
  mesma das T02, T05 e T06: os testes de integração delas já cobrem `/api/prioridades`, `/api/vigencias` e
  `/api/zona-franca`.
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
- **Implementação (16/12/2026):** `tests/e2e/test_dashboard_a11y.py` (marker `e2e` no `pyproject.toml`): sobe o
  servidor num banco próprio a partir do template (sementes 006 e 008), entra por login de verdade e roda os três
  critérios no Chromium sobre `/app/painel`, `/app/prioridades`, `/app/vigencias`, `/app/zona-franca` e a página de
  um item; o axe vem de `web/node_modules/axe-core` e o teste falha se o build da SPA estiver mais velho que
  `web/src`. Revisão do CSS a 360 px sem ponto de estouro; contraste do estado pressionado dos botões
  (`--cor-primario-fundo`) entrou em `contraste.test.ts`. Ainda não rodou: o Playwright chega com a T12 da 010 e
  a suíte Python depende do acesso ao Python 3.12; sem o Playwright os testes são pulados (`importorskip`).
- **Decisão do Kaike (17/12/2026):** as verificações no navegador (Playwright, 010-T12) vão para a **próxima entrega**. CA008-09, 10 e 13 em e2e ficam escritos e pulados até lá.
- **Depende de / bloqueio:** — (refazer a verificação depois da T08); para rodar: Playwright (010-T12) e Python

### T10 — Semeador de 12 meses + medição
- **Entrega / CA:** 16 (base)
- **Testes:** `painel dev semear --meses 12` gera o volume de referência de forma determinística; o utilitário
  de medição registra o tempo de carregamento inicial e o p95 do servidor.
- **Implementação (16/12/2026):**
  - `painel dev semear [--meses 12] [--oficiais-por-dia 40] [--complementares-por-dia 15] [--hoje]`
    (`src/painel/dev/{volume.py,volume.sql}`): SQL de massa numa transação, só dev/demo. Grava coleta,
    classificação, vigências, relevância, vínculos, tramitação, diagnóstico (IA fixa, selo "demo"), revisão,
    ações e evidências. Os ids e as escolhas vêm de md5 de chaves estáveis, então é determinístico; a segunda
    rodada não grava nada. Volume padrão: o da D008-14 (decidida em 16/12/2026).
  - No fim, `ANALYZE` como `painel_migracao`. Sem estatísticas, ler o feed inteiro levou 14,7 s; com elas,
    0,1 s. Sem o papel, o comando avisa para rodar antes de medir.
  - `painel dev medir --usuario U [--url] [--vezes 30] [--saida x.json] [--sem-navegador]`
    (`src/painel/dev/medicao.py`): p50, p95 e máximo de `/api/dashboard` e `/app/painel` com sessão de verdade;
    com o Playwright, também o carregamento inicial no Chromium (aba nova, até "Prioridades da semana"
    aparecer). Veredito do CA008-16: "atende", "não atende" (sai com 1) ou "não medido" (sem navegador).
  - Verificado num PostgreSQL 16 descartável com as 22 migrações: 12 meses com o papel `painel_app`
    (14.355 itens, 1.610 diagnósticos, 2.554 ações) em cerca de 19 s. Dois bancos novos saíram idênticos, com
    a sessão em UTC e em São Paulo; parâmetro inválido desfaz tudo.
  - Testes: `tests/integracao/test_dev_volume.py` (novo, ainda não rodou: falta Python) e
    `tests/unidade/test_dev_medicao.py` (7 ok com stubs). A medição de verdade fica para a T11.
- **Depende de / bloqueio:** — (rodar a medição: Python liberado; o carregamento no navegador precisa do
  Playwright, 010-T12)

### T11 — Desempenho: índices nas features donas; decisão sobre visão materializada
- **Entrega / CA:** 16; ADR-91
- **Testes:**
  - CA008-16 (desempenho): 12 meses semeados, VM conforme a D002-16 → carregamento inicial em até 3 s em pelo
    menos 95% das medições; servidor p95 ≤ 1 s. Visão materializada só se falhar, sem mudar as rotas.
- **Implementação (16/12/2026):**
  - Medição: o serviço real do dashboard rodou contra um PostgreSQL 16 descartável com 12 meses do semeador
    (D008-14) mais 44.675 trabalhos concluídos na fila, numa máquina de 16 vCPU e 60 GB (comparável à D002-16).
    Cada consulta foi medida com `EXPLAIN ANALYZE`.
  - Causas: `DISTINCT ON` nas visões `vigente` (o planejador estimava ~1 linha e varria `coleta.item` a cada
    linha); `LEFT JOIN LATERAL` do feed calculado em toda linha; `em_avaliacao` e a situação da classificação
    lendo o histórico inteiro de `nucleo.trabalho`, que não tem expurgo.
  - `migracoes/0023_leitura_dashboard.sql` muda a forma de `relevancia.vigente` e `relevancia.feed` (004) e de
    `classificacao.vigente` e `classificacao.item_situacao` (002), sem mudar colunas nem resultado. Equivalência
    conferida linha a linha (md5 das 8 visões afetadas) e coberta por `tests/integracao/test_leitura_dashboard.py`,
    que compara com as definições antigas escritas por extenso.
  - Tempo de banco, antes → depois: página inicial 1.457 → 720 ms; `/prioridades` 301 → 121 ms; `/vigencias`
    226 → 106 ms; `/zona-franca` 178 → 119 ms. Nenhuma consulta passa de 70 ms.
  - Decisão do ADR-91: sem visão materializada e sem índice novo. As consultas da própria 008 ficaram como
    estavam (as variantes testadas não ganharam).
  - O semeador (T10) passou a gravar a fila já processada (3 trabalhos por item e 1 por diagnóstico); sem isso a
    medição saía otimista.
  - Medição do servidor (17/12/2026, `painel dev medir --sem-navegador`, 30 vezes, banco com 12 meses no volume
    da D008-14, migrações até a 0030): `/api/dashboard` p50 0,771 s, p95 0,854 s, máx. 0,902 s; `/app/painel`
    p95 0,010 s. Servidor dentro de 1 s no p95. Falta só a parte do navegador (carregamento ≤ 3 s), que depende do
    Playwright (010-T12).
  - **Decisão do Kaike (17/12/2026):** as verificações no navegador (Playwright, 010-T12) vão para a **próxima entrega**. O carregamento ≤ 3 s no navegador fica para essa entrega; nesta, vale a medição do servidor.
- **Depende de / bloqueio:** T10. OK dos donos para a 0023 dados em 16/12/2026: Rachel (004) e Kaike (002).

### T12 — Remover as telas Jinja2 do dashboard (rotas, templates e testes)
- **Entrega / CA:** ADR-100
- **Testes:** as rotas Jinja2 do dashboard deixam de existir (`GET /` leva ao React); `/saude` continua como
  healthcheck do Compose; toda a suíte passa sem os testes removidos, com os CAs cobertos pela API e pelo React.
- **Depende de / bloqueio:** T08, T09, T13
- **Resultado (16/12/2026):**
  - `GET /`, `/prioridades`, `/vigencias`, `/zona-franca`, `/temas/{codigo}` e `/pendencias/{tipo}` só
    redirecionam (303) para a tela equivalente em `/app`, com a mesma consulta. Os endereços continuam válidos
    para favoritos, links de alerta e os `href` da API, e exigem sessão como antes.
  - Saíram os templates `dashboard/*`, exceto `_origem_item.html`, que a página do item (`/itens/{id}`, da 004)
    ainda inclui. `/feed` e `/itens/{id}` continuam em Jinja2: são telas da 004.
  - Os testes de integração do dashboard passaram a ler a API (`/api/dashboard`, `/api/prioridades`, ...). Os
    testes de sessão de `test_web_acesso.py` usam `/feed` no lugar de `/`.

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
- **Resultado (16/12/2026):** `tests/integracao/test_dashboard_aceite.py` (um teste por CA, pela API, com os
  cenários montados no banco) e `web/src/testes/painel.test.tsx`.
  - CA008-17 tinha uma lacuna: só as fontes tinham destino. Agora toda linha do cartão leva à lista dos itens que
    a compõem: `GET /api/pendencias/{tipo}` (só administradoras; 403 para leitura) e a tela
    `/app/pendencias/:tipo`. O tamanho da lista é igual à contagem do cartão.
  - CA008-07 e CA008-12 em e2e: o CA008-12 já está em `tests/e2e/test_dashboard_a11y.py`; o "Atualizado em" em
    e2e fica para a próxima entrega, com o Playwright (010-T12; Kaike, 17/12/2026). Pela API, todas as rotas da 008 conferem o aviso.

### T14 — Visualizador do texto extraído e originais fictícios na semente (`PRESUMIDO(fis-d008-visualizador-texto)`)
- **Entrega / CA:** 08 (D008-15, presumida em 20/12/2026, para validação do fiscal); ADR-92
- **Testes:** `tests/integracao/test_item_texto.py`: texto do documento e do capítulo (LC 214: capítulo do
  item-capítulo, documento do item-pai) → 200 só com texto puro; extração ou versão de outro item → 404; arquivo
  ausente ou corrompido → 404 com log; sem `VER` → 403; sem sessão → 401; a semente cria documento + versão 1 de
  cada item oficial fictício, extrai dele e o original responde 200.
- **Implementação (20/12/2026):** `GET /api/itens/{id}/texto?extracao=|?versao=` (`dashboard/texto.py`; sem
  parâmetro, o texto vigente do item, o mesmo da classificação); `GET /api/itens/{id}` ganha `url_documento`,
  `texto_href` e `origem.versoes[].texto_href`; a semente (`demo/originais.py`, etapas 003, 004 e 008) arquiva o
  original fictício (`text/plain`) com documento `https://demo.invalid/<fonte>/<slug>` e extração
  `origem_texto='documento'`. Base já semeada antes disso só ganha os originais se a demo for recriada.
- **Depende de / bloqueio:** — (tela do visualizador no React: front)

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
| CA008-08 | T07, T14 |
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
