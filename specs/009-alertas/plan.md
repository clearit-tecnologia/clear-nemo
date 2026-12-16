# Plano 009 — Alertas

Status: **aprovado em 15/12/2026** (Kaike; v2, revisão de 09/12/2026, atualizado em 14/12 e 15/12/2026) · Spec: 009 (aprovada) · Prazo: até 23/12/2026 (fase 1) · Constituição: v1.2 · Base: planos 001, 002 e 010 e o código da demo (`migracoes/0019_alertas.sql`, `src/painel/alertas/`) · Integração real com Teams e e-mail **em standby** (Kaike, 09/12/2026)

> **Sobre esta revisão.** Esta versão substitui o plano de 29/10/2026 e o adendo de 01/12/2026 (commit `0a04f39`;
> cópia de trabalho em git). Ela parte do que a demo já implementou, incorpora as resoluções C2 a C5 de 30/11, as
> respostas do Kaike de 09/12 (C3 reaberto, e-mail de alerta como remetente, standby da integração) e as decisões
> já fechadas em outras specs (D001-14, D001-16, D001-17, D004-13, D005-01, D006-01, D006-03, D010-07, D010-08).
> O que segue em aberto está na §13. As decisões técnicas desta revisão, aprovadas em 09/12/2026,
> estão na §14. As tarefas definitivas (`tasks.md`) foram reescritas em 15/12/2026 a partir das §10 e §11.

## 0. O que mudou em relação à versão de 29/10

| Tema | Versão de 29/10 | Esta versão | Origem |
| --- | --- | --- | --- |
| Falha de coleta | `coleta.falha` gerava alerta imediato | Só `coleta.sem_sucesso_24h` alerta; a falha isolada fica no painel | D001-16, spec §5.1 (já assim na demo) |
| Regras de roteamento | Mapa em `config/alertas.yaml` | Regras em Python (`regras.py`) + teste de contrato; o YAML guarda só as listas permitidas | Demo; ADR-72 revisto |
| Entrega | Fila `nucleo.trabalho` (fila `alertas`) | Linhas de `alertas.entrega` com `agendada_para` (só inserção) | Demo; ADR-71 revisto |
| E-mail | SMTP primeiro, Graph previsto | Só Graph, com certificado e app separado do login; remetente = e-mail de alerta | C5, D009-04, Kaike 09/12 |
| Teams | Workflows com resposta 202 | Workflows com resposta síncrona (devolve o id da mensagem) para responder na mesma conversa | C3 reaberto (Kaike 09/12) |
| Complemento do diagnóstico | Só "pronto para revisão" + link | Leva o texto do pré-diagnóstico, marcado "aguardando revisão — não é conclusão" | C3 reaberto, CA009-15 |
| Rajada | 10 por tipo por hora | Zona Franca individual; reavaliação diária agrupada; janela de 15 min com 10 + 1 agrupado | C2, D004-13 (já na demo) |
| Horário da equipe ClearAI | Envio 24×7 | Operacionais retidos até as 8h do dia útil; segurança sempre na hora | C4 (presumido, já na demo) |
| Resumo diário / fim de semana | 17h, todos os dias (suposição) | Dias úteis, 17h; o fim de semana entra no semanal de segunda | D009-02 |
| Novos tipos | — | Silêncio da fonte, bloqueio de fonte, resumo da linha de base, diff de NT que falhou, eventos da spec 003 | D009-12, D009-13, D001-14 |
| Lembretes e escalonamentos | D-3 e aviso após vencimento | D-3 à administradora responsável; escalonamento às duas administradoras (D006-16) após mais de 5 dias úteis completos na caixa de entrada da aplicação (não conta fins de semana e feriados); e-mail futuro | D006-01, D006-03, D006-16, spec 006 §5.3 |

## 1. Resumo

- **Motor** (já na demo): consome o outbox `nucleo.evento` (consumidor `alertas`), aplica as regras, as travas
  por categoria, a deduplicação, os episódios e a rajada, e grava `alertas.alerta` + as entregas agendadas **na
  mesma transação** do consumo.
- **Processo `despachante`** (novo, mesma imagem): três laços contínuos —
  - **motor**: varredura de 30 s sobre os eventos pendentes;
  - **agenda**: resumo diário (dias úteis, 17h), semanal (segunda, gerado às 7h, entregue até 9h), lembretes D-3
    e o fechamento das janelas de rajada;
  - **entregador**: envia as entregas vencidas, com novas tentativas em 1, 2 e 4 min.
- **Travas por categoria no código e no banco**: `conteudo` nunca vai à equipe ClearAI; `seguranca` nunca vai ao
  fiscal; tipo sem regra é falha alta.
- **Duas listas fechadas** (`fiscal`, `equipe_clearai`): permitidos versionados em `config/alertas.yaml`, ativos
  em `alertas.destinatario`; cada envio confere o destinatário de novo.
- **Canais atrás de uma interface única** (`canais/base.py`): `arquivo` (.eml, já na demo), `email_graph` e
  `teams_workflows`. Os dois reais ficam para a fase 2 (standby).
- **Alerta alto em até 15 min**: varredura de 30 s, entrega imediata, novas tentativas em 1, 2 e 4 min; pior caso
  perto de 8 min.
- **Falha alto**: falha de canal → novas tentativas → o outro canal entrega igual → aviso no painel + alerta
  à equipe ClearAI. Despachante parado → o `vigia` envia direto um único alerta (último recurso).
- **Ativação sem despejo**: os eventos acumulados antes da ativação são marcados como consumidos; só os episódios
  ainda abertos geram "situação na ativação".
- Linha de base não gera alerta imediato (há um resumo único por fonte). Nenhum alerta leva dado de cliente ou
  fornecedor (`GuardaPrivacidade` na gravação e de novo no envio). Segredos só em env ou cofre.

## 2. Contexto técnico

### 2.1 O que a demo já tem e o que muda

