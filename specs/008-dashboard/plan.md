# Plano 008 — Dashboard

Status: **aprovado em 15/12/2026** (Kaike; v2, revisão de 15/12/2026) · Spec: 008 (aprovada) · Prazo: até 23/12/2026 · Constituição: v1.2 · Base: planos 001, 002 e 010 e o código da demo (`src/painel/dashboard/`, `src/painel/web/`, `web/`)

> **Sobre esta revisão.** Esta versão substitui o plano de 29/10/2026 e o adendo de 01/12/2026 (versão anterior
> no git, commit `0a04f39`). Ela parte do que a demo já implementou e incorpora as respostas e decisões da spec 008
> (D008-02 a D008-13), a marca "Nemo por ClearIT" (D008-03) e a ordem final da spec 006 (D006-13). O que segue em
> aberto está na §13. As tarefas definitivas (`tasks.md`) foram reescritas em 15/12/2026 a partir das §10 e §11.

## 0. O que mudou em relação à versão de 29/10

| Tema | Versão de 29/10 | Esta versão | Origem |
| --- | --- | --- | --- |
| Interface | Só Jinja2 no servidor (ADR-01 do plano 010 descartou SPA) | **React (`/app`) sobre a API `/api`**, interface oficial; as telas Jinja2 da demo saem quando o React cobrir todos os blocos (ADR-100) | Kaike, 15/12/2026 |
| Resumo do dia | — | Bloco 10 (DSH-12), como implementado na demo | Kaike, 15/12/2026 |
| Regras em SQL | Schema `dashboard` com funções `prioridades`, `linha_tempo`, `cartoes_tema` (ADR-99) | Consultas e regras em Python (`dashboard/consultas.py` e `servico.py`), com "hoje" explícito; a 009 reusa o serviço Python | Demo; ADR-99 revisto |
| Janela das Prioridades | Últimos 7 dias | Atrasadas + de hoje até hoje + 7 dias corridos | D008-02 (validada pelo fiscal em 15/12/2026) |
| Ordem das Prioridades | Atrasada → relevância → prazo → mais recente | Atrasada → prazo → relevância → criação; entre ações, a ordem da 006 §5.6; diagnóstico substituto logo depois das atrasadas | D008-05 (validada pelo fiscal em 15/12/2026), D008-11, D008-12 |
| Cartões por tema | Seis fixos em `config/dashboard.yaml` | Dinâmicos pelo Perfil Fiscal vigente (os seis primeiro); sem novidades → recolhidos | D008-04 (já na demo) |
| Pendências | Saúde da coleta e do processamento num bloco | Cartão "Pendências de processamento" só para administradoras (DSH-11) + bloco de saúde da coleta | D008-07 (já na demo) |
| Linha de base | Oculta por padrão | Bloco recolhido "Linha de base (N itens)" nos feeds; fora das Prioridades e dos cartões | D008-08 (já na demo) |
| Filtros do feed | Efeito, relevância, tema, período | Efeito, **fonte**, **relevância** e tema, nos dois feeds | D008-13 |
| Contagens | Ligam à lista filtrada | Toda contagem leva à lista que a compõe (CA008-20) | RNF24 |
| Identidade visual | Tokens neutros | Marca "Nemo por ClearIT" | D008-03 |
| Desempenho | Teste sem CA | CA008-16 | D008-10 |
| Teste de "sem R$" | Remove `.trecho-fonte` | Remove todo elemento com a classe `trecho-fonte` (`<span>`, `<q>`, `<figure>`); hoje só remove `<span>` | Correção (spec §9.2) |

## 1. Resumo

- **Dashboard sem dados próprios** (já na demo): cada montagem abre uma transação `READ ONLY, REPEATABLE READ`;
  "Atualizado em" e todos os blocos saem do mesmo retrato (ADR-90). Lê as visões das features (001 a 006), nunca
  as tabelas internas.
- **Regras explícitas em funções puras** (`servico.py`): janela e ordem das Prioridades, ordem dos cartões,
  pendências por perfil. "Hoje" vem de `nucleo.tempo` (São Paulo, relógio injetável).
