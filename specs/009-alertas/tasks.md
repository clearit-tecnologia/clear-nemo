# Tarefas 009 — Alertas

Status: **aprovado em 15/12/2026** (Kaike) · Spec: 009 (aprovada) · Plano: `plan.md` (aprovado) · Constituição: v1.2 ·
Data: 15/12/2026 · Prazo: até 23/12/2026 (fase 1; fase 2 na próxima entrega) ·
demo 01/12: validação demonstrativa, não corresponde à versão final nem ao MVP

**Pré-requisito:** aprovação da spec 009 e do plano 009 atendida em 15/12/2026. As tarefas continuam
podendo estar bloqueadas por dependências de outras specs, listadas na coluna "Depende de / bloqueio" de cada uma.

Gerado a partir das seções 10 e 11 do `plan.md` (v2). Substitui a versão de 29/10/2026, que seguia o plano
anterior (SMTP, fila `nucleo.trabalho` e rotas em YAML). Se o plano mudar, regenere este arquivo; não edite as
tarefas à mão sem atualizar o plano (constituição, regra de processo 6).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `009-T01: ...`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- Nenhum teste usa LLM real, portal real, tenant real ou canal real (Teams/e-mail): use o canal `arquivo`
  (.eml), o servidor HTTP falso que imita o Graph e o Workflows, e o relógio injetável dos planos 001, 002 e 010.
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.

## Ordem (do plano)

Um commit por tarefa, em pt-BR, com teste junto. Nada começa antes da aprovação da spec 009 e deste plano.

- **Fase 1 — sem depender do M365** (T01 a T11, T17 e T18): começa depois da aprovação. Os alertas ficam no
  painel e em arquivo `.eml`.
- **Fase 2 — integração real** (T12 a T16): **próxima entrega**. A ligação com Teams e e-mail está em standby até
  validar como a coleta vai chegar (Kaike, 09/12 e 15/12/2026). Desvio do RF34 registrado na spec.

A T17 fecha a T12 da spec 006 (escalonamento de ação). Os números T12 a T16 ficaram com a fase 2 para manter a
numeração do plano.

## Fase 1 — tarefas

### T01 — Migração `00NN_alertas_v2.sql` + esquemas dos eventos novos
- **Entrega / CA:** base (plano §2.3 e §5)
- **Testes:** a migração cria os tipos de alerta novos, a ativação e a versão das listas; os esquemas de
  `coleta.processo_retomado`, `fila.normalizada`, `alertas.canal_falhou`, `alertas.canal_normalizado`,
  `alertas.bloqueado_privacidade` e `alertas.sem_rota` validam payloads de exemplo e recusam payloads inválidos;
  `processo_parado.processo` aceita `despachante`.
- **Depende de / bloqueio:** —
- **Resultado (16/12/2026):** `migracoes/0030_alertas_v2.sql` (número 0030 para não colidir com a faixa da 006, que
  começa na 0024). Eventos novos em `nucleo/eventos/esquemas.py`, por ora com regra "sem alerta" (as rotas são da
  T02). Testes: `tests/unidade/test_alertas_eventos_v2.py` e `tests/integracao/test_alertas_v2_migracao.py`.

### T02 — Regras novas: infraestrutura, credenciais, silêncio para a equipe ClearAI, linha de base, eventos `alertas.*`
- **Entrega / CA:** 06, 07, 10, 11 (plano §6.1)
- **Testes:**
  - CA009-07 (integração): quatro `coleta.falha` → 0 alertas (a fonte aparece `com_falha` no painel);
    `coleta.sem_sucesso_24h` → 1 alerta por lista; `fonte_normalizada` → 1 aviso por lista.
  - CA009-10 (integração): falha de parser por mais de 24 h → fiscal e equipe ClearAI recebem; o corpo da equipe
    tem fonte, URL, tipo de falha, tentativas e último sucesso, sem link e sem texto de norma.
  - CA009-11 (integração): `relevancia.avaliada` `alta` + `classificacao.extracao_falhou` → só a lista `fiscal`
    recebe; regra de `conteudo` para `equipe_clearai` → `TravaViolada` no código e CHECK no banco.
  - CA009-06 (integração): os tipos novos passam pela `GuardaPrivacidade`; fixtures com CNPJ e razão social → 0
    ocorrências no conteúdo.
  - Teste de contrato: todo tipo de evento publicado tem regra; tipo sem regra é falha alta à equipe ClearAI,
    nunca "envia para todos"; silêncio da fonte → 1 aviso por episódio à equipe ClearAI, no horário do C4.
