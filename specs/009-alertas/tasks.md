# Tarefas 009 — Alertas

Status: **rascunho** · Spec: 009 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026 · Semana prevista na spec: 16/11 a 20/11 ·
demo 01/12: implementado em modo demonstração (ver adendo do plano)

**Pré-requisito:** nenhuma tarefa começa antes da aprovação da spec 009 e do plano 009. As
dependências de outros planos estão na coluna "Depende de / bloqueio" de cada tarefa.

Gerado a partir das seções 10 e 11 do `plan.md`. Se o plano mudar, regenere este arquivo; não
edite as tarefas à mão sem atualizar o plano (constituição, regra de processo 6).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `009-T00: ...`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- Nenhum teste usa LLM real, portal real, tenant real ou canal real (Teams/e-mail): use os
  adaptadores `fixo`, os servidores falsos e o relógio injetável dos planos 001, 002 e 010.
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.

## Ordem e calendário (do plano)

Um commit por tarefa, em pt-BR, com teste junto. Nada começa antes da aprovação da spec 009 e deste plano.
Prioridade: T00 a T07 e T12 primeiro (falhas operacionais e de segurança já acumuladas desde a 001), depois T08 a T11 e T13 (ativação no fim da semana de 16 a 20/11).

## Tarefas

### T00 — `NNNN_alertas.sql` (schema, visões) + CHECK de `nucleo.trabalho.fila` com `alertas` + esquemas `coleta.processo_retomado`, `fila.normalizada`, `alertas.*`
- **Entrega / CA:** base
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T00 da 002, T04 do 001

### T01 — `config/alertas.yaml` + `alertas sincronizar` (listas, rotas, travas, auditoria)
- **Entrega / CA:** 04, 11 (parte), 12
- **Testes:**
  - CA009-04 (integração): `ativos` da `fiscal` com `diretoria@clearit.com.br` → `sincronizar` recusa com mensagem pt-BR; nenhuma `lista_versao` nova. Envio a destino fora da lista vigente (lista alterada no meio) → `recusado_lista`.
  - CA009-11 (integração): `relevancia.avaliada` `alta` + `classificacao.extracao_falhou` → só a lista `fiscal` tem alertas. Unidade: rota de `conteudo` para `equipe_clearai` no YAML → `sincronizar` recusa; a trava no código também recusa se o YAML for contornado.
  - CA009-12 (integração): `diretoria@clearit.com.br` em `equipe_clearai.ativos` → recusado.
- **Depende de / bloqueio:** D009-07 (lista vazia em dev)

### T02 — Rotas + travas por categoria + teste de contrato sobre todos os tipos
- **Entrega / CA:** 11
- **Testes:**
  - CA009-11 (integração): `relevancia.avaliada` `alta` + `classificacao.extracao_falhou` → só a lista `fiscal` tem alertas. Unidade: rota de `conteudo` para `equipe_clearai` no YAML → `sincronizar` recusa; a trava no código também recusa se o YAML for contornado.
- **Depende de / bloqueio:** —

### T03 — Render: modelos Jinja2 (fiscal, equipe ClearAI), cartão adaptável, `GuardaPrivacidade` na saída
- **Entrega / CA:** 06, 10 (conteúdo)
- **Testes:**
  - CA009-06 (integração + unidade): Tabelas de referência fictícias com CNPJs e razões sociais; gera um alerta de cada tipo com fixtures; nenhum CNPJ nem razão social em `assunto`, `corpo_*` e `cartao`. Unidade: um título com CNPJ válido → `bloqueado_privacidade`, sem envio.
  - CA009-10 (integração): `coleta.falha` com `parser`/`seletor_ausente` → as duas listas recebem; o corpo da equipe ClearAI tem fonte, URL, tipo, tentativas e último sucesso, sem link e sem texto da página.
- **Depende de / bloqueio:** —

