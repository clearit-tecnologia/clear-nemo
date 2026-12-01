# Plano 008 — Dashboard

Status: **rascunho** · Spec: 008 (CHECKPOINT 1) · Constituição: v1.1 · Base: planos 001, 002 e 010 · Data: 29/10/2026

> Este plano reutiliza a base web do plano 010: `base.html` com "Atualizado em" e aviso de fonte com falha, tokens WCAG, `exige()`, `ctx.pode()`, tabela responsiva, componente de histórico, `Exportavel`, Playwright + axe. Lê as visões de 001 e 002 e as **visões-contrato** de 003 a 006 (§6.2), que ainda não têm plano. A 008 **não cria tabela**: só visões e funções SQL de leitura no schema `dashboard`. Única mudança na base: `/painel/estado` não renova a sessão (ADR-94).

## 1. Resumo

- **Dashboard renderizado no servidor** (`GET /`) com os 8 blocos da spec §5.1. Cada bloco é um resumo com link "Ver tudo" para a página completa, com filtros por GET e paginação por chave.
- **Sem dados próprios.** Cada página roda numa transação `READ ONLY, REPEATABLE READ`, o que dá um retrato coerente: "Atualizado em" e blocos vêm do mesmo instante. Lê:
  - `coleta.*` (001);
  - `classificacao.*` (002);
  - as visões-contrato de `perfil` (003), `relevancia` (004), `diagnostico`/`revisao` (005/006) e `plano` (006);
  - a ordem sugerida das ações pelo **código da 006** (P2), sem recálculo.
- **Página do item** (`/itens/{id}`): destino único da rastreabilidade (CA008-08). Mostra ocorrências com URL original, versões (hash, data de captura), original arquivado servido em *sandbox*, classificação, relevância, diagnóstico e ações. O chat (007) usa a mesma página.
- **Desempenho (RNF04):** consultas diretas com índices e `LIMIT` por bloco, sem visão materializada nem cache. Um semeador de 12 meses e um teste automático conferem o limite de 3 s.
- **Atualização após cada coleta:** a página sempre reflete o banco. Uma consulta leve a cada 2 min (que **não** renova a sessão) mostra o aviso "Há informações novas; atualizar".
- **Sem R$ e sem biblioteca de gráficos.** A linha do tempo é uma lista ordenada semântica; contagens são texto com link. Trechos e títulos literais de fontes ficam marcados (`.trecho-fonte`), e um teste varre todas as rotas (CA008-11).
- **Acessibilidade e celular.** Seções com `aria-labelledby`, `<details>` nativo para os Descartados, tabelas que viram listas em telas estreitas (≥ 360 px), status por texto e ícone, os dois temas verificados pelo axe. O perfil `leitura` não vê botões (`ctx.pode()` + checagem no servidor).

## 2. Contexto técnico

**Reusa sem mudança**

| Item | Uso na 008 |
| --- | --- |
| FastAPI + Jinja2, `base.html`, CSS com tokens AA, `tema.js`, filtros de data São Paulo, páginas de erro (010) | Todas as telas |
| `exige(Permissao.VER)`, `ctx.pode()`, CSRF (010) | Rotas de leitura; botões de ação só para quem pode |
| Componente `historico_versoes` (010) | Classificação, relevância e diagnóstico na página do item |
| `Exportavel` + `POST /exportar/<conjunto>` (010) | Conjunto `itens` (feeds com os mesmos filtros) |
| `coleta.fonte_saude`, `coleta.ultima_atualizacao`, `coleta.item_pendente_ato_oficial`, `coleta.item`/`ocorrencia`/`documento_versao`/`evento_tramitacao`/`vinculo` (001) | Saúde, feeds, rastreabilidade |
| `classificacao.vigente`, `item_situacao`, `fila_revisao`, `datas_vigentes`, `ultimo_diff_nt`, `ultimo_diff_tabela` (002) | Temas, linha do tempo, vigência não identificada, diffs |
| `nucleo.arquivos.abrir(sha256)`, `nucleo.arquivo` (001) | Original arquivado |
| `nucleo.metrica_trabalho` (002) | Estado do processamento no bloco de saúde |
| Playwright + axe no CI (010) | CA008-09, 10, 13 |

**Acrescenta**

| Item | Escolha |
| --- | --- |
| Pacote | `painel/dashboard/{consultas (SQL nomeado por bloco), blocos (montagem e ordenação), rotas, exportaveis}` + `templates/dashboard/` |
| Banco | Migração `NNNN_dashboard.sql`: schema `dashboard` com a visão `item_resumo` e as funções `prioridades`, `linha_tempo` e `cartoes_tema`, parametrizadas por `p_hoje` |
| Configuração | `config/dashboard.yaml` (temas dos cartões, janelas, limites por bloco, intervalo de verificação) |
| JS | `estatico/atualizacao.js` (cerca de 40 linhas, melhoria progressiva) |
| Dev | `painel dev semear --meses 12` (gerador sintético, fora da imagem de produção) |

**Mudanças na base (justificadas)**