- **Interface oficial: React** (`/app`) sobre `GET /api/dashboard`, `/api/feed`, `/api/itens/{id}` e
  `/api/resumo-do-dia` (Kaike, 15/12/2026). A regra fica toda no Python (`servico.montar`); o React só exibe.
  As telas Jinja2 do dashboard saíram em 16/12/2026 (T12); os endereços antigos redirecionam ao React (ADR-100).
- **Página do item** (`/itens/{id}`, também na API) é o destino único da rastreabilidade (CA008-08).
- **Toda contagem leva à lista** que a compõe (RNF24, CA008-20).
- **Sem R$ e sem biblioteca de gráficos.** Textos literais de fonte marcados com `trecho-fonte`; o teste varre
  todas as rotas (CA008-11).
- **Acessibilidade e celular** (WCAG 2.1 AA, ≥ 360 px, dois temas), verificados por Playwright + axe.

## 2. Contexto técnico

### 2.1 O que a demo já tem e o que muda

| Bloco (spec §5.1) | Estado na demo | Nesta versão |
| --- | --- | --- |
| 1 Prioridades da semana | Janela D008-02 e ordem D008-05 (`PRESUMIDO(fis-d008)`), limite 15 | Ajustar: ordem da 006 entre as ações (D008-11) e diagnóstico substituto com selo (D008-12); tirar o `PRESUMIDO(fis-d008)` e o selo (validadas em 15/12/2026) |
| 2 Feeds Governo e Mercado | Resumo no dashboard com contagens, "em avaliação" e linha de base recolhida; página `/feed` com filtro por tema | Ajustar: filtros por efeito, fonte e relevância (D008-13, CA008-14, CA008-22); selo Congresso e evento de tramitação (CA008-15) |
| 3 Zona Franca | Fora da demo (o Mapa da 003 existe em `/mapa`) | Novo: bloco no dashboard lendo o Mapa e as sugestões da 003 |
| 4 Cartões por tema | Dinâmicos pelo Perfil (D008-04), recolhidos sem novidades, link da contagem | Ajustar: diagnósticos pendentes por tema e lista da contagem (CA008-20) |
| 5 Linha do tempo | Fora da demo | Novo |
| 6 Plano de ação | Fora do dashboard (a tela da 006 existe em `/acoes`) | Novo: bloco com a ordem da 006 e "Comece por aqui" |
| 7 Descartados | Tela própria (`/relevancia/descartados` e React) | Novo: bloco recolhido no dashboard com a contagem e as sinalizações de prazo |
| 8 Saúde da coleta | Real, com fontes em silêncio | Mantém |
| 9 Pendências (DSH-11) | Real, só administradoras | Ajustar: cada contagem leva à lista dos itens (`/api/pendencias/{tipo}`, CA008-17; T13) |
| Página do item | `/itens/{id}` (Jinja2 e React), versões | Ajustar: rota do original arquivado em sandbox (CA008-08) |
| "Atualizado em" e aviso de falha | Na `base.html` e no React | Mantém |
| Aviso de informações novas | `/api/estado` + `BarraAtualizacao.tsx` | Conferir que a consulta não renova a sessão |
| 10 Resumo do dia (`/api/resumo-do-dia`, tela Início) | Implementado (frases por código, cada uma com link) | Mantém; entra na spec como DSH-12. A janela "desde a última visita" deixa de ser presumida |

### 2.2 Reusa, sem mudança

| Item | Uso na 008 |
| --- | --- |
| Base web da 010: `exige(Permissao.VER)`, `ctx.pode()`, CSRF, `base.html`, tokens AA, páginas de erro | Todas as telas |
| API `/api` (010, fase F2): erros em JSON pt-BR, contrato OpenAPI versionado | Entrega para o React |
| Visões de 001 a 006: `coleta.fonte_saude`, `relevancia.feed`, `classificacao.fila_revisao`, `diagnostico.vigente`/`situacao`, `revisao.acao_vigente`, Mapa e Perfil da 003 | Blocos |
| Ordem sugerida das ações da 006 (código da 006, P2) | Plano de ação e Prioridades (D008-11) |
| Playwright + axe no CI (010) | CA008-09, 10, 13 |

### 2.3 Mudanças na base