- **Depende de / bloqueio:** T01
- **Resultado (16/12/2026):** episódios genéricos no `motor.py` (falha de coleta, processo, IA, fila, silêncio da
  fonte, canal), cada um com a sua chave; credenciais e as falhas do próprio alerta (`sem_rota`,
  `bloqueado_privacidade`) como imediatos agrupados por 24 h à equipe ClearAI. O corpo da equipe na falha de coleta
  leva URL, tipo de falha, tentativas e a última falha (CA009-10). Item novo da fonte encerra o silêncio sem aviso.
  Evento sem regra e alerta barrado publicam os eventos `alertas.*` (sem laço: eventos `alertas.*` não republicam).
  Testes: `tests/integracao/test_alertas_regras_v2.py` e `tests/unidade/test_alertas_regras.py`.
- **Resultado (16/12/2026):** Correção do §6.1 com duas transações fora de ordem. CA009-06 desconsidera apenas UUIDs técnicos de links, como a guarda. 132 testes de alertas passaram.

### T03 — Complemento com o texto do pré-diagnóstico (C3) + `responder_a` na interface `Canal`
- **Entrega / CA:** 06, 15
- **Testes:**
  - CA009-15 (integração, canal `arquivo`): `diagnostico.gerado` com alerta pai → complemento com o texto do
    pré-diagnóstico (`efeito`, `como_afeta`, `o_que_fazer`, `fundamento`) marcado "aguardando revisão — não é
    conclusão" e o link para revisar; .eml com `In-Reply-To`/`References` do pai; só à lista `fiscal`.
  - Unidade: `Canal.enviar` devolve `id_mensagem` e aceita `responder_a`; canal sem resposta → mensagem nova
    "continuação de".
  - CA009-06 (unidade): o complemento passa pela `GuardaPrivacidade`; título com CNPJ → `bloqueado_privacidade`.
- **Depende de / bloqueio:** —
- **Resultado (16/12/2026):** Complemento pela versão vigente, guarda, resposta pelo ID confirmado do canal e alternativa sem resposta. E-mail completo, cartão limitado a 28 KB. 12 testes passaram.

### T04 — Lembrete D-3 à administradora responsável; atrasos nos resumos
- **Entrega / CA:** CA006-08, CA006-09
- **Testes:**
  - CA006-08 (integração 006 + 009): ação `em_andamento` com prazo em 27/11/2026; relógio em 24/11 → 1 lembrete à
    responsável; nova execução em 24/11, 25/11 e 27/11 (dia do vencimento) → nenhum
    novo (sem "vence hoje", D006-26); prazo em 01/12/2026 (D-3 no sábado) → lembrete em
    27/11; envio registrado em `alertas.entrega`.
  - CA006-09 (integração): ação concluída antes do D-3 → 0 lembretes.
  - Sem CA: `vence_hoje` não é usado; ações atrasadas aparecem nos resumos diário e semanal.
- **Depende de / bloqueio:** `revisao.acoes_para_lembrete` da 006
- **Resultado (16/12/2026):** Consumo do contrato SQL da 006 pela caixa de entrada, sem envio coletivo. 10 testes passaram com fonte simulada e ausência registrada. Bloqueio dos CA006-08/09 reais (inclusive sábado e conclusão): revisao.acoes_para_lembrete(date,integer) ainda ausente.

### T05 — Listas: `config/alertas.yaml` + `alertas sincronizar` + `lista_versao` + conferência no envio
- **Entrega / CA:** 04, 12
- **Testes:**
  - CA009-04 (integração): `diretoria@clearit.com.br` nos ativos da `fiscal` → `sincronizar` recusa com mensagem
    pt-BR e nenhuma `lista_versao` nova; lista alterada entre o agendamento e o envio → `recusado_lista`.
  - CA009-12 (integração): `diretoria@clearit.com.br` em `equipe_clearai.ativos` → recusado.
  - Sem CA: cada sincronização gera auditoria; o YAML guarda só as listas (as rotas ficam em `regras.py`).