| Mudança | Por quê |
| --- | --- |
| Rota marcada `renova_sessao=False` no middleware de sessão (010) | A consulta periódica não pode manter a sessão viva indefinidamente; a inatividade de 30 min (D010-03) continua valendo |
| A tela de saúde fica em `/coleta/saude` | `/saude` já é o healthcheck sem sessão (010 §7.3) |

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | O feed é escolhido **só** por `coleta.item.papel`. O Feed Mercado mostra o aviso "Fonte complementar — não fundamenta diagnóstico", o indicador "ato oficial encontrado / buscando" e o selo "Congresso — ainda não é norma". Efeito só aparece no Feed Governo. |
| P2 A IA interpreta, não calcula | Sem R$ nem gráfico financeiro (varredura automática). Efeito exibido só de diagnóstico **aprovado**. A ordem sugerida e o "Comece por aqui" vêm do código da 006; a ordem das Prioridades é regra explícita (ADR-96). |
| P3 Humano no circuito | O dashboard não decide nada. A sinalização de prazo dos Descartados só é exibida; as decisões vão às rotas da 004, 006 e 002, com justificativa. |
| P4 Privacidade | Nenhum bloco lê tabelas de referência (clientes e fornecedores). A exportação usa o recorte por perfil da 010. |
| P5 Falhar alto | "Atualizado em" e aviso de fonte com falha em toda tela (010). O bloco de saúde mostra falhas de coleta **e** de processamento (D008-07). Contrato de leitura ausente → erro 500 em pt-BR + log ERROR, nunca bloco vazio silencioso. |
| P6 CPU primeiro | Leitura barata: SQL com índices e limites por bloco; sem IA no dashboard. |
| P7 Rastreabilidade | Todo item tem link para `/itens/{id}`, com fonte (URL), versão (hash), data de captura e diagnóstico. Cada contagem liga à lista filtrada que a compõe (RNF24). |
| P8 Simplicidade | Sem tabela nova, sem cache, sem visão materializada, sem biblioteca de gráficos e sem SPA; nenhuma dependência nova. |
| P9 pt-BR | Textos, rótulos ARIA e datas `dd/mm/aaaa hh:mm (horário de São Paulo)`; `lang="pt-BR"`. |
| P10 Cada informação a quem age | Acesso só por perfis do time fiscal (010). Nenhum alerta sai do dashboard. |

## 4. Arquitetura

```mermaid
flowchart LR
  U["Navegador (desktop / celular)"] -- "GET (filtros por querystring)" --> R
  subgraph WEB["processo web (010)"]
    R["Rotas 008: /, /feed/governo, /feed/mercado, /zona-franca, /temas/{c}, /vigencias, /coleta/saude, /itens/{id}"]
    T["Transação READ ONLY, REPEATABLE READ"]
    C["dashboard.consultas (SQL nomeado por bloco)"]
    O["plano.ordem_sugerida() (código da 006)"]
    J["Jinja2: blocos, link_item, trecho_fonte, ctx.pode()"]
    E["/painel/estado (sem renovar sessão)"]
    R --> T --> C --> J
    R --> O --> J
  end
  subgraph DB["PostgreSQL"]
    V001["coleta.* (001)"]
    V002["classificacao.* (002)"]
    VC["visões-contrato: perfil (003), relevancia (004), diagnostico/revisao (005/006), plano (006)"]
    D["dashboard.item_resumo + funções (p_hoje)"]
    D --> V001 & V002 & VC
  end
  C --> D
  C --> V001 & V002 & VC
  U -. "a cada 2 min (JS)" .-> E --> V001
  F009["009 resumo semanal"] -. "reúsa funções dashboard.*" .-> D
```

**Blocos da página inicial** (ordem no celular = ordem da lista)

| # | Bloco | Fonte de dados | Limite na inicial | "Ver tudo" |
| --- | --- | --- | --- | --- |
| 1 | Prioridades da semana | `dashboard.prioridades(p_hoje, …)` | 15 | `/prioridades` |
| 2 | Feed Governo / Feed Mercado (lado a lado no desktop, em abas acessíveis no celular) | `dashboard.item_resumo` por `papel` | 8 cada | `/feed/governo`, `/feed/mercado` |
| 3 | Zona Franca / Suframa | `item_resumo` (`trilha = zona_franca` ou motivo `trilha_zona_franca`), mapa e sugestões (003), `alteracao_capitulo` | mapa completo + 5 itens | `/zona-franca` |
| 4 | Cartões por tema | `dashboard.cartoes_tema(p_hoje, …)` | temas de `dashboard.yaml` | `/temas/{codigo}` |
| 5 | Linha do tempo de vigências | `dashboard.linha_tempo(p_hoje, …)` + `classificacao.fila_revisao` | próximos 30 dias + contagem de não identificadas | `/vigencias` |
| 6 | Plano de ação | contrato `plano` + `plano.ordem_sugerida()` | 8 | tela da 006 |
| 7 | Descartados (recolhido) | contrato `relevancia` (sinalizações pendentes, total) | contagem + 5 sinalizados | aba da 004 |
| 8 | Saúde da coleta e do processamento | `coleta.fonte_saude`, `classificacao.item_situacao`, `nucleo.metrica_trabalho`, contratos 004/005 | fontes com falha primeiro | `/coleta/saude` |