Nenhuma tabela nova. Nenhuma migração própria (a numeração `0018`, reservada na versão anterior, fica livre).
A rota de estado não renova a sessão (ADR-94).

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | O feed é escolhido só por `coleta.item.papel`. O Feed Mercado mostra "fonte complementar — não fundamenta diagnóstico", o indicador do ato oficial e o selo "Congresso — ainda não é norma". Efeito só no Feed Governo. |
| P2 A IA interpreta, não calcula | Sem R$ nem gráfico financeiro (varredura automática). Efeito só de diagnóstico aprovado. A ordem das ações vem do código da 006; a das Prioridades é regra explícita. |
| P3 Humano no circuito | O dashboard não decide nada; os botões levam às rotas das features donas. |
| P4 Privacidade | Nenhum bloco lê tabelas de referência (clientes e fornecedores). Só o time fiscal acessa (desvio do RNF07 registrado na spec). |
| P5 Falhar alto | "Atualizado em" e aviso de fonte com falha em toda tela; pendências de processamento para as administradoras; contrato de leitura ausente → erro em pt-BR + log ERROR, nunca bloco vazio silencioso. |
| P6 CPU primeiro | Consultas com índice e limite por bloco; sem IA. |
| P7 Rastreabilidade | Todo item leva a `/itens/{id}` (fonte, versão, captura, diagnóstico); toda contagem leva à sua lista (RNF24). |
| P8 Simplicidade | Sem tabela, cache, visão materializada ou biblioteca de gráficos. Uma interface só (React); as telas Jinja2 da demo são removidas (ADR-100). |
| P9 pt-BR e São Paulo | Textos, rótulos ARIA e datas `dd/mm/aaaa hh:mm (horário de São Paulo)`. |
| P10 Cada informação a quem age | Acesso só do time fiscal; pendências só para administradoras; o dashboard não envia alertas. |

## 4. Arquitetura

```mermaid
flowchart LR
  U["Navegador (desktop / celular)"] --> A["/app (React) → GET /api/dashboard, /api/feed, /api/itens/{id}, /api/resumo-do-dia"]
  subgraph WEB["processo web (010)"]
    A --> S["dashboard.servico.montar(con, ctx, hoje)"]
    S --> T["Transação READ ONLY, REPEATABLE READ"]
    T --> C["dashboard.consultas (SQL por bloco)"]
    S --> O["ordem sugerida da 006"]
  end
  subgraph DB["PostgreSQL"]
    C --> V["visões de 001 a 006"]
  end
  F009["009: resumo semanal"] -. "reúsa servico" .-> S
```

**Blocos da página inicial** (ordem no celular = ordem da lista)

| # | Bloco | Fonte | Limite | Leva a |
| --- | --- | --- | --- | --- |
| 1 | Prioridades da semana | itens `alta` na janela, diagnósticos aguardando revisão, ações abertas na janela | 15 | `/prioridades` |
| 2 | Feeds Governo / Mercado | `relevancia.feed` por papel | 8 cada | `/feed?aba=governo|mercado` |
| 3 | Zona Franca / Suframa | itens da trilha `zona_franca`, Mapa e sugestões da 003 | mapa + 5 itens | `/mapa` e `/zona-franca` (T06) |
| 4 | Cartões por tema | temas do Perfil vigente | todos (recolhidos sem novidades) | `/feed?tema=<codigo>` |
| 5 | Linha do tempo de vigências | datas vigentes da 002 + fila de revisão | próximos 30 dias + contagem de não identificadas | `/vigencias` |
| 6 | Plano de ação | `revisao.acao_vigente` + ordem da 006 | 8 | `/acoes` |
| 7 | Descartados (recolhido) | descartados e sinalizações de prazo da 004 | contagem + 5 sinalizados | `/relevancia/descartados` |
| 8 | Saúde da coleta | `coleta.fonte_saude` + silêncio | fontes com falha primeiro | o próprio bloco (`#bloco-saude`; `/saude` é o healthcheck do Compose) |
| 9 | Pendências (só administradoras) | fila de revisão, falhas, silêncio, suspensões | contagens | lista de cada contagem |
| 10 | Resumo do dia (tela de início) | `resumo_dia.servico` (visões de 001 a 009) | 7 frases | item ou tela de cada frase |

## 5. Modelo de dados