- **Depende de / bloqueio:** — (lista da equipe ClearAI vazia até o e-mail de alerta existir, D009-07)
- **Resultado (16/12/2026):** CLI, validação atômica, auditoria e conferência no envio. 2 testes passaram. Endereços fiscais fictícios para arquivo, equipe vazia até D009-07.

### T06 — Entregador: troca de canal, `canal_falhou`/`canal_normalizado`, aviso de falha no painel e no React
- **Entrega / CA:** 05
- **Testes:**
  - CA009-05 (integração, canais falsos): canal Teams falso fora do ar → 4 tentativas (1, 2 e 4 min), o outro
    canal entrega, `falha_envio_aberta` registrada, o painel e o React mostram "Falha no envio pelo Teams" e
    `alertas.canal_falhou` vai à equipe ClearAI; sucesso posterior → o aviso some e sai `canal_normalizado`.
- **Depende de / bloqueio:** T01
- **Resultado (16/12/2026):** Tentativas 1/2/4 min, troca, eventos e aviso até recuperação. 11 testes Python e 412 Vitest passaram. Contrato, tipos e build atualizados.

### T07 — Vigia: `processo_retomado`, `fila.normalizada`, batimento do despachante, envio de último recurso
- **Entrega / CA:** base, Princípio 5
- **Testes:** despachante parado → o vigia envia 1 alerta direto e o despachante não duplica ao voltar;
  `processo_retomado`, `fila.normalizada` e `ia.normalizada` encerram os episódios.
- **Depende de / bloqueio:** T01
- **Resultado (16/12/2026):** Extensão em alertas/vigia.py via CLI, sem editar a coleta. Normalização de fila e processo, entrega isolada e deduplicação no retorno. 11 testes passaram.

### T08 — Processo `despachante` (motor, agenda, entregador; locks; batimentos) + Compose
- **Entrega / CA:** base; 08 (regressão)
- **Testes:**
  - Segunda instância de cada laço falha ao obter o lock; cada laço publica o seu batimento `despachante:*`;
    o serviço sobe no Compose com healthcheck.
  - CA009-08 (integração, pelo despachante): item `alta` já alertado + nova ocorrência de outra fonte + elevação
    diária → nenhum alerta imediato novo.
  - Rajada (regressão do C2): 30 `alta` em 15 min → 10 individuais + 1 agrupado.
  - C4: operacional da equipe ClearAI às 22h → `agendada_para` às 8h do dia útil seguinte; segurança na hora.
- **Depende de / bloqueio:** T02, T06
- **Resultado (16/12/2026):** Despachante e healthcheck dos três laços. 15 testes passaram, incluindo rajada, deduplicação, C4, locks e estrutura do Compose. Subida real do Compose não verificada (Docker ausente).

### T09 — Agenda: diário em dias úteis, semanal com o fim de semana, resumo da linha de base, envio real das prévias
- **Entrega / CA:** 02, 03, 14
- **Testes:**
  - CA009-02 (integração): três `media` no dia → 0 imediatos; às 17h de dia útil → 1 resumo `diario:<data>` com os
    três; sábado → nada.
  - CA009-03 (integração): segunda às 7h → `semanal:<semana>` com o que houve no fim de semana, entregue antes das
    9h; despachante às 9h30 → sai e registra o atraso.
  - CA009-14 (integração): `linha_de_base_concluida` com 200 itens, 2 `alta` dos últimos 30 dias e 1 `alta` de 90
    dias → 1 resumo com os 2 recentes; 0 imediatos.
  - Sem CA: relevância `baixa` entra no semanal só como contagem (D009-10); linha de base fora dos resumos,
    só como contagem (D009-09).
- **Depende de / bloqueio:** T08
- **Resultado (16/12/2026):** Diário em dias úteis, semanal com fim de semana e atraso registrado, linha de base única por fonte após as avaliações. 8 testes passaram, incluindo captura de 200 itens e entregas em arquivo.
- **Correção (17/12/2026, revisão):** o diário de segunda começa às 00h de segunda (D009-02); antes, retomava do fim do diário de sexta e repetia o fim de semana já enviado no semanal. Teste `test_diario_de_segunda_sem_fim_de_semana`.

### T10 — Ativação + "situação na ativação"
- **Entrega / CA:** ativação (plano §7.6)
- **Testes:** ativação com 1.000 eventos antigos → 0 envios e 1 "situação na ativação" por episódio ainda
  aberto; com `ALERTAS_ATIVO=false`, os eventos ficam guardados sem perda.