## 5. Modelo de dados

**Nenhuma tabela.** Migração `NNNN_dashboard.sql` (aplicada **depois** das migrações de 003 a 006), schema `dashboard`:

| Objeto | Tipo | Conteúdo |
| --- | --- | --- |
| `item_resumo` | visão | Uma linha por item: `item_id`, `papel`, `natureza`, `trilha`, `titulo`, `publicado_em`, `capturado_em` (1ª ocorrência), `fonte_nome`, `url`, `linha_de_base`, `tipo`, `temas`, `vigencia_estado` (002), `relevancia`, `relevancia_motivo`, `relevancia_em` (004), `diag_estado`, `efeito`, `pendencias_avaliacao`, `diag_prioridade` (aprovado vigente e/ou aguardando, 005/006), `ato_oficial` (`encontrado`/`buscando`/NULL), `situacao_proposicao`, `ultimo_evento_relevante` (001) |
| `prioridades(p_hoje date, p_dias int, p_janela text)` | função SQL `STABLE` (inlinável) | Linhas `{tipo: item/diagnostico/acao, ref_id, item_id, titulo, prioridade_ord, prazo, atrasada, motivo}`; ordem do ADR-96 |
| `linha_tempo(p_hoje date, p_destaque int, p_ate date)` | função SQL | `item_id`, `tipo_data`, `data`, `trecho`, `secao` (`proximos_30`/`depois`/`ultimos_30`), excluídos os descartados |
| `cartoes_tema(p_hoje date, p_dias int, p_temas text[])` | função SQL | Por tema: `novidades`, `ultimo_item_id`, `ultimo_titulo`, `diag_pendentes` |

`p_hoje` vem de `nucleo.tempo` (relógio injetável, data em São Paulo), nunca de `now()` dentro da função. Isso garante testes determinísticos e reúso pelo resumo semanal da 009.

**Índices exigidos** (criados pelas migrações das features donas; a 008 só cria os que faltarem, com justificativa no commit):
- `coleta.item (papel, publicado_em DESC)` e `coleta.item (trilha)`;
- `coleta.ocorrencia (item_id, capturado_em)`;
- `classificacao.data (data)` e `classificacao.classificacao (item_id, numero DESC)`;
- avaliação de relevância por (`item_id`, `numero DESC`) e por (`relevancia`, `criado_em DESC`);
- diagnóstico por (`item_id`, `estado`);
- ação por (`status`, `prazo`).

## 6. Contratos com outras features

### 6.1 Lidos de 001 e 002 (já publicados)

Ver §2. Complementar não tem `documento_versao`: a página do item mostra a captura (data, fonte, URL) e o texto "Fonte complementar: só título, link e data são guardados (Princípio 1)".

### 6.2 Visões-contrato exigidas de 003 a 006 (nomes sugeridos; o plano de cada feature fixa)

| Feature | Contrato | Colunas mínimas | Usado em |
| --- | --- | --- | --- |
| 003 | `referencia.perfil_vigente` (temas em `conteudo`) | `codigo`, `nome`, `perfil_versao` | Cartões (validação dos temas) |
| 003 | `referencia.beneficio_vigente` | `beneficio_id`, `nome`, `tributo`, `operacao`, `regiao`, `status`, `evidencia_item_id`, `evidencia_trecho`, `substituido_por_id`, `versao`, `alterado_em`, `alterado_por` | Zona Franca (CA008-03) |
| 003 | `referencia.sugestao_pendente` | `sugestao_id`, `beneficio_id`, `status_sugerido`, `diagnostico_id`, `item_id`, `trecho`, `criado_em` | Zona Franca |
| 004 | `relevancia.vigente` | `item_id`, `relevancia`, `motivo`, `camada`, `regra`, `termo_ou_trecho`, `avaliado_em`, `numero` | Feeds, Prioridades, Cartões, Descartados |
| 004 | `relevancia.sinalizacao_pendente` | `item_id`, `relevancia_indicada`, `regra`, `data_considerada`, `trecho`, `motivo_descarte`, `criado_em` | Descartados (contador) |
| 004 | `relevancia.pendente` | `item_id`, `motivo`, `desde` | Saúde (processamento) |
| 005/006 | `diagnostico.vigente` | `item_id`, `diagnostico_id`, `versao_id`, `estado` (`aguardando_revisao`/`aprovado`/`ajustado`/`descartado`/`falhou`), `efeito`, `pendencias_avaliacao`, `prioridade_nivel`, `criado_em`, `decidido_por`, `decidido_em` | Feeds (efeito), Prioridades, Cartões, item |
| 006 | `revisao.acao_vigente` | `acao_id`, `descricao`, `responsavel_id`, `responsavel_nome`, `prazo`, `esforco`, `status`, `diagnostico_id`, `item_id` | Plano, Prioridades |
| 006 | Função Python `plano.ordem_sugerida(cur, hoje) -> list[AcaoOrdenada]` (`acao_id`, `posicao`, `comece_por_aqui`, `motivo`) | — | Plano (spec 006 §5.6) |