### T04 — Canal e-mail `smtp` (STARTTLS, XOAUTH2 opcional) + SMTP falso
- **Entrega / CA:** 05 (parte)
- **Testes:**
  - CA009-05 (integração): Workflows falso fora do ar → 4 tentativas (`trabalho_tentativa`), e-mail entregue, `falha_envio_aberta` com Teams; a `base.html` mostra "Falha no envio pelo Teams"; `alertas.canal_falhou` → equipe ClearAI por e-mail; entrega posterior com sucesso no Teams → aviso some e sai `canal_normalizado`.
- **Depende de / bloqueio:** D009-04 (só produção)

### T05 — Canal Teams `workflows` + servidor falso
- **Entrega / CA:** 05 (parte)
- **Testes:**
  - CA009-05 (integração): Workflows falso fora do ar → 4 tentativas (`trabalho_tentativa`), e-mail entregue, `falha_envio_aberta` com Teams; a `base.html` mostra "Falha no envio pelo Teams"; `alertas.canal_falhou` → equipe ClearAI por e-mail; entrega posterior com sucesso no Teams → aviso some e sai `canal_normalizado`.
- **Depende de / bloqueio:** D009-01 (só produção)

### T06 — Entregador (fila `alertas`, tentativas, conferência da lista, `canal_falhou`/`normalizado`, `falha_envio_aberta`) + aviso na `base.html`
- **Entrega / CA:** 05, 09
- **Testes:**
  - CA009-05 (integração): Workflows falso fora do ar → 4 tentativas (`trabalho_tentativa`), e-mail entregue, `falha_envio_aberta` com Teams; a `base.html` mostra "Falha no envio pelo Teams"; `alertas.canal_falhou` → equipe ClearAI por e-mail; entrega posterior com sucesso no Teams → aviso some e sai `canal_normalizado`.
  - CA009-09 (integração): Settings com URL do Workflows, senha SMTP e segredo do Graph falsos; busca nos logs (`caplog`), `entrega.detalhe`, `alerta.*`, `evento.payload` e `auditoria` → 0 ocorrências; `repr(settings)` mascarado; variável ausente em produção → não sobe.
- **Depende de / bloqueio:** T04, T05; `base.html` (010 T01)

### T07 — Consumidor: dedup, episódios, janelas, normalização, ordem fora de sequência, rajada
- **Entrega / CA:** 07, 08, 10, 13
- **Testes:**
  - CA009-07 (integração): 4 `coleta.falha` da mesma fonte → 1 alerta por lista e 3 `episodio_evento`; `coleta.fonte_normalizada` → 1 aviso por lista e episódio encerrado. `sem_sucesso_24h` com o episódio aberto → suprimido.
  - CA009-08 (integração): Item `alta` já alertado + `coleta.ocorrencia_adicionada` e nova `relevancia.avaliada` `alta` (elevação diária) → nenhum alerta novo (UNIQUE `alta:<item>`).
  - CA009-10 (integração): `coleta.falha` com `parser`/`seletor_ausente` → as duas listas recebem; o corpo da equipe ClearAI tem fonte, URL, tipo, tentativas e último sucesso, sem link e sem texto da página.
  - CA009-13 (integração): 5 `seguranca.login_recusado` da mesma conta em 10 min → 1 alerta à equipe ClearAI (tipo, conta, origem, horário); 0 ao fiscal; o 6º evento 2 h depois → novo episódio.
- **Depende de / bloqueio:** T02, T03

### T08 — Alta imediato + complemento de diagnóstico
- **Entrega / CA:** 01
- **Testes:**
  - CA009-01 (integração): Evento `relevancia.avaliada` `alta` com o relógio em T. O despachante (laços em teste) entrega Teams e e-mail às duas administradoras com o link `/itens/<id>`; `entrega.terminada_em - evento.ocorrido_em ≤ 15 min` também no pior caso (Teams falha 3× e passa na 4ª).
- **Depende de / bloqueio:** contrato da 004/005 (§6.2); D009-03