- **Depende de / bloqueio:** T08
- **Resultado (16/12/2026):** Ativação transacional e única, com situação no painel fiscal sem entrega externa. Teste com 1.000 eventos, IA recuperada e indisponível, repetição e flag inativa passou.

### T11 — Segredos: `SecretStr`, filtro de log, validação de host, travas de produção
- **Entrega / CA:** 09
- **Testes:**
  - CA009-09 (integração): certificado e URLs falsos → 0 ocorrências em logs, `entrega.detalhe`, `alerta.*`,
    `evento.payload` e auditoria; `repr(settings)` mascarado; host fora da lista → recusado.
- **Depende de / bloqueio:** —
- **Resultado (16/12/2026):** SecretStr, máscara na persistência e nos logs, validação dos hosts e travas para configuração de produção. Teste de integração com certificado e URL fictícios passou.

### T17 — Canal `caixa_entrada`: escalonamento de ações da 006
- **Entrega / CA:** 16; CA006-23
- **Testes:**
  - CA009-16 / CA006-23 (integração): prazo em 07/12/2026; relógio em 14/12 → nenhum aviso; relógio em 15/12
    (6º dia útil) → 1 aviso persistente na caixa de entrada de Bianca e 1 na de Katiane (D006-16), uma vez por
    ação, prazo e destinatária (chave `escalonamento:<acao_id>:<prazo>:<destinataria>`); cada uma vê só o seu;
    feriado no intervalo não conta (contagem na função da 006). Sem responsável ativo → o aviso diz "Alguém precisa
    pegar essa atividade". Falha de processamento → o aviso fica pendente e é
    reprocessado sem duplicar. Nenhum e-mail é enviado.
- **Depende de / bloqueio:** T08; `revisao.acoes_para_escalonamento` da 006

### T18 — Diagnóstico substituto no resumo diário do fiscal
- **Entrega / CA:** base (spec §5.1, plano §6.1)
- **Testes:** `diagnostico.gerado` com `substitui_diagnostico_id` apontando para um diagnóstico aprovado ou
  ajustado → 0 alertas imediatos e 1 linha no resumo diário do fiscal com o selo "substitui diagnóstico anterior";
  nada vai à equipe ClearAI. Anterior não aprovado nem ajustado, ou campo nulo → sem linha de substituição (D006-28).
- **Depende de / bloqueio:** T09; `substitui_diagnostico_id` no payload de `diagnostico.gerado` (plano §6.2;
  formato combinado em 15/12/2026), criado na 005 pelo Vinicius (D006-29, combinado com a Ágatha em 15/12/2026)
- **Resultado (17/12/2026):** `diagnostico.gerado` com substituto de anterior aprovado ou ajustado é consumido como
  `substituicao_diario` (sem imediato) e entra no resumo diário do fiscal na seção "Diagnósticos substitutos", com o
  selo; anterior não aprovado/ajustado ou campo nulo segue o fluxo normal. Teste: `tests/integracao/test_alertas_substituicao.py`.

### Pendências da revisão de 17/12/2026 (para a fase 2)
- **T07:** o vigia envia o aviso de "despachante parado" sempre pelo `CanalArquivo`, que a T11 proíbe em produção. Na fase 2, usar o canal real da equipe ClearAI (`email_graph`).
- **T06:** `_canais_episodio` agenda o aviso de falha do Teams em `email_graph` e o de falha do e-mail em `arquivo`. Nenhum dos dois é entregue na fase 1 (em produção o entregador só roda `caixa_entrada`). Rever junto com os transportes reais.
- ~~**T09:** semanal só na segunda~~ **Resolvido em 17/12/2026:** se o despachante perde a segunda, o semanal sai no primeiro dia em que voltar, com a mesma chave da semana e aviso de atraso no log. Sem semanal anterior (ativação no meio da semana), espera a segunda. Testes `test_semanal_recuperado_na_terca` e `test_semanal_nao_sai_no_meio_da_semana_sem_anterior`.
- ~~**Menores:** traceback e linha de base~~ **Resolvidos em 17/12/2026:** o entregador voltou a usar `log.exception`, e o traceback sai mascarado pelo `FormatadorJson` (teste `test_traceback_do_canal_sem_segredo`). A linha de base que não fecha a contagem sai depois de 24 h com "Avaliados N de M itens" e um aviso no log (teste `test_base_incompleta_sai_depois_de_24h`).
- **Operação:** `alertas sincronizar` recusa (`recusado_lista`) tudo o que está pendente; não sincronizar com alertas na fila.