Nenhuma tabela, visão ou função própria. As consultas ficam em `dashboard/consultas.py`, todas com "hoje" de
São Paulo explícito. **Índices exigidos** às features donas (criados nas migrações delas; a 008 só pede):
`coleta.item (papel, publicado_em DESC)`, `coleta.item (trilha)`, `coleta.ocorrencia (item_id, capturado_em)`,
`classificacao.data (data)`, avaliação de relevância por (`item_id`, `numero DESC`), diagnóstico por (`item_id`),
ação por (`status`, `prazo`). A T11 (desempenho) confirma ou acrescenta.

## 6. Contratos com outras features

### 6.1 Lidos

| Feature | O que a 008 lê | Situação |
| --- | --- | --- |
| 001 | `coleta.fonte_saude`, `coleta.item`, `ocorrencia`, `documento_versao`, eventos de silêncio, `nucleo.arquivo` | Existe |
| 002 | `classificacao.fila_revisao`, `item_situacao`, datas vigentes | Existe |
| 003 | Perfil vigente (temas), Mapa de Benefícios e sugestões pendentes | Existe (`/mapa`) |
| 004 | `relevancia.feed` (papel, relevância, em avaliação, linha de base, sinal do ato oficial), descartados e sinalizações | Existe |
| 005/006 | `diagnostico.vigente` (`nivel`), `diagnostico.situacao` (`estado_revisao`), efeito e pendências do aprovado; **marca de substituição** do diagnóstico (D008-12) | Substituição: formato combinado (Kaike, 15/12/2026): `substitui_diagnostico_id` (uuid, opcional, aponta para o diagnóstico anterior do mesmo item) em `diagnostico.vigente`/`situacao` e no payload de `diagnostico.gerado`; criado na 005 pelo Vinicius (D006-29, combinado com a Ágatha em 15/12/2026) |
| 006 | `revisao.acao_vigente` e a **ordem sugerida** (§5.6) como função Python | Existe; a 008 chama, não recalcula |

### 6.2 Rotas e permissões

| Rota | Permissão | Observação |
| --- | --- | --- |
| `GET /api/dashboard` (e `GET /` enquanto o Jinja2 existir) | `VER` | Pendências `null` para `leitura` |
| `GET /api/resumo-do-dia` | `VER` | Resumo do dia (DSH-12) |
| `GET /prioridades`, `/vigencias` (e `GET /api/prioridades`, `GET /api/vigencias`) | `VER` | Novas: lista completa de cada bloco |
| `GET /temas/{codigo}`, `GET /api/temas/{codigo}` | `VER` | Nova (T04): os itens contados no cartão do tema (CA008-20) |
| `GET /zona-franca`, `GET /api/zona-franca` | `VER` | Nova (T06): os itens contados no bloco Zona Franca (CA008-03) |
| `GET /feed`, `GET /api/feed` | `VER` | Filtros `aba`, `tema`, **`fonte`**, **`relevancia`**, **`efeito`**, `trilha`; paginação |
| `GET /itens/{id}`, `GET /api/itens/{id}` | `VER` | Rastreabilidade completa |
| `GET /itens/{id}/versoes/{versao_id}/original` | `VER` | Nova: confere que a versão é do item; `nosniff`; HTML com CSP `sandbox` e como anexo |
| `GET /api/estado` | `VER`, sem renovar a sessão | Aviso de informações novas |

Botões de decisão são links para as rotas das features donas, exibidos só com `ctx.pode(...)`.

### 6.3 Para a 009 e a 007

- A 009 (resumo semanal) reusa `dashboard.servico` com o "hoje" da segunda-feira.
- A 007 liga cada citação a `/itens/{id}`.

## 7. Configuração

Constantes no `servico.py` (janela de 7 dias, limite de 15 nas Prioridades, os seis temas padrão). Janela e ordem
foram validadas pelo fiscal em 15/12/2026; o selo `PRESUMIDO(fis-d008)` sai da tela na T01. Não há `config/dashboard.yaml`: os temas vêm do Perfil
(D008-04), e mudar janela ou ordem é decisão do fiscal, registrada na spec e no código. Identidade visual: marca
"Nemo por ClearIT" nos tokens e no logo do React e da `base.html` (D008-03); o contraste é reverificado pelo axe.

## 8. Decisões técnicas (ADRs curtos)