| Módulo | Estado na demo | Nesta versão |
| --- | --- | --- |
| `motor.py` | Consumo, savepoint por evento, dedup, episódios, rajada, continuação | Ajustar: complemento com texto (C3), novos tipos (§6.1), chamado pelo despachante |
| `regras.py` | Regra para cada tipo do `REGISTRO`; travas; `momento_entrega` (C4) | Ajustar: infraestrutura, credenciais, silêncio, linha de base, eventos novos (§6.1) |
| `rajada.py` | C2 completo | Mantém |
| `corpo.py` + `modelos/*.j2` | Corpo texto/HTML, guarda de privacidade, blocos para o React | Ajustar: modelo do complemento com texto; modelos novos |
| `entrega.py` | Entregador com tentativas 1/2/4 min, conferência da lista, guarda no envio | Ajustar: troca de canal na falha (CA009-05), `canal_falhou`/`canal_normalizado` |
| `resumos.py` | Prévias do diário e do semanal (`previa = true`) | Ajustar: envio real pela agenda; fim de semana no semanal; contagem de `baixa` |
| `lembretes.py` | `lembrete_d3`, `vence_hoje`, `escalar` | Manter `lembrete_d3`; implementar `escalar` no canal caixa de entrada (§6.4); não usar `vence_hoje` |
| `consultas.py` | Tela `/alertas` só da lista `fiscal` | Ajustar: aviso "falha no envio" (CA009-05) |
| `canais/arquivo.py` | .eml com `In-Reply-To`/`References` | Mantém (dev, CI e homologação) |
| `canais/base.py` | Interface `Canal` | Ajustar: devolver `id_mensagem` e aceitar `responder_a` (C3) |
| `presumidos.py` | `c4-horario-clearai`, `m365-email`, `m365-teams`, `m365-clearai` | Atualizar descrições (remetente = e-mail de alerta) |
| — | Não existe | Novo: `despachante.py`, `agenda.py`, `ativacao.py`, `listas.py`, `canais/email_graph.py`, `canais/teams_workflows.py`, rota de último recurso no `vigia` |

### 2.2 Reusa, sem mudança

| Item | Uso na 009 |
| --- | --- |
| `nucleo.evento` + `nucleo.evento_consumo` + `nucleo.eventos.consumir` (002) | Consumidor `alertas` |
| `nucleo.batimento` + `vigia` | Batimentos `despachante:*`; o vigia vigia o despachante |
| `nucleo.auditoria`, `nucleo.tempo`, `nucleo.logs`, `nucleo.config` (`SecretStr`) | Listas auditadas; horários de São Paulo; segredos mascarados |
| `GuardaPrivacidade` (002) | Barra CNPJ/CPF no corpo, na gravação e no envio |
| Jinja2 (010), httpx (001), authlib (010) | Modelos; chamadas ao Graph e ao Workflows; token por credencial de cliente com certificado |
| `PAINEL_WEB_URL_PUBLICA` (010) | Links do fiscal para o painel (só abrem na VPN, D010-07) |

### 2.3 Mudanças na base (justificadas)

| Mudança | Por quê |
| --- | --- |
| Despachante em processo próprio | Se rodasse no `vigia`, o `vigia` parado nunca seria alertado, e envios lentos atrasariam a regra das 24 h (ADR-70) |
| `vigia` confere o batimento do despachante e, parado, envia direto um único alerta | Ninguém mais conseguiria avisar (P5) |
| Eventos novos: `coleta.processo_retomado`, `fila.normalizada` (vigia), `alertas.canal_falhou`, `alertas.canal_normalizado`, `alertas.bloqueado_privacidade`, `alertas.sem_rota` | Sem retorno não há como encerrar episódio nem mandar a normalização (§5.4 da spec) |
| `processo_parado.processo` aceita `despachante` | Rota de último recurso |
| Migração `00NN_alertas_v2.sql` (§5) | Tipos de alerta novos, ativação, versão das listas |

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | O alerta mostra o papel do item ("sinal de mercado — ato oficial ainda não localizado"; "proposição legislativa — ainda não é norma"), lido de `coleta.item`. |
| P2 A IA interpreta, não calcula | A 009 não chama IA. O complemento reproduz o texto do pré-diagnóstico já gerado pela 005, sem acrescentar nada, e com a marca "aguardando revisão — não é conclusão". |
| P3 Humano no circuito | O pré-diagnóstico chega marcado como não revisado e leva ao painel para revisar. Lembretes e escalonamentos só se aplicam a ações aprovadas (006); escalonamento é aviso informativo na caixa de entrada e não altera estado da ação. |
| P4 Privacidade | Modelos só com campos permitidos; `GuardaPrivacidade` na gravação e no envio (`bloqueado_privacidade`). Certificado do Graph e URLs do Workflows só como `SecretStr` em env ou cofre; o destino é registrado pelo nome lógico. |
| P5 Falhar alto | Falha de canal → tentativas → outro canal → aviso no painel + alerta à equipe ClearAI. Tipo sem regra → `alertas.sem_rota`. Despachante parado → o vigia avisa. Produção não sobe com lista ativa vazia ou canal sem configuração. |
| P6 CPU primeiro | E/S leve, um envio por vez, timeouts curtos. |
| P7 Rastreabilidade | Alerta, entrega (cada tentativa), episódio, versão de lista e ativação são imutáveis; o alerta guarda os eventos de origem (`alerta_evento`) e a versão do modelo. |
| P8 Simplicidade | Um processo novo, da mesma imagem. Regras em código, sem DSL. Nenhuma dependência de execução nova. |
| P9 pt-BR e São Paulo | Modelos e assuntos em pt-BR; datas `dd/mm/aaaa hh:mm` de São Paulo. |
| P10 Cada informação a quem age | Duas listas fechadas; travas no código e em CHECK no banco; conferência no envio. O e-mail de alerta é só o remetente: enviar por ele não muda quem recebe. |

## 4. Arquitetura