Até essas features entrarem, `tests/apoio/contratos_008.sql` cria **stubs** com essas colunas. Um teste de contrato compara o stub com as visões reais quando cada migração existir.

### 6.3 Rotas e permissões

| Rota | Permissão | Observação |
| --- | --- | --- |
| `GET /` | `VER` | Dashboard |
| `GET /prioridades`, `/feed/governo`, `/feed/mercado`, `/zona-franca`, `/temas/{codigo}`, `/vigencias`, `/coleta/saude` | `VER` | Filtros por GET (efeito, relevância, tema, período, `linha_de_base`); paginação `?apos=` |
| `GET /itens/{item_id}` | `VER` | Rastreabilidade completa |
| `GET /itens/{item_id}/versoes/{documento_versao_id}/original` | `VER` | Confere que a versão pertence ao item; `Content-Type` de `nucleo.arquivo`; `X-Content-Type-Options: nosniff`; HTML com `Content-Security-Policy: sandbox` e `Content-Disposition: attachment` |
| `GET /painel/estado` | `VER`, `renova_sessao=False` | JSON `{atualizado_em, ha_falha, marca}` (`marca` = maior `nucleo.evento.id` de conteúdo) |
| `POST /exportar/itens` | `EXPORTAR` + CSRF (010) | Mesma consulta dos feeds |

Os botões de decisão ("Revisar diagnóstico", "Decidir sinalização", "Corrigir classificação", "Concluir ação") são **links** para as rotas das features donas, exibidos só com `ctx.pode(...)`.

### 6.4 Para a 009 e a 007

- A 009 (resumo semanal) reutiliza `dashboard.prioridades`, `linha_tempo` e `cartoes_tema` com o `p_hoje` da segunda-feira.
- A 007 liga cada citação a `/itens/{id}?versao=…#pagina-n`.

## 7. Configuração

`config/dashboard.yaml` (versionado):

```yaml
versao_formato: 1
prioridades: { janela: corridos_7d, acoes_dias: 7 }     # D008-02: corridos_7d | semana_corrente
temas_cartoes: [locacao, notas_de_debito, split_payment, cclasstrib, fornecedores_simples, compras_publicas]  # D008-04
linha_tempo: { destaque_dias: 30, horizonte_meses: 12, mostrar_ultimos_dias: 30 }
feeds: { por_pagina: 20, inicial: 8, linha_de_base_padrao: oculta }  # D008-08
estado: { intervalo_s: 120 }
```

- Tema dos cartões ausente do Perfil Fiscal vigente → o cartão mostra "Tema não consta do Perfil Fiscal vigente" e há log WARN. Nunca some em silêncio.
- Identidade visual (D008-03): só tokens CSS da 010; logo e cores entram como troca de variáveis.

## 8. Decisões técnicas (ADRs curtos)

**ADR-90 Dashboard sem dados próprios, sobre visões-contrato, em transação de leitura coerente.**
- Decisão: cada página abre `BEGIN READ ONLY ISOLATION LEVEL REPEATABLE READ`; blocos e "Atualizado em" saem do mesmo retrato. A 008 lê só as visões publicadas pelas features, nunca as tabelas internas.
- Alternativas: tabelas de resumo próprias, atualizadas por eventos (duplicam dados e podem divergir, P7); ler as tabelas internas das outras features (acoplamento).
- Consequência: a 008 depende da entrega dos contratos (§6.2); os stubs permitem desenvolver antes.

**ADR-91 Consultas diretas + índices; sem visão materializada nem cache no MVP.**
- Contexto: RNF04 (3 s com 12 meses). Volume estimado em 12 meses: 10 a 25 mil itens, a maioria do DOU e de linha de base; cerca de 3 mil oficiais relevantes; centenas de diagnósticos e ações.
- Decisão: cerca de 10 consultas na página inicial, cada uma com `LIMIT` e índice. Orçamento: servidor p95 ≤ 1 s; página pronta (`load`) ≤ 3 s no teste com 12 meses.
- Alternativas: visões materializadas atualizadas a cada coleta (custo de atualização e dados atrasados; ficam como alavanca se o teste falhar); cache em memória (inconsistente entre réplicas, invalidação difícil).
- Consequência: a T15 decide com números; uma eventual visão materializada entra sem mudar as rotas.

**ADR-92 Página do item como destino único da rastreabilidade; original servido em sandbox.**
- Decisão: todo item, em qualquer bloco, usa a macro `link_item(item_id)`. A página reúne:
  - ocorrências (fonte, URL original externa com `rel="noopener noreferrer"`, publicado e capturado);
  - versões (número, hash completo e copiável, captura, original arquivado);
  - classificação, relevância e diagnóstico com histórico (010);
  - ações, diffs, vínculos e tramitação.
  O original arquivado sai com `nosniff`, e o HTML de portal sai com CSP `sandbox` e como anexo, para evitar execução de script de terceiros na origem do painel.