### T09 — Agenda + resumo diário
- **Entrega / CA:** 02
- **Testes:**
  - CA009-02 (integração): Três `relevancia.avaliada` `media` no dia → 0 alertas imediatos; às 17h (relógio) → 1 alerta `diario:<data>` com os três; nova execução → nada.
- **Depende de / bloqueio:** D009-02

### T10 — Resumo semanal
- **Entrega / CA:** 03
- **Testes:**
  - CA009-03 (integração): Segunda 07h00 → `semanal:<semana>` criado; canais falsos com uma falha temporária → entregue antes das 09h00; despachante iniciado às 09h30 → sai assim mesmo e o atraso é registrado.
- **Depende de / bloqueio:** `ordenar()` (006 T00); D009-10

### T11 — Lembretes D-3 (006)
- **Entrega / CA:** CA006-08, CA006-09
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** 006 T01

### T12 — Processo `despachante` (3 laços, locks, batimentos), serviço no Compose; `vigia`: batimento do despachante, envio de último recurso, `processo_retomado`, `fila.normalizada`
- **Entrega / CA:** base, P5
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T06, T07

### T13 — `alertas ativar` + "situação na ativação"
- **Entrega / CA:** ativação
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T12

### T14 — Segredos: `SecretStr`, filtro de log, validação de host da URL, travas de produção
- **Entrega / CA:** 09
- **Testes:**
  - CA009-09 (integração): Settings com URL do Workflows, senha SMTP e segredo do Graph falsos; busca nos logs (`caplog`), `entrega.detalhe`, `alerta.*`, `evento.payload` e `auditoria` → 0 ocorrências; `repr(settings)` mascarado; variável ausente em produção → não sobe.
- **Depende de / bloqueio:** —

### T15 — (Condicional) Canal `graph` e/ou `bot`
- **Entrega / CA:** 05
- **Testes:**
  - CA009-05 (integração): Workflows falso fora do ar → 4 tentativas (`trabalho_tentativa`), e-mail entregue, `falha_envio_aberta` com Teams; a `base.html` mostra "Falha no envio pelo Teams"; `alertas.canal_falhou` → equipe ClearAI por e-mail; entrega posterior com sucesso no Teams → aviso some e sai `canal_normalizado`.
- **Depende de / bloqueio:** D009-04 = Graph / D009-01 = bot

### T16 — Runbook: Workflows com conta de serviço, relay/OAuth ou Graph, `alertas testar`, rotação
- **Entrega / CA:** implantação
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** D009-01, D009-04, D009-07, D009-08

## Cobertura dos critérios de aceite

| CA | Tarefas |
| --- | --- |
| CA009-01 | T08 |
| CA009-02 | T09 |
| CA009-03 | T10 |
| CA009-04 | T01 |
| CA009-05 | T04, T05, T06, T15 |
| CA009-06 | T03 |
| CA009-07 | T07 |
| CA009-08 | T07 |
| CA009-09 | T06, T14 |
| CA009-10 | T03, T07 |
| CA009-11 | T01, T02 |
| CA009-12 | T01 |
| CA009-13 | T07 |

## Tarefas com dependência ou bloqueio

| Tarefa | Depende de / bloqueio |
| --- | --- |
| T00 | T00 da 002, T04 do 001 |
| T01 | D009-07 (lista vazia em dev) |
| T04 | D009-04 (só produção) |
| T05 | D009-01 (só produção) |
| T06 | T04, T05; `base.html` (010 T01) |
| T07 | T02, T03 |
| T08 | contrato da 004/005 (§6.2); D009-03 |
| T09 | D009-02 |
| T10 | `ordenar()` (006 T00); D009-10 |
| T11 | 006 T01 |
| T12 | T06, T07 |
| T13 | T12 |
| T15 | D009-04 = Graph / D009-01 = bot |
| T16 | D009-01, D009-04, D009-07, D009-08 |