```mermaid
flowchart LR
  subgraph VM["VM on-prem (Nutanix) - Docker Compose"]
    COL["coletor (001)"] -- "coleta.*, seguranca.*" --> DB
    TRB["trabalhador (002/004/005)"] -- "classificacao.*, relevancia.*, diagnostico.*, ia.*" --> DB
    WEB["web (010/006)"] -- "seguranca.*, revisao.*, acao.*" --> DB
    VIG["vigia: 24 h, silêncio, batimentos, fila"] -- "sem_sucesso_24h, fonte_em_silencio, processo_parado/retomado, fila.*" --> DB
    subgraph DSP["despachante (novo)"]
      MOT["motor: regras, travas, dedup, episódios, rajada"]
      AGE["agenda: diário, semanal, lembretes, escalonamentos, janelas"]
      ENT["entregador: tentativas, troca de canal"]
    end
    DB[("PostgreSQL: nucleo, alertas + visões 004/005/006")]
    MOT <--> DB
    AGE <--> DB
    ENT <--> DB
    VIG -. "despachante parado: envio direto" .-> CAN
  end
  ENT --> CAN["Canais"]
  CAN --> ARQ["arquivo (.eml): dev, CI, homologação"]
  CAN --> TEAMS["Teams: Workflows (fase 2)"]
  CAN --> MAIL["E-mail: Graph, remetente = e-mail de alerta (fase 2)"]
  TEAMS --> FISC["Canal do time fiscal"]
  MAIL --> FISC
  MAIL --> CLAI["E-mail de alerta (equipe ClearAI)"]
```

**Fluxo de um evento**
1. O motor lê os eventos sem consumo para `alertas` (lock consultivo `despachante:motor`; uma segunda instância
   falha alto).
2. `regras.rotear` devolve os destinos já conferidos contra as travas. Tipo sem regra → `alertas.sem_rota`.
3. Conforme o modo: imediato (com rajada e dedup), continuação, abertura/encerramento de episódio, resumo
   (o evento só é marcado; o conteúdo vem do estado na hora do resumo) ou sem alerta.
4. Grava `alertas.alerta` (um por lista, `chave_dedup` UNIQUE), `alerta_evento`, as entregas agendadas (uma por
   canal, com `agendada_para` = `momento_entrega`, C4) e o `evento_consumo`, numa única transação, num savepoint
   por evento. A entrega `caixa_entrada` e seu estado de sucesso também são gravados na transação local; a chave
   única do alerta torna segura a repetição do consumidor.
5. O entregador pega as entregas vencidas, confere os destinatários contra a lista vigente, passa o corpo pela
   guarda, envia, grava uma nova linha em `alertas.entrega` e agenda a nova tentativa se for o caso.

## 5. Modelo de dados

**Já existe (0019, demo):** `alertas.destinatario` (mutável declarada: nome, `ator_id`, ativo), `alerta`,
`alerta_evento`, `entrega` (só inserção; a última linha por alerta e canal vale), `leitura` (mutável declarada),
`episodio`, `episodio_encerramento`; visões `situacao_entrega` e `episodio_aberto`. Travas ALR-01/ALR-02 em CHECK.

**Migração nova `00NN_alertas_v2.sql`:**

| Mudança | Conteúdo |
| --- | --- |
| `alerta.tipo_alerta` | Acrescenta `resumo_linha_de_base`, `silencio_fonte`, `infraestrutura`, `situacao_ativacao`, `despachante_parado`, `canal`, `escalonamento_acao` |
| `alertas.lista_versao` | `id`, `lista`, `numero` (UNIQUE com a lista), `permitidos` text[], `autor`, `justificativa`, `criado_em`; visão `lista_vigente`. O `destinatario.endereco` ativo precisa estar em `permitidos` da versão vigente (conferido na sincronização e no envio) |
| `alertas.ativacao` | `id`, `ativado_em`, `eventos_ignorados`, `episodios_abertos`, `ator`, `justificativa` |
| `alertas.falha_envio_aberta` (visão) | Alertas da lista `fiscal` com `falha_definitiva` num canal e sem sucesso posterior no mesmo canal; base do aviso "Falha no envio pelo Teams em dd/mm/aaaa hh:mm" (CA009-05) |

**Chaves de deduplicação**

| Alerta | `chave_dedup` |
| --- | --- |
| Relevância alta | `alta:<item_id>:<lista>` (uma vez por item, CA009-08) |
| Complemento | `complemento:<diagnostico_id>` |
| Episódio | `ep:<episodio_id>:abertura` / `ep:<episodio_id>:normalizacao` |
| Resumos | `diario:<aaaa-mm-dd>` / `semanal:<aaaa-Www>` / `linha_de_base:<fonte>` |
| Lembrete | `lembrete:<acao_id>:<prazo>:lembrete_d3` |
| Escalonamento de ação | `escalonamento:<acao_id>:<prazo>:<destinataria>` (único por ação, vencimento e destinatária; reprogramação cria nova chave; D006-16) |
| Despachante parado | `despachante_parado:<batimento_ultimo_em>` (mesma chave no vigia e no despachante) |

## 6. Regras e contratos

### 6.1 Regras por tipo de evento

Travas fixas no código (`conferir_trava`) e no banco. "Demo" diz o que já está implementado.