- Alternativa: links diretos de cada bloco para cada destino (fácil esquecer um; o CA008-08 fica difícil de testar).

**ADR-93 Sem biblioteca de gráficos.**
- Decisão: a linha do tempo é `<ol>` por seção (Próximos 30 dias, Depois, Últimos 30 dias, Vigência não identificada), com data em `<time datetime>`. Contagens são texto com link. Destaque por texto e ícone além da cor.
- Alternativas: Chart.js ou ECharts (dependência de JS, acessibilidade fraca para leitor de tela, sem ganho para dados que são listas).

**ADR-94 "Atualização após cada coleta" por verificação leve, sem SSE nem recarga automática.**
- Decisão:
  - toda requisição já mostra o estado atual;
  - o `atualizacao.js` consulta `/painel/estado` a cada 120 s, só com a aba visível, e, se a `marca` mudou, mostra num `aria-live="polite"` o aviso "Há informações novas desde que esta página foi aberta" com o botão "Atualizar";
  - a rota não renova a sessão.
- Alternativas: SSE permanente (prende uma thread por aba aberta); recarga automática (WCAG 2.2.1/3.2.5: mudança de contexto inesperada; perde a posição de leitura).

**ADR-95 Trechos e textos literais marcados; varredura de R$ em todas as rotas.**
- Decisão:
  - todo texto copiado de fonte (trecho de norma, título, ementa) é renderizado pela macro `trecho_fonte()` → `<q>` ou `<blockquote class="trecho-fonte">`;
  - o teste do CA008-11 remove `.trecho-fonte` do HTML (lxml) e procura "R$" no restante, em **todas** as rotas GET, com dados semeados que contêm R$ em trechos e títulos;
  - texto gerado pelo sistema nunca contém R$.
- Alternativa: lista de exceções por tela (frágil).
- Consequência: títulos de manchete com R$ ficam isentos como citação de fonte (D008-06).

**ADR-96 Ordem das Prioridades por regra explícita.**
- Decisão: chave = (`atrasada` primeiro; `prioridade_ord`: alta 1, média 2, baixa 3; `prazo` ascendente, nulos por último; `entrada` descendente).
  - O prazo do item é a data de vigência ou produção futura mais próxima (002).
  - O prazo da ação é o prazo dela.
  - O prazo do diagnóstico é a vigência do item.
  - A prioridade da ação herda a do diagnóstico.
  Cada linha mostra o tipo ("Norma", "Diagnóstico aguardando revisão", "Ação") e o motivo da posição.
- Alternativa: listas separadas por tipo (contraria "um bloco ordenado" da spec).
- Consequência: suposição registrada (D008-05); a janela de 7 dias é configurável (D008-02).

**ADR-97 Cartões por tema dirigidos por configuração validada contra o Perfil Fiscal.**
- Decisão: a lista vem de `dashboard.yaml` (padrão: os seis da spec). "Novidades" = itens não descartados com o tema na classificação vigente, dentro da janela das Prioridades. "Diagnósticos pendentes" = `aguardando_revisao`.
- Alternativa: todos os temas do perfil (13 cartões; poluição visual; D008-04).
- Consequência: trocar para "todos os temas" é configuração (`temas_cartoes: perfil`).

**ADR-98 Responsividade e acessibilidade com HTML nativo.**
- Decisão:
  - grid CSS `repeat(auto-fit, minmax(min(100%, 22rem), 1fr))`;
  - abaixo de 40 rem, tabelas viram listas de definição (`<dl>` por linha) pelo componente de tabela da 010;
  - Descartados em `<details>`/`<summary>` com a contagem no `summary` ("Descartados: 214 · 3 com sinalização de prazo aguardando decisão");
  - abas do celular com padrão ARIA `tablist` e funcionamento sem JS (links-âncora);
  - navegação "Ir para o bloco" logo após o "Pular para o conteúdo";
  - filtros como formulários GET com rótulos.
- Alternativa: componentes JS próprios para colapso e abas (mais código, risco de acessibilidade).

**ADR-99 Funções SQL parametrizadas por `p_hoje`.**
- Decisão: prioridades, linha do tempo e cartões ficam como funções SQL `STABLE` com `p_hoje` explícito (São Paulo, de `nucleo.tempo`).
- Alternativas: SQL só no Python (a 009 duplicaria as regras); visões com `now()` (testes dependentes do relógio do banco).
- Consequência: uma regra só para o dashboard e o resumo semanal da 009.

## 9. Dependências

| Dependência | Justificativa (1 linha) | Alternativa descartada |
| --- | --- | --- |
| Nenhuma nova | Base web, CSS e JS da 010; SQL do PostgreSQL; Playwright + axe já no CI | Biblioteca de gráficos (ADR-93), htmx (desnecessário: GET + `<details>` + 40 linhas de JS) |

## 10. Estratégia de testes

Base dos planos 001, 002 e 010, mais:
- stubs dos contratos de 003 a 006 (§6.2);
- semeador `painel dev semear --meses 12` (determinístico por *seed*);
- relógio falso para `p_hoje`;
- cliente de teste com sessões `administradora` e `leitura`;
- Playwright + axe em 375 px e 1280 px, nos dois temas.