**ADR-90 Sem dados próprios, em transação de leitura coerente** (mantido; já na demo).

**ADR-91 Consultas diretas + índices; sem visão materializada nem cache** (mantido). A T11 mede com 12 meses;
visão materializada só se o CA008-16 falhar, sem mudar as rotas.

Resultado da T11 (16/12/2026): sem visão materializada e sem índice novo. O gargalo era a forma de quatro visões
de leitura de outras features (`relevancia.vigente` e `relevancia.feed`, da 004; `classificacao.vigente` e
`classificacao.item_situacao`, da 002). A migração 0023 muda só a forma delas, com as mesmas colunas e o mesmo
resultado. Com 12 meses (D008-14), o banco da página inicial caiu de 1,46 s para 0,72 s (42 consultas, 16 vCPU).

**ADR-92 Página do item como destino único; original em sandbox** (mantido). Rota do original feita na T07: só
PDF, texto e imagem abrem na aba; o resto vai como anexo com CSP `sandbox`, somada à CSP padrão do middleware.
Acréscimo de 20/12/2026 (`PRESUMIDO(fis-d008-visualizador-texto)`, D008-15): visualizador do texto extraído
(`GET /api/itens/{id}/texto`, só texto puro); o link principal do item passa a ser o documento.

**ADR-93 Sem biblioteca de gráficos** (mantido). Linha do tempo como lista ordenada por seção.

**ADR-94 Aviso de informações novas por consulta leve** (mantido). A demo usa `/api/estado` a cada 2 min no
React; a consulta não pode renovar a sessão (D010-03). Conferido em 16/12/2026: renovava (passava pelo `exige()`,
que atualiza `ultimo_uso_em`), e uma aba aberta mantinha a sessão viva. Corrigido na T01: `/api/estado` carrega a
sessão sem tocá-la (`ROTAS_SEM_TOQUE`).

**ADR-95 Textos literais marcados; varredura de R$** (revisto). O teste remove **todo** elemento com a classe
`trecho-fonte` (`span`, `q`, `blockquote`, `figure`), com o `html.parser` da biblioteca padrão (sem dependência
nova), e procura "R$" no restante, inclusive em `aria-label`, `title` e `alt`, nas páginas da 008 (início, feed e
item) e nas respostas da API da 008 (sem os campos de texto literal da fonte). As telas de outras features ficam
com os testes delas (o chat da 007, por exemplo, mostra a pergunta da usuária). Hoje o teste só remove `<span>`, o
que reprovaria por engano um título com "R$".

**ADR-96 Ordem das Prioridades** (revisto). Chave: atrasada primeiro → diagnóstico que substitui outro aprovado ou ajustado (D006-28) → prazo
(sem prazo no fim) → relevância → criação (mais antiga primeiro) → id. Entre duas ações, vale a posição na ordem
sugerida da 006 (D008-11). Cada linha mostra o tipo e o motivo da posição. Janela e ordem validadas
pelo fiscal (Bianca e Katiane) em 15/12/2026.

**ADR-97 Cartões dinâmicos pelo Perfil** (revisto; já na demo). Os seis da spec primeiro, depois os demais na
ordem do Perfil; sem novidades nos últimos 7 dias → recolhidos.

**ADR-98 Responsividade e acessibilidade com HTML nativo** (mantido, aplicado ao React): HTML semântico,
`<details>` nos Descartados, abas com padrão ARIA, filtros como formulários com rótulo, tabelas que viram listas
abaixo de 40 rem; verificado por Playwright + axe nos dois temas.

**ADR-100 React como interface oficial** (novo; Kaike, 15/12/2026). O React em `web/` consome a API `/api`
(OpenAPI versionado). Toda regra fica no Python; o React não calcula ordem, janela nem contagem. As telas Jinja2
do dashboard saíram em 16/12/2026 (T12): `/`, `/prioridades`, `/vigencias`, `/zona-franca`, `/temas/{codigo}` e
`/pendencias/{tipo}` redirecionam (303) para `/app`. O ADR-01 do plano 010 foi revisto pelo responsável (Kaike).
20/12/2026: telas Jinja de feed, item, revisão, ações, alertas e entrar substituídas por redirecionamento ao React.
20/12/2026: Perfil, Mapa, Referências e Auditoria migrados para React; Jinja2 removido do servidor: `/perfil`, `/mapa`, `/referencias/...` e `/auditoria` redirecionam (303) para `/app`;
`render`, `navegacao`, `templates/`, os estáticos antigos e o `POST /sair` saíram (403/404/500 fora de `/api` viram uma
página HTML mínima gerada em Python). O `jinja2` continua como dependência só para o corpo dos e-mails da 009.