| Evento | Destino | Modo | Agrupamento | Demo |
| --- | --- | --- | --- | --- |
| `relevancia.avaliada` `alta` | fiscal | imediato (rajada C2) | `alta:<item>` | ok |
| `relevancia.avaliada` `media` / `baixa` | fiscal | resumo diário / semanal | — | ok |
| `relevancia.avaliada` com `linha_de_base` | — | sem alerta | — | ok |
| `diagnostico.gerado` | fiscal | complemento **com o texto do pré-diagnóstico** se o item já teve alerta `alta`; senão resumo diário | `complemento:<diag>` | ajustar (C3) |
| `classificacao.extracao_falhou`, `classificacao.pendente`, `classificacao.diff_nt_falhou`, `relevancia.pendente`, `diagnostico.falhou` | fiscal | imediato (falha de processamento) | `<tipo>:<item>` | ok |
| `classificacao.vigencia_nao_identificada` | fiscal | resumo diário (contagem pela fila de revisão) | — | ok |
| `diagnostico.gerado` com `substitui_diagnostico_id` apontando para um diagnóstico aprovado ou ajustado (D006-28) | fiscal | resumo diário, com o selo "substitui diagnóstico anterior" | — | **novo** (spec 006 §5.1; depende da marca de substituição, §6.2) |
| `coleta.falha` | — | sem alerta (só painel) | — | ok |
| `coleta.sem_sucesso_24h` / `coleta.fonte_normalizada` | fiscal + equipe ClearAI | abertura / normalização | `falha:<fonte>` | ok |
| `coleta.fonte_em_silencio` | fiscal: resumo diário; equipe ClearAI: aviso operacional | episódio até o próximo item novo da fonte | `silencio:<fonte>` | ajustar (só fiscal hoje) |
| `seguranca.acesso_bloqueado` | equipe ClearAI imediato; fiscal: "fonte suspensa" no resumo diário, sem detalhe de segurança | `bloqueio:<fonte>`, 24 h | ok |
| `seguranca.credencial_ausente`, `seguranca.credencial_recusada` | equipe ClearAI | imediato | `<tipo>:<fonte>`, 24 h | **novo** (hoje sem alerta) |
| `coleta.processo_parado` / `coleta.processo_retomado` | fiscal + equipe ClearAI | abertura / normalização | `processo:<nome>` | **novo** (hoje sem alerta; `retomado` não existe) |
| `ia.indisponivel` / `ia.normalizada` | fiscal + equipe ClearAI | abertura / normalização | `ia:<adaptador>` | **novo** (hoje sem alerta) |
| `fila.atrasada` / `fila.normalizada` | fiscal + equipe ClearAI | abertura / normalização | `fila:<fila>` | **novo** (hoje sem alerta; `normalizada` não existe) |
| `coleta.linha_de_base_concluida` | fiscal | resumo da linha de base (itens `alta` dos últimos 30 dias) | `linha_de_base:<fonte>` | **novo** (CA009-14) |
| `mapa.sugestao_registrada`, `referencia.carga_recebida` | fiscal | resumo diário (decisão pendente) | — | ok (D009-13) |
| `seguranca.login_recusado` (a publicar pela 010, §6.2) | equipe ClearAI | imediato | `login:<conta>`, 60 min | **novo** (CA009-13) |
| Estimativa da fila de diagnóstico acima de 1 h (a publicar pela 005, §6.2) | equipe ClearAI | aviso operacional | `fila_diagnostico`, até normalizar | **novo** (D005-01) |
| `alertas.canal_falhou` / `alertas.canal_normalizado` | equipe ClearAI | imediato pelo **outro** canal / aviso | `canal:<canal>:<lista>`; não gera novo `canal_falhou` | **novo** |
| `alertas.bloqueado_privacidade`, `alertas.sem_rota` | equipe ClearAI | imediato | `<tipo>:<tipo_origem>`, 24 h | **novo** |
| Demais (`coleta.item_criado`, `ocorrencia_adicionada`, `*_nova_versao`, `capitulo_alterado`, `tramitacao`, `vinculo_criado`, `classificacao.texto_extraido`, `concluida`, `diff_*_gerado`, `perfil.*`, `mapa.status_alterado`, `mapa.sugestao_decidida`, `referencia.carga_decidida`, `revisao.*`, `acao.*`) | — | sem alerta | — | ok |

O teste de contrato percorre `nucleo.eventos.esquemas.REGISTRO` e falha se algum tipo não tiver regra (já existe
na demo). Ordem fora de sequência: falha mais antiga que a normalização já consumida da mesma chave não abre
episódio. Os operacionais da equipe ClearAI respeitam o horário do C4 (`momento_entrega`); segurança sai sempre na
hora; o fiscal recebe na hora.

### 6.2 Exigido de outras features

| Feature | Contrato | Situação |
| --- | --- | --- |
| 001 (vigia) | `coleta.sem_sucesso_24h`, `coleta.fonte_em_silencio` (já publicados); **novos** `coleta.processo_retomado` e `fila.normalizada`; `processo_parado` com `despachante` | Os novos entram nas tarefas desta feature (T07) |
| 004 | `relevancia.avaliada` com `relevancia_final`, `linha_de_base`, `gatilho` (`reavaliacao_diaria`), trilha | Já publicado |
| 005 | `diagnostico.gerado` com `diagnostico_id`; texto do pré-diagnóstico lido de `diagnostico.vigente` (`conteudo`: `efeito`, `como_afeta`, `o_que_fazer`, `fundamento`) para o complemento (C3); **evento novo** de estimativa da fila acima de 1 h e de normalização (D005-01) | Texto: já existe. Formatos combinados (Kaike, 15/12/2026): marca `substitui_diagnostico_id` (uuid, opcional, aponta para o diagnóstico anterior do mesmo item) em `diagnostico.vigente`/`situacao` e no payload de `diagnostico.gerado`, criado na 005 pelo Vinicius (D006-29, combinado com a Ágatha em 15/12/2026); eventos `diagnostico.fila_atrasando` (itens na fila, estimativa do mais atrasado, horário) e `diagnostico.fila_normalizada`, na próxima entrega. |
| 006 | `revisao.acoes_para_lembrete(p_hoje, p_dias)` e `revisao.acoes_para_escalonamento(p_hoje)`; ações atrasadas continuam disponíveis para os resumos | Contratos definidos no plano 006; T17 implementa consumo e entrega |
| 010 | **Evento `seguranca.login_recusado`** (hoje a recusa só vai à auditoria, em `auditoria_web.login_recusado`); alerta de vencimento do certificado só se a D010-10 for confirmada | Formato combinado (Kaike, 15/12/2026): evento no outbox com conta, origem (IP), provedor, motivo e horário, sem senha nem token; próxima entrega |

### 6.3 Conteúdo por tipo

- **Fiscal, relevância alta:** título, fonte, relevância e motivo, vigência (`dd/mm/aaaa` ou "não identificada"),
  marca de papel, link `/itens/<id>`.
- **Fiscal, complemento (C3):** cabeçalho fixo "Pré-diagnóstico — aguardando revisão, não é conclusão"; do
  pré-diagnóstico como a 005 gravou, sem edição: efeito, "como afeta", os títulos de "o que fazer" e os
  fundamentos citados (truncado com "ver o restante no painel" acima do limite do cartão); link para revisar. Passa pela `GuardaPrivacidade`. Vai na mesma conversa (Teams: resposta ao
  `id_mensagem` do alerta pai; e-mail: `In-Reply-To`/`References`).