| CA | Tipo | Como testar |
| --- | --- | --- |
| 01 | integração | 2 itens `alta` na janela, 1 diagnóstico `aguardando_revisao` e 1 ação com prazo em 3 dias. O bloco "Prioridades da semana" tem os 4, na ordem do ADR-96 (verificada pela posição no HTML), com tipo e motivo. Unidade da função: atrasada antes de alta; empate por prazo. |
| 02 | integração | Itens oficiais e complementares semeados. Cada id aparece só no feed do seu papel; todo item do Mercado tem o aviso "fonte complementar — não fundamenta diagnóstico" e o indicador "ato oficial encontrado/buscando" coerente com `item_pendente_ato_oficial`. |
| 03 | integração | Mapa versão 0 (stub 003) + item da Suframa. `/zona-franca` e o bloco listam ICMS, IPI, PIS e Cofins com o texto "Em dúvida" e o item da Suframa com link. |
| 04 | integração | 3 itens com tema `split_payment` na janela (1 descartado). O cartão "Split payment" mostra **2**, o último item com link e o contador ligado a `/temas/split_payment`, que lista os mesmos 2. |
| 05 | integração | Vigências em 15/11/2026 e 01/12/2026 (`p_hoje` = 10/11/2026) + item `vigencia_nao_identificada`. Ordem cronológica, as duas na seção "Próximos 30 dias", o não identificado na seção própria com link de revisão (D008-07). |
| 06 | integração | Ações `a_fazer`, `em_andamento` (uma atrasada), `concluida`, `cancelada`. O bloco mostra status, responsável e prazo `dd/mm/aaaa`, "Atrasada" em texto e ícone, a ordem da `plano.ordem_sugerida()` (espiã: chamada, não recalculada) e "Comece por aqui" na primeira. "Minhas ações" filtra pelo `ator_id`. |
| 07 | integração + e2e | Todas as rotas GET da 008 (percorridas por `app.routes`) mostram "Atualizado em dd/mm/aaaa hh:mm (horário de São Paulo)" coerente com `coleta.ultima_atualizacao`; com uma fonte `com_falha`, o aviso aparece em todas. |
| 08 | integração | Para cada bloco e página "Ver tudo", o teste extrai todos os itens exibidos e confere `href` para `/itens/{id}`. Em cada página de item: URL da fonte, hash da versão, data de captura e, se houver, link do diagnóstico. Complementar: captura e aviso do Princípio 1. O original responde com `nosniff` (e `sandbox` para HTML). |
| 09 | e2e | Playwright a 375 px (e 360 px): `document.scrollingElement.scrollWidth <= innerWidth` em `/`, nas páginas "Ver tudo" e na página do item; blocos legíveis (sem texto cortado por `overflow` oculto). |
| 10 | e2e | `colorScheme: 'dark'` → atributo de tema escuro aplicado e tokens escuros; o botão de alternância troca para claro e a escolha persiste no recarregamento (cookie da 010). |
| 11 | integração | Semeador com "R$" em trechos de norma, em título de manchete e em ementa. Varredura de todas as rotas GET (inclui `/chat` quando a 007 existir), removendo `.trecho-fonte`: 0 ocorrências. Teste negativo: R$ injetado fora da marcação → falha. |
| 12 | integração | Sessão `leitura`: o HTML de `/` e das páginas "Ver tudo" não tem `form[method=post]` nem botões ou links de decisão (exceções: Sair e tema); as sinalizações de Descartados aparecem sem "Confirmar/Reclassificar". O POST direto às rotas das features → 403 (010). |
| 13 | e2e | axe (wcag2a, wcag2aa, wcag21a, wcag21aa) em `/`, nas páginas "Ver tudo" e na página do item, nos dois temas: 0 violações. Teclado: Tab percorre os blocos, o `<details>` abre com Enter e Espaço, o foco fica visível (contraste ≥ 3:1) e as abas do celular são operáveis. |
| 14 | integração | Diagnósticos aprovados com efeito `negativo` e `a_avaliar` (stub). O Feed Governo mostra "Negativo" e "A avaliar" em texto, as pendências do `a_avaliar` listadas, e `?efeito=a_avaliar` retorna só ele. Diagnóstico não aprovado não mostra efeito. |
| 15 | integração | Proposição da Câmara com evento de aprovação em plenário (`relevante = true`). Só no Feed Mercado, com "Congresso — ainda não é norma", a situação (último evento) e o evento listado. |

Testes sem CA:
- **desempenho (RNF04, proposta CA008-16):** com 12 meses semeados, servidor p95 ≤ 1 s em `/` e nas páginas "Ver tudo" (10 execuções) e `load` ≤ 3 s no Playwright;
- `/painel/estado` não altera `acesso.sessao.ultimo_uso_em`;
- todas as rotas declaram permissão (teste da 010);
- transação de leitura recusa escrita;
- contrato de leitura ausente → 500 em pt-BR + log ERROR;
- datas em São Paulo;
- exportação de itens = ids da tela com o mesmo filtro (CA010-09).