## Fase 2 — próxima entrega (standby)

Estas tarefas não entram nesta entrega. Ficam listadas para a numeração e a cobertura não se perderem.

### T12 — Canal `email_graph` com certificado
- **Entrega / CA:** 01, 05
- **Testes:**
  - CA009-01 (integração, Graph falso): `relevancia.avaliada` `alta` → e-mail com link para o item, enviado pelo
    e-mail de alerta, em até 15 min também no pior caso (3 falhas e sucesso na 4ª tentativa).
  - CA009-05 (integração): Graph falso com 429 e 5xx → novas tentativas e troca de canal.
- **Depende de / bloqueio:** D009-04 e aplicativo no Entra ID (administrador do M365); e-mail de alerta criado

### T13 — Canal `teams_workflows` (publicar com id + responder)
- **Entrega / CA:** 01, 05, 15
- **Testes:**
  - CA009-01 (integração, Workflows falso): o mesmo alerta chega no Teams com link.
  - CA009-15 (integração): complemento com `responder_a` = id da mensagem pai; sem o fluxo "responder" → mensagem
    nova "continuação de".
- **Depende de / bloqueio:** D009-01, D009-08 (administrador do M365)

### T14 — `seguranca.login_recusado` roteado
- **Entrega / CA:** 13
- **Testes:**
  - CA009-13 (integração): cinco `seguranca.login_recusado` da mesma conta em 10 min → 1 alerta à equipe ClearAI
    com tipo, conta, origem e horário; 0 ao fiscal.
- **Depende de / bloqueio:** evento `seguranca.login_recusado` publicado pela 010 (plano §6.2; formato combinado
  em 15/12/2026: conta, origem, provedor, motivo e horário)

### T15 — Alerta antecipado da fila de diagnóstico
- **Entrega / CA:** D005-01
- **Testes:** evento de estimativa da fila acima do limite → 1 alerta operacional à equipe ClearAI por episódio;
  normalização encerra o episódio.
- **Depende de / bloqueio:** eventos `diagnostico.fila_atrasando` e `diagnostico.fila_normalizada` publicados pela
  005 (D005-01; formato combinado em 15/12/2026)

### T16 — Runbook + `alertas testar` + homologação no tenant
- **Entrega / CA:** implantação
- **Testes:** `alertas testar` envia uma mensagem de teste por canal e lista configurada; o runbook cobre
  rotação de certificado e da URL do Workflows.
- **Depende de / bloqueio:** T12, T13

## Cobertura dos critérios de aceite

| CA | Tarefas |
| --- | --- |
| CA009-01 | T12, T13 (fase 2) |
| CA009-02 | T09 |
| CA009-03 | T09 |
| CA009-04 | T05 |
| CA009-05 | T06 (canais falsos); T12, T13 (fase 2) |
| CA009-06 | T02, T03 |
| CA009-07 | T02 |
| CA009-08 | T08 |
| CA009-09 | T11 |
| CA009-10 | T02 |
| CA009-11 | T02 |
| CA009-12 | T05 |
| CA009-13 | T14 (fase 2) |
| CA009-14 | T09 |
| CA009-15 | T03 (e-mail em arquivo); T13 (Teams, fase 2) |
| CA009-16 | T17 |

## Tarefas com dependência ou bloqueio

| Tarefa | Depende de / bloqueio |
| --- | --- |
| T02 | T01 |
| T04 | `revisao.acoes_para_lembrete` da 006 |
| T06 | T01 |
| T07 | T01 |
| T08 | T02, T06 |
| T09 | T08 |
| T10 | T08 |
| T17 | T08; `revisao.acoes_para_escalonamento` da 006 |
| T18 | T09; `substitui_diagnostico_id` na 005 (Vinicius, D006-29) |
| T12 | D009-04, aplicativo no Entra ID, e-mail de alerta (fase 2) |
| T13 | D009-01, D009-08 (fase 2) |
| T14 | evento da 010 (fase 2) |
| T15 | evento da 005 (fase 2) |
| T16 | T12, T13 (fase 2) |