- **Equipe ClearAI:** falha de coleta — fonte, URL, tipo de falha, tentativas, data e hora da falha e do último
  sucesso; segurança — tipo, data e hora, conta e origem; silêncio — fonte, último item novo e limite esperado.
  **Nada** de texto de norma, diagnóstico ou link.
- **Resumo diário** (dias úteis, 17h; só se houver conteúdo): itens `media` desde o último diário, diagnósticos
  aguardando revisão, vigências não identificadas, decisões pendentes da spec 003, fontes em silêncio ou
  suspensas, ações atrasadas.
- **Resumo semanal** (segunda, entregue até 9h; sempre enviado, como prova de vida): novidades desde o semanal
  anterior, **inclusive o fim de semana** (lista das `alta`, contagem de `media` e de `baixa` com link), "Comece
  por aqui" + as 5 primeiras da ordem sugerida, vigências nos próximos 30 dias, ações vencendo em 7 dias e
  atrasadas, diagnósticos pendentes, fontes com falha na semana.
- **Resumo da linha de base:** por fonte, uma vez: itens `alta` da linha de base publicados nos últimos 30 dias
  (janela e corte parametrizáveis, D001-14).
- **Lembrete D-3:** descrição da ação, prazo, item e link para a administradora responsável.
- **Escalonamento:** aviso na caixa de entrada de Bianca e de Katiane (D006-16), com a responsável atual, após mais
  de 5 dias úteis completos de atraso (fins de semana e feriados não contam); sem responsável ativa, o aviso diz
  "Alguém precisa pegar essa atividade". E-mail fica para fase posterior.
- Limite do cartão do Teams (~28 KB): truncar com "ver o restante no painel"; o e-mail leva a versão completa.

### 6.4 Lembretes e escalonamento (D006-01, D006-03, D006-16, D006-19, spec 006 §5.3)

- O **lembrete D-3** vai à administradora responsável pela ação.
- Ação aberta com mais de 5 dias úteis completos de atraso: criar aviso persistente na caixa de entrada da
  aplicação para **as duas administradoras**, Bianca e Katiane, uma linha por destinatária (D006-16, 15/12/2026,
  prevalece sobre a "administradora alocada" da versão anterior); dispara no 6º dia útil (D006-19). Fins de
  semana e feriados não contam conforme o calendário útil compartilhado. O prazo do MVP difere dos 2 dias úteis previstos pela RN23 oficial; não altera o texto da RN23.
- O consumidor agendado consulta `revisao.acoes_para_escalonamento(p_hoje)` da 006 e cria o alerta no canal
  `caixa_entrada` (`alertas.escalonamento`); não depende de evento de domínio ou de envio por canal externo. Se a
  função ainda não existir no banco, nada é gerado e isso vai ao log.
- Contrato esperado da função (a fechar com a 006): uma linha por destinatária com `acao_id`, `prazo`, `descricao`,
  `item_id`, `dias_uteis_atraso`, `destinataria_ator_id`, `responsavel_ator_id`, `responsavel_nome` e, opcional,
  `chave`.
- O aviso é pessoal (`para_ator` = destinatária; a migração 0022 exige o campo): na caixa de entrada, cada
  administradora vê, lê e marca só o seu. Alertas sem `para_ator` continuam visíveis para toda a lista.
- Se não houver responsável ativa, o aviso diz "Alguém precisa pegar essa atividade".
- Chave idempotente `escalonamento:<acao_id>:<prazo>:<destinataria>`; persistir o aviso antes de mostrá-lo. Falha de
  processamento mantém o aviso pendente, registra tentativas e reprocessa sem criar outra notificação.
  E-mail não faz parte deste MVP e poderá ser adicionado posteriormente.
- Atrasadas continuam aparecendo nos resumos diários e semanais.

## 7. Canais e configuração

### 7.1 Interface

`Canal.enviar(alerta, destinatarios, responder_a: str | None) -> Resultado(resultado, codigo, detalhe,
id_mensagem)`. O entregador não conhece o transporte. `responder_a` é o `id_mensagem` da entrega bem-sucedida do
alerta pai no mesmo canal.

O canal interno `caixa_entrada` grava notificações destinadas a identidades autenticadas da aplicação; usa
`ator_id`, não endereços de e-mail. A gravação é idempotente pela chave de deduplicação do alerta e não depende
do Graph ou do Teams. O alerta fica disponível na caixa de entrada da aplicação e sua leitura usa
`alertas.leitura`; a entrega registra sucesso ou falha em `alertas.entrega`.

### 7.2 E-mail pelo Microsoft Graph (fase 2)

- Aplicativo próprio no Entra ID, **separado do login da 010**, autenticado por **certificado** (D010-10), com
  `Mail.Send` de aplicativo **restrito à caixa do e-mail de alerta** (política de acesso do Exchange Online).
- Remetente: o **e-mail de alerta** que a equipe vai criar (Kaike, 09/12/2026); ele também é o destino da equipe
  ClearAI.
- Um e-mail por destinatário, para registrar o resultado de cada um. Resposta 202 = `aceito` (R2).
- A continuação leva `In-Reply-To`/`References` com o Message-ID do alerta pai (como o canal `arquivo` já faz).

### 7.3 Teams pelo Workflows (fase 2)

- Dois fluxos por destino, criados por uma conta de serviço (D009-08):
  1. **publicar**: gatilho HTTP → publica o cartão no canal → **responde de forma síncrona com o id da mensagem**;
  2. **responder**: gatilho HTTP com o id da mensagem pai → responde na mesma conversa.
- Sem o fluxo "responder" (ou se o tenant não permitir resposta síncrona), o complemento sai como mensagem nova
  "continuação de" e isso fica registrado na entrega. Confirmar com o administrador do M365 (D009-01).
- Bot do Teams fica fora: exige endpoint alcançável pela Microsoft, o que conflita com a D010-07 (só VPN).

### 7.4 Variáveis de ambiente (prefixo `PAINEL_`)