## 11. Ordem de implementação

Um commit por tarefa, em pt-BR, com teste junto (`008-Tnn: …`). Nada começa antes da aprovação da spec 008 e deste plano.

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T00 | Contratos de leitura (§6.2) + stubs `tests/apoio/contratos_008.sql` + teste de contrato | base | Revisão pelos planos 003–006 |
| T01 | Semeador de 12 meses (`painel dev semear`) + utilitário de medição | RNF04 (base) | T08 do 002 |
| T02 | Página do item + rota do original (sandbox) + macros `link_item` e `trecho_fonte` | 08 | T05 do 001; T08 do 002 |
| T03 | Migração `NNNN_dashboard.sql` (`item_resumo`, funções `p_hoje`) + índices faltantes | base | T00; migrações de 003–006 (stubs até lá) |
| T04 | Esqueleto do dashboard: grid, "Ir para o bloco", seções, abas do celular, `<details>`, `/painel/estado` + `atualizacao.js` sem renovar sessão | 07, 09, 10 | T01/T02 da 010 |
| T05 | Bloco e página de saúde (`/coleta/saude`): fontes + falhas de processamento | 07 | D008-07 (parte de processamento) |
| T06 | Feeds Governo × Mercado: filtros, efeito e pendências, selo Congresso, ato oficial, paginação | 02, 14, 15 | Contratos 004/005; D004-02, D008-08, D008-09 |
| T07 | Prioridades da semana + `/prioridades` | 01 | D008-02, D008-05 (padrões assumidos) |
| T08 | Cartões por tema + `/temas/{codigo}` | 04 | D008-04 (padrão assumido) |
| T09 | Linha do tempo + `/vigencias` + seção de vigência não identificada ligada à correção da 002 | 05 | D008-07 |
| T10 | Zona Franca (mapa, sugestões pendentes, itens, alterações por capítulo) | 03 | Contrato 003 |
| T11 | Bloco do plano de ação (ordem sugerida da 006, "Comece por aqui", "minhas ações") | 06 | **Plano/entrega 006** |
| T12 | Bloco Descartados (contagem, sinalizações pendentes, link para a aba da 004) | spec §5.1-7 | Contrato 004 |
| T13 | `Exportavel` de itens; varreduras de R$ e de `leitura` em todas as rotas | 11, 12 | T01 do 010 |
| T14 | Acessibilidade e celular: axe, teclado, 360/375 px, dois temas | 09, 10, 13 | T12 da 010 |
| T15 | Desempenho com 12 meses; ajuste de índices; decisão sobre visão materializada (ADR-91) | RNF04 | T01, T03 |

**Calendário.** A semana de 16 a 20/11 tem 006, 008, 009 e a fase B da 010. Proponho fazer T00 a T04 entre 10 e 13/11, sobre stubs; elas não dependem de 004 a 006. Se a 006 atrasar, a T11 escorrega para 23/11 sem bloquear o resto.

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| Contratos de 003 a 006 chegam diferentes dos stubs ou atrasados | Blocos quebram ou atrasam | §6.2 levado aos planos 003–006; teste de contrato; blocos independentes (falha de um contrato não derruba os outros na integração) |
| RNF04 estourado com DOU de 12 meses | Página lenta | Limites por bloco, índices, linha de base oculta por padrão; alavanca: visão materializada atualizada pelo evento de fim de coleta (ADR-91) |
| Semana de 16 a 20/11 sobrecarregada | Entrega parcial | Antecipar T00–T04; T11 depende só da 006 |
| R$ em título ou ementa de fonte reprovando o CA008-11 | Falso positivo do teste ou da regra | Marcação `trecho-fonte` (ADR-95); D008-06 |
| Regressão de acessibilidade quando as features acrescentam botões e componentes | CA008-13 falha tarde | axe em toda rota nova no CI; macros compartilhadas |
| Consulta periódica mantém sessão viva ou sobrecarrega o banco | Segurança e carga | `renova_sessao=False`; intervalo de 120 s; só com a aba visível; consulta de 1 linha |
| Original HTML de portal executado na origem do painel | XSS | CSP `sandbox`, anexo e `nosniff` (ADR-92) |
| Ordem das Prioridades diferente da expectativa do fiscal | Confiança no bloco | Motivo da posição exibido; regra em configuração; D008-05 |

## 13. Suposições e dúvidas