**ADR-99 Regras em Python, sem funções SQL** (revisto). A demo pôs consultas e regras em Python, com "hoje"
explícito e funções puras testáveis; a 009 reusa o serviço. Alternativa descartada: schema `dashboard` com
funções SQL (duas linguagens para a mesma regra).

## 9. Dependências

Nenhuma nova. O React (Vite, `web/`) já está no repositório desde 07/12 e passa a ser a interface oficial (ADR-100).

## 10. Estratégia de testes

Base de 001, 002 e 010; semeador de 12 meses (`painel dev semear --meses 12`); relógio falso; sessões
`administradora` e `leitura`; Playwright + axe em 375 px e 1280 px, nos dois temas.

| CA | Como testar | Demo |
| --- | --- | --- |
| 01, 21 | 2 itens `alta` na janela, 1 diagnóstico aguardando, 1 diagnóstico substituto (anterior aprovado), 1 com anterior não aprovado (sem selo), 3 ações (1 atrasada) → ordem do ADR-96; ações na mesma ordem relativa do bloco "Plano de ação"; selo do substituto | parcial (ordem D008-05) |
| 02, 15 | Cada id só no feed do seu papel; avisos do Mercado; proposição com evento de plenário só no Mercado, com selo e evento | parcial |
| 03 | Mapa versão 0 + item da Suframa → 4 benefícios "Em dúvida" e o item | novo |
| 04, 20 | 3 itens `split_payment` (1 descartado) → cartão mostra 2; clicar na contagem lista os 2, cada um com fonte, versão e captura; tema novo do Perfil vira cartão | parcial |
| 05 | Vigências em 15/11 e 01/12 (hoje = 10/11) + não identificada → ordem e seções | novo |
| 06 | Ações em vários status → status, responsável, prazo, "Atrasada" em texto e ícone, ordem da 006 (espiã: chamada, não recalculada), "Comece por aqui" | novo |
| 07 | Todas as rotas GET e a API mostram "Atualizado em" de São Paulo; fonte `com_falha` → aviso em todas | ok |
| 08 | Todo item de todo bloco leva a `/itens/{id}`; a página tem URL, hash, captura e diagnóstico; original com `nosniff` e `sandbox` | parcial (falta o original) |
| 09, 10, 13 | Playwright + axe: 360/375 px sem rolagem horizontal; tema escuro e alternância; 0 violações A/AA; teclado | parcial (conferir no React) |
| 11 | Semeador com R$ em trechos, títulos e ementas; varredura de todas as rotas e da API removendo **todo** `.trecho-fonte` → 0; R$ fora da marcação → falha | parcial (corrigir o teste) |
| 12 | Sessão `leitura`: sem botões de decisão, sem o cartão de pendências; POST direto → 403 | ok |
| 14, 22 | Filtro por efeito (`?efeito=a_avaliar`), por fonte e por relevância, nos dois feeds | novo |
| 16 | 12 meses semeados: página inicial em até 3 s em 95% das medições; servidor p95 ≤ 1 s | novo |
| 17, 18, 19 | Pendências por contagem e link; "em avaliação" fora da contagem de `alta`; linha de base recolhida e fora das Prioridades e cartões | ok |
| 23 | 2 itens `alta` novos e 1 ação vencendo desde a última visita → uma frase para cada, sem R$, cada uma com link | ok |

Testes sem CA: a consulta de estado não altera `ultimo_uso_em` da sessão; transação de leitura recusa escrita;
contrato ausente → erro pt-BR + log ERROR; datas em São Paulo; os testes e2e (Playwright + axe) rodam sobre o React.

## 11. Ordem de implementação

Um commit por tarefa, em pt-BR, com teste junto. Nada começa antes da aprovação da spec 008 e deste plano.