| Variável | Uso | Ausente ou inválida |
| --- | --- | --- |
| `ALERTAS_ATIVO` | `false` até a ativação (§7.6) | `false`: o motor não roda; nada se perde |
| `ALERTAS_CANAIS` | `arquivo,caixa_entrada` (dev/demo) / `caixa_entrada,email_graph,teams_workflows` | o MVP pode operar com `caixa_entrada`; canais externos dependem da fase M365 |
| `ALERTAS_SAIDA_DIR` | Pasta do canal `arquivo` | usa `ARQUIVOS_DIR/alertas` |
| `EMAIL_REMETENTE` | E-mail de alerta | não sobe com `email_graph` |
| `GRAPH_TENANT_ID`, `GRAPH_CLIENT_ID`, `GRAPH_CERTIFICADO` (caminho), `GRAPH_CERTIFICADO_SENHA` (`SecretStr`) | App do e-mail | não sobe com `email_graph` |
| `TEAMS_FISCAL_URL_PUBLICAR`, `TEAMS_FISCAL_URL_RESPONDER` (`SecretStr`) | Gatilhos do Workflows (contêm `sig`) | não sobe com `teams_workflows`; host fora de `*.logic.azure.com` / `*.powerplatform.com` → não sobe |

### 7.5 `config/alertas.yaml` (só listas e agenda)

```yaml
versao_formato: 2
listas:
  fiscal:         { permitidos: ["<e-mail da Bianca>", "<e-mail da Katiane>"], teams: [fiscal] }
  equipe_clearai: { permitidos: ["<e-mail de alerta>"], teams: [] }   # D009-07; sem canal do Teams por enquanto
agenda:
  resumo_diario:  { hora: "17:00", dias: [seg, ter, qua, qui, sex] }   # D009-02
  resumo_semanal: { dia: seg, gerar_as: "07:00", prazo: "09:00" }     # RF35; inclui o fim de semana
  lembrete:       { hora: "07:00" }
  horario_clearai: { inicio: "08:00", fim: "20:00", dias_uteis: true } # C4, presumido
entrega: { esperas_min: [1, 2, 4], timeout_http_s: 15 }
linha_de_base: { janela_dias: 30 }                                    # D001-14
```

`painel alertas sincronizar --justificativa "..."` valida o arquivo inteiro, cria uma `lista_versao` só do que
mudou, audita antes e depois e recusa endereço fora de `permitidos` com "Destinatário fora da lista permitida:
diretoria@clearit.com.br" (CA009-04, CA009-12). Qualquer erro aborta tudo. A manutenção é da equipe ClearAI por PR.

### 7.6 Ativação

`painel alertas ativar --justificativa`, numa transação: marca como `ignorado_ativacao` todos os eventos sem
consumo; abre os episódios ainda abertos pelo estado (fontes `com_falha` há mais de 24 h, fontes em silêncio,
`ia.indisponivel` sem normalização, fila atrasada, batimentos parados) com um alerta "situação na ativação" por
episódio; grava `alertas.ativacao`. Itens `alta` anteriores não são alertados: estão no painel e entram no próximo
semanal.

### 7.7 Compose e runbook

Serviço `despachante` (mesma imagem, `painel despachante executar`, `restart: unless-stopped`, healthcheck pelo
batimento). O runbook cobre: criação dos fluxos com a conta de serviço; registro do app do Graph com certificado e
política de acesso restrita ao e-mail de alerta; `painel alertas testar --lista fiscal`; rotação do certificado e
das URLs.

## 8. Decisões técnicas (ADRs curtos)

**ADR-70 Despachante em processo próprio** (mantido). Três laços (motor, agenda, entregador), batimento e lock
consultivo por laço. Cobertura cruzada: vigia parado → o coletor publica e o despachante envia; despachante parado
→ o vigia envia direto; os dois parados → monitoramento externo (plano 001 §12).

**ADR-71 Entrega por linhas de `alertas.entrega`** (revisto). A demo agenda cada entrega como linha `agendada`
com `agendada_para`, e cada tentativa é uma nova linha (só inserção). Substitui a fila `nucleo.trabalho`: o
`agendada_para` já resolve o horário do C4 e a tentativa fica no mesmo lugar que o resultado. Alternativa
descartada: voltar à `nucleo.trabalho` (dois lugares para o mesmo estado).

**ADR-72 Regras em Python com travas e teste de contrato** (revisto). Uma função por tipo em `regras.py`; travas
em `conferir_trava` e em CHECK. O YAML de rotas sai: regra de alerta muda com código e teste, não com
configuração. As listas continuam em YAML versionado (ADR-79).

**ADR-73 Agrupamento por episódio imutável** (mantido). `episodio` + `episodio_encerramento`, encerrado por
evento de normalização ou janela. Fiscal e equipe ClearAI recebem a mesma sequência (falha → normalizada), cada
uma com o seu modelo.

**ADR-74 Resumos a partir do estado, agendados pelo banco** (mantido). A agenda (tique de 60 s) vence quando não
existe alerta com a `chave_dedup` do período e a hora já passou. Se o despachante voltar depois das 9h de segunda,
o semanal sai assim mesmo e o atraso fica registrado. As prévias da demo (`previa = true`) continuam para a tela.

**ADR-75 Teams pelo Workflows com resposta síncrona** (revisto pelo C3). §7.3. Bot descartado no MVP (D010-07).

**ADR-76 E-mail só pelo Graph, com certificado** (revisto pelo C5). §7.2. SMTP descartado: o SMTP AUTH básico
fica desativado por padrão no fim de 12/2026 (MC786329).

**ADR-77 Ativação por marcação de consumo** (mantido). §7.6.

**ADR-78 Modelos Jinja2 + guarda de privacidade** (mantido). Modelos por tipo e público, versionados
(`modelo_versao`), renderizados na gravação; guarda de novo no envio.

**ADR-79 Listas fechadas: permitidos em YAML versionado, ativos no banco** (revisto). `lista_versao` sincronizada
do YAML com auditoria; `alertas.destinatario` (demo) guarda quem está ativo e o `ator_id` do lembrete; o
entregador confere `destino ∈ permitidos` da versão vigente.

**ADR-80 Complemento com o texto do pré-diagnóstico** (novo, C3). O texto é copiado para o `alerta.conteudo` na
gravação (o que foi enviado é o que está gravado), com a marca fixa e o link. Se o pré-diagnóstico for revisado
depois, nada é reenviado: a revisão fica no painel.