| ID | Situação | Suposição do plano | Se a resposta for outra |
| --- | --- | --- | --- |
| D008-02 | aberta | Últimos 7 dias corridos (texto da §5.1) | `prioridades.janela: semana_corrente` (segunda a domingo, São Paulo); só configuração |
| D008-03 | aberta | Sem identidade visual: tokens AA da 010 e nome "Painel Tributário ClearIT" em texto | Troca de variáveis CSS e logo; o contraste é reverificado pelo axe |
| D008-04 | aberta | Os seis cartões da spec, em configuração e validados contra o Perfil | `temas_cartoes: perfil` (todos os temas, exceto `zona_franca`, que tem bloco próprio) |
| **D008-05** | **nova** (registrada na spec) | Ordem mista das Prioridades = atrasadas → prioridade → prazo → mais recente (ADR-96) | Outra chave: só a função `dashboard.prioridades` muda |
| **D008-06** | **nova** (registrada na spec) | Títulos e ementas literais de fontes com "R$" são citação de fonte (isentos, marcados como `trecho-fonte`) | Mascarar R$ em títulos ("[valor]"): macro de exibição; o original continua na página do item |
| **D008-07** | **nova** (registrada na spec) | O dashboard mostra a fila de revisão da 002 (vigência não identificada e classificação pendente) na linha do tempo e as falhas de processamento (extração, classificação, relevância, diagnóstico) no bloco de saúde, como o plano 002 espera (CA002-06) | Fora do dashboard: tela própria da 002 com o mesmo serviço; o bloco de saúde volta a ter só as fontes |
| **D008-08** | **nova** (registrada na spec) | Itens de linha de base ocultos por padrão em feeds, cartões e prioridades (filtro "Incluir histórico"), mas presentes na linha do tempo e na página do item | Exibir sempre: `feeds.linha_de_base_padrao: visivel` |
| **D008-09** | **nova** (registrada na spec) | Feed Governo inclui itens ainda sem relevância decidida, com o rótulo "Em avaliação"; `baixa` segue a D004-02 (suposição: no feed, com rótulo e filtro) | Só itens com relevância decidida: filtro na consulta |
| **D008-10** | **nova** (registrada na spec) | RNF04 vira o **CA008-16** ("Dado 12 meses de dados, a página inicial carrega em até 3 s") | Sem CA: o teste de desempenho segue como teste de base |
| D004-02 | aberta (004) | `baixa` aparece no feed com rótulo | Vai para a aba recolhida: filtro na consulta dos feeds |
| D010-09 | aberta (010) | `leitura` sem titular no MVP; CA008-12 testado com usuária fictícia | — |
| — | contrato | Visões e `plano.ordem_sugerida()` entregues pelos planos 003 a 006 com as colunas da §6.2 | Ajuste das consultas; nenhuma tabela da 008 muda |
| — | suposição | Página "Ver tudo" de Descartados e decisões são da 004; o plano de ação completo é da 006; a 008 só liga | Se a 008 tiver de hospedar essas telas, entram como rotas novas chamando os serviços da 004 e da 006 |

> Nota (29/10/2026): nomes de eventos e visões de outras features alinhados aos planos que os publicam (004, 005, 003 e 006). As colunas exatas são confirmadas na primeira tarefa de contrato.

## Adendo (01/12/2026) — demo e respostas de 30/11

> **Exceção de processo.** O código da demo foi escrito antes da aprovação formal da spec e deste plano, como
> exceção autorizada pelo usuário em 30/11/2026, para a demo de 01/12/2026 (código até o commit `e3710b5`).
> As seções acima não foram reescritas: este adendo registra o que mudou com as respostas de 30/11, as
> contradições encontradas e o que ficou fora da demo. O plano deve ser revisado antes das tarefas definitivas.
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
| D008-02 | Janela para frente: atrasadas + hoje até hoje + 7 dias | Diverge da spec §5.1 e do plano §13 ("últimos 7 dias"). `PRESUMIDO(fis-d008)` |
| D008-04 | Cartões dinâmicos pelos temas do Perfil Fiscal | Diverge do ADR-97 e do `config/dashboard.yaml` previsto |
| D008-05 | Ordem: atrasada → prazo → relevância → criação | Diverge do ADR-96. `PRESUMIDO(fis-d008)` |
| D008-07 | Cartão de pendências só para administradoras | Leitura recebe `None` (sem o cartão) |
| D008-09 | Feed Governo inclui itens "Em avaliação" | Usa `relevancia.feed.em_avaliacao` |

### Contradições com o plano

- Rotas em `painel/web/rotas/dashboard.py` + serviço `painel/dashboard/` (o plano previa `painel/dashboard/rotas`).
  Padrão definido na fase A da 010.
- Sem schema `dashboard` nem funções SQL na demo (ADR-99 adiado): consultas Python sobre as visões das features.
  A numeração 0018 ficou livre.
- §6.2 cita colunas inexistentes (`diagnostico.vigente.estado`, `prioridade_nivel`): usar
  `diagnostico.situacao.estado_revisao` e `vigente.nivel`.
- Abas do feed: o template usa governo | mercado; as consultas usam oficiais | complementares. O mapeamento fica na rota.

### Na demo

- Dashboard em `/`: prioridades da semana, cartões por tema do Perfil, resumo dos feeds, pendências (só
  administradoras) e saúde da coleta (real). Semente da etapa 008: um item `alta` com vigência em 3 dias e um item
  com vigência não identificada.

### Cortes da demo

- Bloco Zona Franca (T10), linha do tempo (T09), bloco do plano de ação (T11), descartados (T12), CA008-14 e
  CA008-15, `/painel/estado`, CA008-16 (desempenho).

### Presumidos desta feature

`fis-d008` (janela e ordem das prioridades).