| # | Tarefa | CA | Bloqueio |
| --- | --- | --- | --- |
| T01 | `/api/estado` sem renovar sessão; corrigir o teste de R$ (todo `.trecho-fonte`, páginas e API da 008); tirar `PRESUMIDO(fis-d008)` e o selo das Prioridades (D008-02 e D008-05 validadas em 15/12/2026; saiu da T02, que está bloqueada) e `PRESUMIDO(prod-resumo-janela)` do Resumo do dia (janela definida pelo Kaike em 15/12/2026) | 01, 11, 23 | — |
| T02 | Prioridades: ordem da 006 entre ações, diagnóstico substituto com selo, página `/prioridades` | 01, 21 | `substitui_diagnostico_id` na 005 (D006-29) |
| T03 | Feeds: filtros por efeito, fonte e relevância; selo Congresso e evento | 02, 14, 15, 22 | — |
| T04 | Cartões: diagnósticos pendentes por tema; contagem leva à lista | 04, 20 | — |
| T05 | Linha do tempo + `/vigencias` | 05 | — |
| T06 | Blocos Zona Franca, Plano de ação e Descartados | 03, 06 | — |
| T07 | Rota do original arquivado em sandbox | 08 | — |
| T14 | Visualizador do texto extraído (`GET /api/itens/{id}/texto`), links do documento no detalhe e originais fictícios na semente (`PRESUMIDO(fis-d008-visualizador-texto)`, D008-15) | 08 | T07 |
| T08 | Blocos que faltam no React: Zona Franca, linha do tempo, plano de ação, descartados, `/prioridades` e `/vigencias` | 03, 05, 06 | T02, T05, T06 |
| T09 | Acessibilidade e celular no React (Playwright + axe, 360/375 px, dois temas, teclado) | 09, 10, 13 | — |
| T10 | Semeador de 12 meses + medição | 16 | — |
| T11 | Desempenho: índices nas features donas; decisão sobre visão materializada (ADR-91) | 16 | T10 |
| T12 | Remover as telas Jinja2 do dashboard (rotas, templates e testes) | — | T08, T09, T13 |
| T13 | Testes de aceite dos blocos que a demo já implementou, na API e no React: "Atualizado em" e aviso de falha, perfil `leitura` (inclui POST direto → 403), Pendências, "em avaliação", linha de base e Resumo do dia | 07, 12, 17, 18, 19, 23 | — |

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| Telas Jinja2 ficam esquecidas e divergem do React até a remoção | Confusão sobre o que vale | Nenhuma funcionalidade nova no Jinja2; remoção na T12 |
| Fiscal muda janela ou ordem das Prioridades no futuro | Retrabalho pequeno | Regras isoladas em funções puras (validadas em 15/12/2026) |
| RNF04 estourado com 12 meses de DOU | Página lenta | Limites por bloco, índices; alavanca: visão materializada (ADR-91) |
| R$ em título de fonte reprova o CA008-11 | Falso positivo | ADR-95 corrigido (T01) |
| Não há hoje coluna que marque "diagnóstico que substitui outro" (conferido em 15/12 nas migrações 0016 e 0017) | D008-12 sem dado | Formato combinado em 15/12/2026; o Vinicius cria o campo na 005 antes da T02 (D006-29) |
| Original HTML de portal executado na origem do painel | XSS | CSP `sandbox`, anexo e `nosniff` (ADR-92) |

## 13. Suposições e dúvidas em aberto

| ID | Situação | Suposição deste plano | Quem resolve |
| --- | --- | --- | --- |
| D008-02, D008-05 | respondidas (fiscal, 15/12/2026) | Janela de 7 dias para frente; ordem do ADR-96 | — |
| — | respondida (Kaike, 15/12/2026) | Interface oficial: React (ADR-100). O ADR-01 do plano 010 precisa ser revisto | Responsável pela 010 |
| — | respondida (Kaike, 15/12/2026) | "Resumo do dia" entra como implementado (DSH-12) | — |
| D008-12 | combinado (Kaike, 15/12/2026) | `substitui_diagnostico_id` (uuid, opcional, aponta para o diagnóstico anterior do mesmo item) em `diagnostico.vigente`/`situacao` e no payload de `diagnostico.gerado` | Vinicius, na 005 (D006-29); selo só com anterior aprovado ou ajustado (D006-28) |