**ADR-81 Horário da equipe ClearAI** (novo, C4 presumido). `momento_entrega` agenda os operacionais da equipe
ClearAI fora de 8h–20h em dia útil para as 8h do próximo dia útil; segurança e o fiscal saem na hora. Os horários
vêm do YAML.

**ADR-82 Rajada** (novo, C2). Linha de base sem alerta → Zona Franca sempre individual → reavaliação diária
agrupada por (dia, data de referência) → demais: janela de 15 min, 10 individuais + 1 agrupado ao fechar a janela.

## 9. Dependências

Nenhuma dependência de execução nova: Graph e Workflows por `httpx`; token por credencial de cliente com
certificado (asserção JWT assinada) por `authlib`, já presente (010) — confirmar o suporte na T10; modelos em
`jinja2`; cartão adaptável montado em `dict`. A dependência de desenvolvimento `aiosmtpd` da versão anterior sai
(sem SMTP). `msgraph-sdk` e SDK de bot descartados.

## 10. Estratégia de testes

Base dos planos 001, 002 e 010. Servidor HTTP falso (stdlib) que imita o Graph e os dois fluxos do Workflows
(202, 200 com id, 429, 5xx, recusa); relógio injetável na agenda e no `momento_entrega`; eventos de 004 e 005 por
fixture. **Nenhum teste usa tenant ou caixa real.**

| CA | Como testar | Demo |
| --- | --- | --- |
| 01 | `relevancia.avaliada` `alta` → entregas nos dois canais com link; ≤ 15 min também no pior caso (Teams falha 3× e passa na 4ª) | parcial (só `arquivo`) |
| 02 | Três `media` no dia → 0 imediatos; às 17h de dia útil → 1 `diario:<data>`; sábado → nada | prévia |
| 03 | Segunda 7h → `semanal:<semana>` com o que houve no fim de semana, entregue antes das 9h; despachante às 9h30 → sai e registra o atraso | prévia |
| 04, 12 | Endereço fora de `permitidos` → `sincronizar` recusa com mensagem pt-BR; lista alterada no meio → `recusado_lista` | novo |
| 05 | Teams falso fora do ar → 4 tentativas, e-mail entregue, aviso "Falha no envio pelo Teams" no painel, `canal_falhou` à equipe ClearAI; sucesso posterior → aviso some e sai `canal_normalizado` | novo |
| 06 | Fixtures com CNPJs e razões sociais; alerta de cada tipo, inclusive o complemento → nenhum CNPJ/razão social; título com CNPJ → `bloqueado_privacidade` | ok |
| 07, 10 | Quatro `coleta.falha` → 0 alertas; `sem_sucesso_24h` → 1 alerta por lista (corpo da equipe com fonte, URL, tipo, tentativas, último sucesso, sem link); `fonte_normalizada` → 1 aviso por lista | ok |
| 08 | Item `alta` já alertado + nova ocorrência + elevação diária → nenhum alerta novo | ok |
| 09 | Certificado e URLs falsos → 0 ocorrências em logs, `entrega.detalhe`, `alerta.*`, `evento.payload`, auditoria; `repr(settings)` mascarado | novo |
| 11 | `alta` + `extracao_falhou` → só a lista `fiscal`; regra de `conteudo` para `equipe_clearai` → `TravaViolada` e CHECK | ok |
| 13 | Cinco `seguranca.login_recusado` da mesma conta em 10 min → 1 alerta à equipe ClearAI; 0 ao fiscal | novo (depende da 010) |
| 14 | `linha_de_base_concluida` com 2 `alta` recentes e 1 antigo → 1 resumo com os 2; 0 imediatos | novo |
| 15 | `diagnostico.gerado` com alerta pai → complemento com o texto e a marca; e-mail com `In-Reply-To`; Teams com `responder_a` = id do pai; sem fluxo "responder" → mensagem nova "continuação de" | novo (demo manda só o link) |

Testes de base: toda regra existe (contrato); linha de base → 0 imediatos; escalonamento de ação é persistido e
idempotente; sem responsável ativo notifica as duas administradoras; falha de processamento não duplica o aviso;
contagem exclui sábado, domingo e feriados; e-mail não é requerido para a notificação de escalonamento;
diagnóstico que substitui outro aprovado → 0 imediatos e uma linha no resumo diário do fiscal com o selo "substitui
diagnóstico anterior"; anterior não aprovado → sem linha de substituição;
ativação com 1.000 eventos antigos → 0
envios e 1 "situação na ativação" por episódio aberto; despachante parado → o vigia envia 1 alerta e o despachante
não duplica ao voltar; `processo_retomado`, `fila.normalizada` e `ia.normalizada` encerram os episódios; rajada
(30 `alta` em 15 min → 10 + 1); segunda instância de cada laço falha ao obter o lock; operacional da equipe às 22h
→ `agendada_para` às 8h do dia útil seguinte, segurança na hora; lembrete só D-3.

## 11. Ordem de implementação

Um commit por tarefa, em pt-BR, com teste junto. Nada começa antes da aprovação da spec 009 e deste plano.

**Fase 1 — sem depender do M365** (pode começar após a aprovação):

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T01 | Migração `00NN_alertas_v2.sql` (§5) + esquemas dos eventos novos (§2.3) | base | — |
| T02 | Regras: infraestrutura, credenciais, silêncio para a equipe ClearAI, linha de base, eventos `alertas.*` (§6.1) | 07, 10, 11 | T01 |
| T03 | Complemento com o texto do pré-diagnóstico (C3) + `responder_a` na interface `Canal` | 15 | — |
| T04 | Lembrete D-3 à administradora responsável; manter atrasos nos resumos | CA006-08 | — |
| T05 | Listas: `config/alertas.yaml` + `alertas sincronizar` + `lista_versao` + conferência no envio | 04, 12 | — |
| T06 | Entregador: troca de canal, `canal_falhou`/`canal_normalizado`, `falha_envio_aberta` + aviso no painel e no React | 05 | T01 |
| T07 | Vigia: `processo_retomado`, `fila.normalizada`, batimento do despachante e envio de último recurso | base, P5 | T01 |
| T08 | Processo `despachante` (motor, agenda, entregador; locks; batimentos) + Compose | base | T02, T06 |
| T09 | Agenda: diário (dias úteis), semanal com o fim de semana, resumo da linha de base, envio real das prévias | 02, 03, 14 | T08 |
| T10 | Ativação + "situação na ativação" | ativação | T08 |
| T11 | Segredos: `SecretStr`, filtro de log, validação de host, travas de produção | 09 | — |
| T17 | Canal `caixa_entrada`, persistência e deduplicação de escalonamentos da 006; um aviso para Bianca e um para Katiane (D006-16); texto sem responsável; retries sem duplicidade; testes após mais de 5 dias úteis completos, excluindo fins de semana e feriados | CA009-16 | T08; função `revisao.acoes_para_escalonamento` da 006 |
| T18 | Diagnóstico substituto no resumo diário do fiscal, com o selo "substitui diagnóstico anterior" (§6.1) | base | T09; `substitui_diagnostico_id` na 005 (Vinicius, D006-29) |

**Fase 2 — integração real (standby até validar a coleta, Kaike 09/12/2026):**

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T12 | Canal `email_graph` com certificado | 01, 05 | D009-04 e app no Entra ID (ADM do M365); e-mail de alerta criado |
| T13 | Canal `teams_workflows` (publicar com id + responder) | 01, 05, 15 | D009-01, D009-08 (ADM do M365) |
| T14 | `seguranca.login_recusado` roteado | 13 | evento publicado pela 010 (§6.2) |
| T15 | Alerta antecipado da fila de diagnóstico | — | evento publicado pela 005 (D005-01) |
| T16 | Runbook + `alertas testar` + homologação no tenant | implantação | T12, T13 |

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| R1 Integração em standby por tempo indefinido | Alertas só no painel e em .eml | A fase 1 deixa tudo pronto atrás da interface; `ALERTAS_ATIVO=false` guarda os eventos sem perda |
| R2 Graph e Workflows devolvem 202 sem garantir a publicação | Alerta "entregue" que ninguém viu | Resultado `aceito`; o outro canal sai em paralelo; semanal como prova de vida |
| R3 Tenant não permite resposta síncrona no Workflows | Complemento não fica na mesma conversa do Teams | Mensagem nova "continuação de" (registrada); o e-mail continua na mesma conversa |
| R4 Fluxo ligado a conta pessoal | Para quando a conta é desativada | Conta de serviço (D009-08); `canal_falhou` avisa |
| R5 Rajada (carga inicial, DOU cheio, 02/12) | Fiscal ignora os alertas | Linha de base sem alerta; dedup por item; C2 |
| R6 Despachante e vigia parados juntos | Silêncio | Healthcheck + restart; monitoramento externo (plano 001 §12) |
| R7 Pré-diagnóstico longo no cartão do Teams | Cartão recusado | Truncar com link; o e-mail leva o texto completo |
| R8 Contratos da 005 e da 010 não chegam | CA009-13 e D005-01 sem gatilho | Contratos explícitos na §6.2; tarefas separadas na fase 2 |
| R9 URL do Workflows ou certificado vazados | Mensagens falsas ou envio indevido | Só em cofre ou env; nunca logados; rotação no runbook |

## 13. Suposições e dúvidas em aberto

| ID | Situação | Suposição deste plano | Quem resolve |
| --- | --- | --- | --- |
| D009-01 | próxima entrega (fase 2, Kaike 15/12/2026) | Workflows liberado no tenant, com resposta síncrona (id da mensagem) e fluxo de resposta | ADM do M365 |
| D009-04 | próxima entrega (fase 2, Kaike 15/12/2026) | App do Graph com certificado, `Mail.Send` restrito ao e-mail de alerta | ADM do M365 |
| D009-07 | parcial (Kaike, 09/12 e 15/12) | Destino da equipe ClearAI = e-mail de alerta, sem canal do Teams; endereço a informar | Equipe ClearAI, na próxima entrega |
| D009-08 | próxima entrega (fase 2, Kaike 15/12/2026) | Conta de serviço dona dos fluxos | ADM do M365 |
| C4 | presumido | Operacionais da equipe ClearAI retidos até as 8h do dia útil; segurança na hora | Equipe ClearAI, na próxima entrega |
| §6.2 | combinado (Kaike, 15/12/2026) | Formatos da §6.2: `substitui_diagnostico_id`; `diagnostico.fila_atrasando`/`fila_normalizada`; `seguranca.login_recusado` | Time de IA (equipe ClearAI), que recebe os alertas de segurança e de observabilidade |
| D010-10 | aguarda ADM do M365 | Alerta de vencimento do certificado do login 30 dias antes: só se confirmado | ADM do M365 |
| — | suposição | Tipo de evento sem regra é falha (alerta à equipe ClearAI), nunca "envia para todos" | — |

## 14. Decisões técnicas da revisão de 09/12/2026 (histórico)

✅ **Aprovadas pelo responsável pela spec em 09/12/2026**, como decisões de forma, sem consulta ao fiscal
(orientação do Kaike de 08/12/2026). A spec 009 foi ajustada no §5.1 e no §9.1.

O item 2 abaixo foi superado pela decisão posterior D006-03: o escalonamento após mais de 5 dias úteis
completos entra no MVP e é implementado nesta revisão (§6.4, T17). O texto antigo é mantido somente como
histórico da demo.

1. **Silêncio da fonte para a equipe ClearAI** (D009-12): o fiscal vê no resumo diário, como a demo já faz; a
   equipe ClearAI, que não tem resumo diário, recebe um aviso operacional por episódio (até chegar item novo),
   dentro do horário do C4. A linha "Silêncio da fonte" do §5.1 da spec foi ajustada.
2. **Decisão histórica: lembretes só D-3** (§6.4): sair com o `vence_hoje` e o `escalar` da demo. Essa decisão
   foi substituída pela D006-03, que inclui escalonamento automático após mais de 5 dias úteis no MVP.
3. **Regras em Python, sem YAML de rotas** (ADR-72) e **entrega por `alertas.entrega`, sem `nucleo.trabalho`**
   (ADR-71): manter o que a demo fez, em vez de voltar ao desenho de 29/10.
