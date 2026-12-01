# Plano 009 — Alertas

Status: **rascunho** · Spec: 009 (CHECKPOINT 1) · Constituição: v1.1 · Base: planos 001, 002 e 010 · Data: 29/10/2026

> Este plano consome o outbox (`nucleo.evento`) que as features 001, 002 e 010 já publicam desde o início e as visões das features 004, 005 e 006. Muda a base em quatro pontos, justificados na §2: o despachante sai do `vigia` para um processo próprio; o `vigia` ganha uma rota de último recurso; entram os eventos de retorno `coleta.processo_retomado` e `fila.normalizada`; e a fila `nucleo.trabalho` ganha a fila `alertas`. As features 004 e 005 ainda não têm plano, então a §6.2 declara o contrato exigido delas.

## 1. Resumo

- Um processo novo, **`despachante`** (mesma imagem e mesma CLI), tem três laços:
  - **consumidor** do outbox (consumidor `alertas`);
  - **agenda**: resumo diário, resumo semanal e lembretes D-3, dirigida pelo banco como o agendador do 001;
  - **entregador**: fila `alertas` de `nucleo.trabalho`, com novas tentativas e arrendamento.
- **Roteamento por mapa versionado** tipo → listas fechadas (`fiscal`, `equipe_clearai`), com **travas por categoria no código**:
  - `conteudo` nunca vai à equipe ClearAI;
  - `seguranca` nunca vai ao fiscal;
  - tipo sem rota = falha alta.
- **Listas fechadas** em `config/alertas.yaml` (permitidos e ativos), sincronizadas com auditoria. Cada envio confere de novo o destinatário contra a lista permitida.
- **Deduplicação** por `chave_dedup` UNIQUE. **Agrupamento** por episódio (`chave_agrupamento`), aberto pelo primeiro evento e encerrado pelo evento de normalização (que gera o aviso de normalizada) ou por janela de silêncio.
- **Alerta alto em até 15 min**: varredura de 30 s, entrega imediata e novas tentativas em 1, 2 e 4 min. O pior caso fica perto de 8 min.
- **Canais atrás de interfaces:**
  - Teams: adaptador `workflows` (Power Automate) implementado; adaptador `bot` previsto (D009-01);
  - e-mail: adaptador `smtp` implementado; `graph` previsto (D009-04);
  - nenhum dos dois traz dependência de execução nova.
- **Falha de canal:** novas tentativas; o outro canal entrega igual. Persistindo a falha, aviso no painel ("falha no envio pelo Teams") e evento `alertas.canal_falhou` à equipe ClearAI. Nunca só log.
- **Ativação sem despejo:** os eventos acumulados desde a 001 são marcados como consumidos (`ignorado_ativacao`), e só os episódios **ainda abertos** geram um alerta "situação na ativação".
- Itens `linha_de_base` não geram alerta. Nenhum alerta leva dado de cliente ou fornecedor; uma guarda de privacidade na saída barra CNPJ/CPF. Segredos só em env ou cofre.

## 2. Contexto técnico

**Reusa, sem mudança**

| Item | Uso na 009 |
| --- | --- |
| `nucleo.evento` + `nucleo.evento_consumo` + `nucleo.eventos.consumir` (002) | Consumidor `alertas`; consumo e criação do alerta na mesma transação |
| `nucleo.trabalho` + `trabalho_tentativa` + `@tarefa` (002) | Entrega por canal: novas tentativas, arrendamento, histórico imutável de tentativas |
| `nucleo.batimento` + `vigia` | Batimentos `despachante:*`; o vigia vigia o despachante |
| `nucleo.auditoria`, `nucleo.tempo`, `nucleo.logs` (filtro de segredos), `nucleo.config` (`SecretStr`) | Sincronização das listas; horários de São Paulo; segredos mascarados |
| `GuardaPrivacidade` (002) | Barra padrões de CNPJ/CPF no texto final do alerta |
| Jinja2 (010) | Modelos de e-mail (texto e HTML) e de texto dos cartões |
| httpx (001), authlib (010) | Workflows e Graph por HTTP; token OAuth por credenciais do cliente |
| `PAINEL_WEB_URL_PUBLICA` (010) | Links para o item no painel (só nos alertas do fiscal) |

**Mudanças na base (justificadas)**

| Mudança | Por quê |
| --- | --- |
| Despachante em **processo próprio**, e não no `vigia` como sugere o plano 001 §4 | Se o despachante estivesse no `vigia`, o `vigia` parado (que o `coletor` detecta e publica) nunca seria alertado. Além disso, chamadas HTTP com novas tentativas atrasariam a regra das 24 h e o orçamento de integridade (ADR-70) |
| O `vigia` confere o batimento do `despachante` e, se ele estiver parado, envia **direto** pelos canais um único alerta "despachante parado" | Ninguém mais conseguiria avisar (P5). É a rota de último recurso, deduplicada pela mesma `chave_dedup` |
| Eventos novos `coleta.processo_retomado` (vigia e coletor) e `fila.normalizada` (vigia); `processo_parado.processo` aceita `despachante` | Sem retorno não há como encerrar o episódio e mandar a normalização (spec §5.4). Extensão compatível dos enums |
| `nucleo.trabalho.fila` aceita `alertas` (migração do CHECK) | Reutiliza a fila e o histórico de tentativas em vez de criar outra fila |
| `nucleo.evento_consumo.resultado` aceita `ignorado_ativacao`, `sem_alerta`, `resumo` e `sem_rota` | Rastrear por que cada evento não gerou envio imediato |

**Acrescenta:** pacote `painel/alertas/{consumidor,rotas,episodios,listas,render,privacidade,agenda,resumos,lembretes,entregador,ativacao,canais/{teams_workflows,teams_bot,email_smtp,email_graph}}`, schema `alertas`, `config/alertas.yaml`, modelos `alertas/modelos/*.j2`, CLI `painel despachante executar | alertas sincronizar|ativar|listar|testar|reenviar`.

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | O alerta mostra o papel. Item complementar `alta` sai marcado "sinal de mercado — ato oficial ainda não localizado"; proposição, "proposição legislativa — ainda não é norma". O papel vem de `coleta.item`, nunca de inferência. |
| P2 A IA interpreta, não calcula | A 009 não usa IA. Resumos e textos vêm de modelos fixos sobre dados estruturados. O complemento de diagnóstico só avisa "pré-diagnóstico pronto para revisão", sem conteúdo da IA não revisado (suposição da D009-03). |
| P3 Humano no circuito | Lembretes só de ações aprovadas (006). A sinalização de prazo da 004 **não** gera alerta. Diagnóstico não revisado não é apresentado como conclusão. |
| P4 Privacidade | Modelos só com campos permitidos (título, fonte, relevância, motivo, vigência, link); `GuardaPrivacidade` na saída barra o alerta e publica `alertas.bloqueado_privacidade`. URL do Workflows (com `sig`), senha SMTP e segredo do Graph só como `SecretStr` em env ou cofre; nunca em banco, log ou payload (o destino é registrado pelo nome lógico). |
| P5 Falhar alto | Falha de canal → novas tentativas → aviso no painel + evento à equipe ClearAI pelo canal que funcionar. Tipo sem rota → evento `alertas.sem_rota` + log ERROR. Despachante parado → o vigia avisa direto. Produção não sobe com lista ativa vazia ou canal sem configuração. |
| P6 CPU primeiro | E/S leve: um envio por vez, timeouts curtos. Nenhuma IA. |
| P7 Rastreabilidade | Alerta, entrega (cada tentativa, canal e destinatário), episódio, versão de lista e ativação são imutáveis. O alerta guarda os `evento_ids` de origem e a versão do modelo. |
| P8 Simplicidade | Um processo novo, da mesma imagem, justificado pelo ADR-70. Fila, consumo e agendamento reutilizam a base. Nenhuma dependência de execução nova (§9). |
| P9 pt-BR | Modelos, assuntos e cartões em pt-BR; datas `dd/mm/aaaa hh:mm` de São Paulo. |
| P10 Cada informação a quem age | Duas listas fechadas; travas por categoria no código, além do mapa; conferência do destinatário no envio; TI interna, SOC e diretoria não existem no modelo. Alertas da equipe ClearAI são autossuficientes, sem link nem texto de norma. |

## 4. Arquitetura

```mermaid
flowchart LR
  subgraph VM["VM on-prem (Nutanix) - Docker Compose"]
    COL["coletor (001)"] -- "coleta.*, seguranca.*" --> DB
    TRB["trabalhador (002/004/005)"] -- "classificacao.*, relevancia.*, diagnostico.*, ia.*" --> DB
    WEB["web (010/006)"] -- "seguranca.*, revisao.*, acao.*" --> DB
    VIG["vigia: 24 h, batimentos, integridade, fila.atrasada"] -- "processo_parado/retomado, integridade.*" --> DB
    subgraph DSP["processo despachante (novo)"]
      CONS["Consumidor alertas: rota, travas, dedup, episódio"]
      AGE["Agenda: resumo diário, semanal, lembretes D-3"]
      ENT["Entregador: fila alertas, novas tentativas"]
      REN["Render: modelos + GuardaPrivacidade"]
      CONS --> REN
      AGE --> REN
    end
    DB[("PostgreSQL: nucleo, alertas + visões 004/005/006")]
    CONS <--> DB
    AGE <--> DB
    ENT <--> DB
    VIG -. "despachante parado: envio direto (último recurso)" .-> CAN
  end
  ENT --> CAN["Canais"]
  CAN --> TEAMS["Teams: Workflows (ou bot, D009-01)"]
  CAN --> MAIL["E-mail: SMTP (ou Graph, D009-04)"]
  TEAMS --> FISC["Canal / chat do time fiscal"]
  TEAMS --> CLAI["Canal da equipe ClearAI (D009-07)"]
  MAIL --> FISC
  MAIL --> CLAI
```

**Fluxo de um evento**
1. O consumidor lê eventos sem consumo para `alertas` (varredura de 30 s, lock consultivo `despachante:consumidor`; uma segunda instância falha alto).
2. Procura a rota do `tipo` e aplica as travas de categoria. `linha_de_base = true` → `sem_alerta`.
3. Calcula a chave de agrupamento (do evento ou derivada pela rota) e consulta o episódio: aberto → registra o evento suprimido; não aberto → abre. Evento de normalização → encerra e gera o aviso.
4. Cria `alertas.alerta` (um por lista, com `chave_dedup` UNIQUE; conflito = já alertado), um `nucleo.trabalho` por canal e o `evento_consumo`, **numa única transação**.
5. O entregador renderiza (já guardado no alerta), confere os destinatários contra a lista permitida vigente, envia, grava `alertas.entrega` e conclui ou agenda a nova tentativa.

## 5. Modelo de dados

Schema `alertas`. Todas as tabelas são imutáveis, salvo indicação.

| Tabela | Conteúdo / chaves |
| --- | --- |
| `lista_versao` | `id`, `lista` (`fiscal`/`equipe_clearai`), `numero` (UNIQUE com a lista), `permitidos` text[] (e-mails em minúsculas), `ativos` text[], `teams_destinos` text[] (nomes lógicos), `autor`, `justificativa`, `criado_em`. CHECK `ativos <@ permitidos`. Visão `lista_vigente` |
| `ativacao` | `id`, `ativado_em`, `eventos_ignorados`, `episodios_abertos`, `ator`, `justificativa` |
| `episodio` | `id`, `chave` (ex.: `falha:cgibs-resolucoes`), `lista`, `tipo_abertura`, `evento_abertura_id` NULL (NULL na ativação), `aberto_em`, `alerta_id` |
| `episodio_evento` | `episodio_id`, `evento_id`, `registrado_em` (eventos suprimidos; base da contagem) |
| `episodio_encerramento` | `episodio_id` PK, `motivo` (`normalizado`/`janela_expirada`), `evento_id` NULL, `encerrado_em`, `alerta_id` NULL (aviso de normalização) |
| `alerta` | `id` uuid, `tipo_alerta` (`relevancia_alta`/`complemento_diagnostico`/`resumo_diario`/`resumo_semanal`/`falha_coleta`/`normalizacao`/`seguranca`/`falha_processamento`/`infraestrutura`/`lembrete_acao`/`situacao_ativacao`/`despachante_parado`/`canal`), `chave_dedup` **UNIQUE**, `lista`, `destinatarios` text[] (cópia), `categoria`, `prioridade`, `evento_ids` bigint[], `assunto`, `corpo_texto`, `corpo_html`, `cartao` jsonb, `modelo_versao`, `janela_inicio`/`janela_fim` NULL (resumos), `criado_em` |
| `entrega` | `id`, `alerta_id`, `canal` (`teams`/`email`), `destino` (e-mail ou nome lógico do Teams, **nunca a URL**), `tentativa`, `iniciada_em`, `terminada_em`, `resultado` (`sucesso`/`aceito`/`falha_temporaria`/`falha_definitiva`/`recusado_lista`/`bloqueado_privacidade`), `codigo` (HTTP ou SMTP), `detalhe` (higienizado), `id_mensagem` NULL |

`aceito` = 202 do Workflows ou do Graph: o serviço recebeu, mas a publicação não está confirmada (risco R2).

**Visões**
- `alertas.episodio_aberto`: episódios sem encerramento.
- `alertas.situacao_alerta`: por alerta e canal, `pendente`/`entregue`/`falhou`.
- `alertas.falha_envio_aberta`: falhas definitivas em alertas da lista `fiscal`, por canal, sem entrega bem-sucedida posterior **no mesmo canal**. A `base.html` (010/008) mostra "Falha no envio pelo Teams em dd/mm/aaaa hh:mm" enquanto houver linha (CA009-05).

**Chaves de deduplicação**

| Alerta | `chave_dedup` |
| --- | --- |
| Relevância alta | `alta:<item_id>:<lista>` (uma vez por item, inclusive em nova ocorrência, CA009-08) |
| Complemento | `complemento:<diagnostico_id>` |
| Episódio (abertura / normalização) | `ep:<episodio_id>:abertura` / `ep:<episodio_id>:normalizacao` |
| Resumo diário / semanal | `diario:<aaaa-mm-dd>` / `semanal:<aaaa-Www>` |
| Lembrete | `lembrete:<acao_id>:<prazo>` |
| Despachante parado | `despachante_parado:<batimento_ultimo_em>` (a mesma chave usada pelo vigia e pelo despachante) |

## 6. Contratos com outras features

### 6.1 Mapa de rotas (`config/alertas.yaml`, resumo)

Travas no código, que nenhuma configuração muda: `conteudo` ⇒ só `fiscal`; `seguranca` ⇒ só `equipe_clearai`; `operacional` ⇒ conforme o mapa.

| Tipo de evento | Listas | Modo | Agrupamento / encerramento |
| --- | --- | --- | --- |
| `relevancia.avaliada` (`alta`) | fiscal | imediato | dedup por item |
| `relevancia.avaliada` (`media`/`baixa`/`nao_se_aplica`) | — | `resumo` / `sem_alerta` | — |
| `diagnostico.gerado` | fiscal | complemento (só se o item já foi alertado como `alta`); senão resumo diário | dedup por diagnóstico |
| `relevancia.pendente`, `classificacao.pendente`, `classificacao.extracao_falhou`, `diagnostico.falhou`, `diagnostico.atrasado` | fiscal | imediato (falha de processamento) | um por item (`<tipo>:<item>`) |
| `classificacao.vigencia_nao_identificada` | fiscal | resumo diário | — |
| `coleta.falha` | fiscal + equipe ClearAI | imediato | `falha:<fonte>` até `coleta.fonte_normalizada` |
| `coleta.sem_sucesso_24h` | fiscal + equipe ClearAI | imediato **só se** não houver episódio `falha:<fonte>` aberto; senão é suprimido | idem |
| `coleta.fonte_normalizada` | fiscal + equipe ClearAI | aviso de normalização | encerra `falha:<fonte>` |
| `coleta.processo_parado` / `coleta.processo_retomado` | fiscal + equipe ClearAI | imediato / aviso | `processo:<nome>` |
| `ia.indisponivel` / `ia.normalizada` | fiscal + equipe ClearAI | imediato / aviso | `ia:<adaptador>` |
| `fila.atrasada` / `fila.normalizada` | fiscal + equipe ClearAI | imediato / aviso | `fila:<fila>` |
| `seguranca.credencial_*`, `seguranca.acesso_bloqueado` | equipe ClearAI | imediato | `<tipo>:<fonte>`, janela de 24 h |
| `seguranca.login_recusado`, `seguranca.acesso_negado` | equipe ClearAI | imediato | chave do evento (`login:`/`negado:<conta>`), janela de 60 min |
| `seguranca.permissao_alterada` | equipe ClearAI | imediato | sem agrupamento |
| `seguranca.integridade_*` / `seguranca.integridade_restabelecida` | equipe ClearAI | imediato / aviso | `integridade:<sha256>` |
| `integridade.verificacao_falhou`, `integridade.arquivo_orfao` | equipe ClearAI | imediato | chave do evento, janela de 24 h |
| `alertas.canal_falhou` / `alertas.canal_normalizado` | equipe ClearAI | imediato pelo **outro** canal / aviso | `canal:<canal>:<lista>`; não gera novo `canal_falhou` (sem laço) |
| `alertas.bloqueado_privacidade`, `alertas.sem_rota` | equipe ClearAI | imediato | `<tipo>:<tipo_origem>`, 24 h |
| `coleta.item_criado`, `ocorrencia_adicionada`, `documento_nova_versao`, `tabela_nova_versao`, `capitulo_alterado`, `tramitacao`, `vinculo_criado`, `classificacao.texto_extraido`, `concluida`, `diff_*`, `revisao.*`, `acao.*` | — | `sem_alerta` | — |

Um teste de contrato percorre `painel/nucleo/eventos/esquemas.py` e falha se algum tipo registrado não tiver rota. Ordem fora de sequência: um evento de falha mais antigo que a normalização já consumida da mesma chave (`ocorrido_em`), ou com a fonte já `ok` em `coleta.fonte_saude`, não abre episódio.

### 6.2 Exigido de 004, 005 e 006

| Feature | Contrato |
| --- | --- |
| 004 | Evento `relevancia.avaliada` (`conteudo`): `item_id`, `avaliacao_id`, `relevancia_final`, `relevancia_anterior` NULL, `motivo`, `papel`, `natureza`, `linha_de_base`. Publicado a cada decisão final (camadas, elevação diária e reclassificação). Evento `relevancia.pendente`. Visão `relevancia.vigente` (`item_id`, `relevancia`, `motivo`, `decidido_em`, `linha_de_base`). **A sinalização de prazo não publica evento roteável** |
| 005 | `diagnostico.gerado` (`item_id`, `diagnostico_id`), `diagnostico.falhou`, `diagnostico.atrasado` (`item_id`, `motivo`) |
| 006 | `revisao.acoes_para_lembrete(hoje, dias)`, `revisao.fila_revisao`, `revisao.acao_vigente`, `revisao.ordem.ordenar()` |
| 001/002/010 | Visões `coleta.fonte_saude`, `classificacao.datas_vigentes`, `classificacao.fila_revisao`; eventos da §6 de cada plano |

### 6.3 Conteúdo por tipo

- **Fiscal, relevância alta:** título, fonte, relevância e motivo em texto, vigência (`dd/mm/aaaa` ou "não identificada"), marca de papel quando complementar ou proposição, link `<url>/itens/<id>`.
- **Equipe ClearAI, falha de coleta:** fonte, URL, tipo de falha, tentativas, data e hora da falha e do último sucesso. **Segurança:** tipo, data e hora, conta, origem (IP), motivo. **Nada** de texto de norma, diagnóstico ou link.
- **Resumo diário** (só se houver conteúdo): itens `media` desde o último resumo diário, diagnósticos aguardando revisão (contagem + títulos), vigências não identificadas (contagem + link), ações atrasadas.
- **Resumo semanal** (sempre enviado, mesmo vazio, como prova de vida):
  - novidades da semana anterior por relevância (lista das `alta`, contagem de `media` e de `baixa`);
  - "Comece por aqui" + as 5 primeiras da ordem sugerida;
  - vigências nos próximos 30 dias;
  - ações vencendo em 7 dias e atrasadas;
  - diagnósticos pendentes;
  - fontes com falha na semana e as que continuam com falha.
- **Lembrete:** descrição da ação, prazo, item, link. E-mail ao responsável; Teams no destino do fiscal (canal compartilhado, salvo mensagem direta pela D009-01).
- Limite do cartão do Teams (~28 KB): resumo truncado com "ver o restante no painel".

## 7. Configuração

### 7.1 Variáveis de ambiente (prefixo `PAINEL_`)

| Variável | Uso | Ausente ou inválida |
| --- | --- | --- |
| `TEAMS_MODO` | `workflows` (padrão) / `bot` | — |
| `TEAMS_FISCAL_URL`, `TEAMS_CLEARAI_URL` (`SecretStr`) | URL do gatilho do Workflows (contém `sig`) | produção não sobe com a lista ativa e sem URL; host fora de `*.logic.azure.com` / `*.powerplatform.com` → não sobe |
| `BOT_APP_ID`, `BOT_SEGREDO` (`SecretStr`), `BOT_TENANT_ID` | Só com `TEAMS_MODO=bot` | não sobe nesse modo |
| `EMAIL_MODO` | `smtp` (padrão) / `graph` | — |
| `EMAIL_REMETENTE` | Caixa remetente (D009-04) | não sobe |
| `SMTP_HOST`, `SMTP_PORTA`, `SMTP_STARTTLS`, `SMTP_USUARIO`, `SMTP_SENHA` (`SecretStr`) ou `SMTP_OAUTH=true` | Relay ou SMTP AUTH (XOAUTH2 com o Exchange Online) | sem host → não sobe |
| `GRAPH_TENANT_ID`, `GRAPH_CLIENT_ID`, `GRAPH_SEGREDO` (`SecretStr`) | App **separado** do login da 010 (que não tem permissões do Graph), `Mail.Send` restrito à caixa remetente | não sobe nesse modo |
| `ALERTAS_ATIVO` | `false` até a ativação (§7.3) | `false`: consumidor não roda, nada se perde |

### 7.2 `config/alertas.yaml`

```yaml
versao_formato: 1
listas:
  fiscal:
    permitidos: ["<e-mail da Bianca>", "<e-mail da Katiane>"]   # endereços reais só no arquivo de produção
    ativos:     ["<e-mail da Bianca>", "<e-mail da Katiane>"]
    teams: [fiscal]
  equipe_clearai:
    permitidos: []          # D009-07
    ativos: []
    teams: [clearai]
agenda:
  resumo_diario: { hora: "17:00", dias: [seg, ter, qua, qui, sex] }   # D009-02 (suposição)
  resumo_semanal: { dia: seg, gerar_as: "07:00", prazo: "09:00" }     # RF35
  lembrete: { hora: "07:00" }
entrega:
  esperas_min: [1, 2, 4]          # 4 tentativas no total; pior caso ~8 min (RF34: 15 min)
  timeout_http_s: 15
  timeout_smtp_s: 30
rajada: { max_imediatos_por_tipo_hora: 10 }   # D009-11: acima disso, 1 alerta consolidado
rotas: { ... }                                # mapa da §6.1
```

`painel alertas sincronizar --justificativa "..."` valida o arquivo inteiro e recusa `ativos` fora de `permitidos` com a mensagem "Destinatário fora da lista permitida: diretoria@clearit.com.br" (CA009-04/12). Cria nova `lista_versao` só do que mudou e audita antes e depois. Qualquer erro aborta tudo. Até haver tela, a manutenção é da equipe ClearAI por PR (como `fontes.yaml`, D001-05).

### 7.3 Ativação (plano 001 §6)

`painel alertas ativar --justificativa`, numa transação:
1. `INSERT INTO nucleo.evento_consumo (consumidor, evento_id, processado_em, resultado) SELECT 'alertas', id, now(), 'ignorado_ativacao' FROM nucleo.evento e WHERE NOT EXISTS (…)`. Eventos confirmados depois (ids fora de ordem) entram normalmente pela varredura "não existe para o consumidor".
2. Abre os episódios **ainda abertos pelo estado** e cria um alerta "situação na ativação" por episódio:
   - fontes `com_falha` em `coleta.fonte_saude`;
   - `ia.indisponivel` sem `ia.normalizada` posterior;
   - `fila.atrasada` sem `fila.normalizada`;
   - achados de integridade abertos;
   - batimentos parados.
3. Grava `alertas.ativacao`. Itens `alta` anteriores não são alertados; estão no painel e entram no próximo resumo semanal.

### 7.4 Compose e runbook

O serviço `despachante` usa a mesma imagem, `command: painel despachante executar`, `restart: unless-stopped` e healthcheck pelo batimento. O runbook cobre:
- criar os fluxos do Workflows com uma conta de serviço (D009-08) e guardar a URL no cofre;
- conector ou relay SMTP, ou registro do app do Graph com a política de acesso restrita à caixa remetente;
- `painel alertas testar --lista fiscal`;
- rotação de segredos.

## 8. Decisões técnicas (ADRs curtos)

**ADR-70 Despachante em processo próprio.**
- Contexto: o plano 001 sugere o `vigia`; a spec exige falhar alto e alerta alto em até 15 min.
- Decisão: processo `despachante` com três laços (consumidor, agenda, entregador), batimento por laço e lock consultivo por laço.
- Alternativas:
  - thread no `vigia`: o `vigia` parado não teria quem avisasse, e envios lentos atrasariam a regra das 24 h e a integridade;
  - thread no `trabalhador`: cai junto com a extração de PDF e com o LLM, e o "trabalhador parado" ficaria mudo.
- Consequência: um serviço a mais no Compose (P8, justificado). Cobertura cruzada:
  - `vigia` parado → o `coletor` publica e o despachante envia;
  - despachante parado → o `vigia` envia direto (último recurso, só esse alerta);
  - os dois parados → monitoramento externo (plano 001 §12).

**ADR-71 Entrega pela fila `nucleo.trabalho` (fila `alertas`).**
- Decisão: um trabalho por (alerta, canal), com `chave` = `entrega:<alerta>:<canal>`, prioridade 10 (imediatos), 20 (lembretes) e 30 (resumos), esperas de 1, 2 e 4 min e arrendamento. O resultado de cada tentativa vai para `alertas.entrega`.
- Alternativas: tabela de envio própria com estado mutável (duplica a fila da 002); envio síncrono no consumidor (uma falha de canal travaria o consumo).

**ADR-72 Roteamento por mapa versionado com travas de categoria no código.**
- Decisão: mapa tipo → listas/modo/agrupamento no YAML. Travas fixas: `conteudo`↛ClearAI, `seguranca`↛fiscal. Tipo sem rota → `sem_rota` + alerta à equipe ClearAI. Teste de contrato sobre todos os tipos.
- Alternativa: só a categoria (não distingue `coleta.falha`, que vai às duas listas, de `integridade.arquivo_orfao`, que vai só à equipe ClearAI).

**ADR-73 Agrupamento por episódio imutável.**
- Decisão: `episodio` + `episodio_evento` + `episodio_encerramento`, encerrado por evento de normalização ou por janela de silêncio (segurança e integridade operacional). Fiscal e equipe ClearAI recebem a mesma sequência (falha → normalizada), cada uma com o seu modelo.
- Alternativa: contador mutável por chave (perde a trilha de quais eventos foram suprimidos).

**ADR-74 Resumos e lembretes a partir do estado, agendados pelo banco.**
- Decisão: a agenda (tique de 60 s) vence quando não existe alerta com a `chave_dedup` do período e a hora já passou (mesma lógica do ADR-03 do plano 001). O conteúdo é consultado nas visões no momento da geração. Se o despachante voltar depois das 09h de segunda, o semanal sai assim mesmo, e o atraso fica registrado.
- Alternativa: acumular eventos para o resumo (perde o que mudou de estado entre o evento e o resumo).

**ADR-75 Teams atrás de interface; Workflows implementado, bot previsto (D009-01 aberta).**
- Contexto: os conectores do Office 365 (webhooks de entrada) foram retirados de 18 a 22/05/2026 (MC1181996). Restam Workflows ou bot.

  | Critério | Workflows (Power Automate) | Bot (Azure Bot + app Teams) |
  | --- | --- | --- |
  | Peças | Um fluxo por destino, com gatilho HTTP; URL com `sig` (segredo) | Registro no Entra ID, recurso Azure Bot, pacote de app publicado pelo administrador do Teams |
  | Destino | Canal (inclusive compartilhado e privado pelo portal) ou chat com o Flow bot (`destinatario` no corpo) | Canal ou mensagem direta para cada pessoa |
  | Confirmação | HTTP 202: aceito, sem prova de publicação (R2) | Id da atividade: entrega confirmada |
  | Dono | Conta que criou o fluxo; se for desativada, o fluxo para (D009-08) | Aplicativo, sem dono pessoal |
  | Rede | Saída HTTPS | Saída HTTPS; a referência de conversa exige instalar o app via Graph (permissão de aplicativo) ou endpoint de mensagens alcançável pela Microsoft (afeta a D010-07) |
  | Código | `httpx` + cartão adaptável em JSON | REST do Bot Connector por `httpx` + token por `authlib`, sem SDK (o Bot Framework SDK teve o suporte encerrado em favor do Microsoft 365 Agents SDK; confirmar) |
  | Licença | Conector de gatilho do Teams; confirmar no tenant | Canal Teams do Azure Bot; exige assinatura Azure |

- Decisão: interface `CanalTeams.enviar(destino, cartao) -> Resultado`. Implementar `workflows` no MVP (sem recurso Azure, atende "canal do time fiscal") e deixar `bot` como adaptador a implementar se a ClearIT escolher mensagem direta ou confirmação de entrega. **A escolha é da ClearIT** (D009-01).
- Consequência: trocar de canal é configuração + adaptador; o modelo do cartão é o mesmo (Adaptive Card 1.4).

**ADR-76 E-mail atrás de interface; SMTP implementado, Graph previsto (D009-04 aberta).**
- Contexto: o SMTP AUTH básico do Exchange Online fica desativado por padrão no fim de 12/2026, com remoção final a anunciar (MC786329).
- Opções:
  - **SMTP**: relay corporativo por conector com IP fixo, ou SMTP AUTH com XOAUTH2. Usa `smtplib` + `email` da stdlib.
  - **Graph `sendMail`**: app próprio, `Mail.Send` de aplicativo restrito à caixa remetente por política de acesso; resposta 202. Usa `httpx` + `authlib`.
- Decisão: interface `CanalEmail.enviar(destinatario, assunto, texto, html)`. Implementar `smtp` primeiro (funciona com relay on-prem e com o Exchange Online via OAuth) e `graph` se for a escolha. **Um e-mail por destinatário**, para registrar o resultado de cada um.

**ADR-77 Ativação por marcação de consumo, sem despejo.**
- Decisão: §7.3. As linhas `ignorado_ativacao` usam a tabela existente, e eventos tardios (ids fora de ordem) não se perdem.
- Alternativa: corte por `id` máximo (perde eventos de transações abertas no momento do corte); corte por data (depende de relógio).

**ADR-78 Modelos Jinja2 + guarda de privacidade na saída.**
- Decisão: modelos por tipo e público (`fiscal`, `equipe_clearai`), versionados (`modelo_versao`), renderizados na criação do alerta. Os do fiscal recebem só campos de uma lista permitida; os da equipe ClearAI recebem só o payload fechado do evento. A `GuardaPrivacidade` roda sobre o texto, o HTML e o cartão; se encontrar algo, o alerta não sai, é registrado `bloqueado_privacidade` e o evento vai à equipe ClearAI sem o conteúdo.
- Alternativa: texto montado em código (difícil de revisar; mais risco de vazar campo).

**ADR-79 Listas fechadas em configuração versionada, conferidas também no envio.**
- Decisão: `lista_versao` sincronizada do YAML com auditoria; o entregador confere `destino ∈ permitidos` da versão **vigente** no momento do envio (recusa = `recusado_lista` + `alertas.sem_rota`). O responsável do lembrete também precisa estar na lista `fiscal`.
- Alternativa: tela de destinatários na 010 (fica para depois; o mesmo serviço de sincronização atende).

## 9. Dependências

| Dependência | Justificativa (1 linha) | Alternativa descartada |
| --- | --- | --- |
| aiosmtpd (**só dev/CI**) | Servidor SMTP falso nos testes; o `smtpd` saiu da stdlib no Python 3.12 | Servidor SMTP escrito à mão em `socketserver` (mais código a manter) |

Sem dependência de execução nova:
- SMTP: `smtplib`/`email`;
- Workflows, Graph e bot: `httpx`;
- OAuth por credenciais do cliente: `authlib`, já presente (010);
- modelos: `jinja2` (010);
- cartão adaptável: JSON montado em `dict`.

SDK do Bot Framework e `msgraph-sdk` descartados (peso e, no caso do Bot Framework, suporte encerrado).

## 10. Estratégia de testes

Base dos planos 001, 002 e 010. Acréscimos:
- servidor HTTP falso (stdlib) que imita o gatilho do Workflows e o Graph (202, 429, 5xx, recusa de conexão) e registra os corpos;
- SMTP falso (aiosmtpd) com falha programável;
- relógio injetável na agenda;
- eventos das features 004 e 005 publicados por fixtures, conforme o contrato §6.2.

**Nenhum teste usa tenant ou caixa real**; `painel alertas testar` é o roteiro manual da homologação.

| CA | Tipo | Como testar |
| --- | --- | --- |
| 01 | integração | Evento `relevancia.avaliada` `alta` com o relógio em T. O despachante (laços em teste) entrega Teams e e-mail às duas administradoras com o link `/itens/<id>`; `entrega.terminada_em - evento.ocorrido_em ≤ 15 min` também no pior caso (Teams falha 3× e passa na 4ª). |
| 02 | integração | Três `relevancia.avaliada` `media` no dia → 0 alertas imediatos; às 17h (relógio) → 1 alerta `diario:<data>` com os três; nova execução → nada. |
| 03 | integração | Segunda 07h00 → `semanal:<semana>` criado; canais falsos com uma falha temporária → entregue antes das 09h00; despachante iniciado às 09h30 → sai assim mesmo e o atraso é registrado. |
| 04 | integração | `ativos` da `fiscal` com `diretoria@clearit.com.br` → `sincronizar` recusa com mensagem pt-BR; nenhuma `lista_versao` nova. Envio a destino fora da lista vigente (lista alterada no meio) → `recusado_lista`. |
| 05 | integração | Workflows falso fora do ar → 4 tentativas (`trabalho_tentativa`), e-mail entregue, `falha_envio_aberta` com Teams; a `base.html` mostra "Falha no envio pelo Teams"; `alertas.canal_falhou` → equipe ClearAI por e-mail; entrega posterior com sucesso no Teams → aviso some e sai `canal_normalizado`. |
| 06 | integração + unidade | Tabelas de referência fictícias com CNPJs e razões sociais; gera um alerta de cada tipo com fixtures; nenhum CNPJ nem razão social em `assunto`, `corpo_*` e `cartao`. Unidade: um título com CNPJ válido → `bloqueado_privacidade`, sem envio. |
| 07 | integração | 4 `coleta.falha` da mesma fonte → 1 alerta por lista e 3 `episodio_evento`; `coleta.fonte_normalizada` → 1 aviso por lista e episódio encerrado. `sem_sucesso_24h` com o episódio aberto → suprimido. |
| 08 | integração | Item `alta` já alertado + `coleta.ocorrencia_adicionada` e nova `relevancia.avaliada` `alta` (elevação diária) → nenhum alerta novo (UNIQUE `alta:<item>`). |
| 09 | integração | Settings com URL do Workflows, senha SMTP e segredo do Graph falsos; busca nos logs (`caplog`), `entrega.detalhe`, `alerta.*`, `evento.payload` e `auditoria` → 0 ocorrências; `repr(settings)` mascarado; variável ausente em produção → não sobe. |
| 10 | integração | `coleta.falha` com `parser`/`seletor_ausente` → as duas listas recebem; o corpo da equipe ClearAI tem fonte, URL, tipo, tentativas e último sucesso, sem link e sem texto da página. |
| 11 | integração | `relevancia.avaliada` `alta` + `classificacao.extracao_falhou` → só a lista `fiscal` tem alertas. Unidade: rota de `conteudo` para `equipe_clearai` no YAML → `sincronizar` recusa; a trava no código também recusa se o YAML for contornado. |
| 12 | integração | `diretoria@clearit.com.br` em `equipe_clearai.ativos` → recusado. |
| 13 | integração | 5 `seguranca.login_recusado` da mesma conta em 10 min → 1 alerta à equipe ClearAI (tipo, conta, origem, horário); 0 ao fiscal; o 6º evento 2 h depois → novo episódio. |

Testes de base (sem CA):
- toda rota de evento existe (contrato);
- `linha_de_base` → 0 alertas;
- ativação: 1.000 eventos antigos → 0 envios; fonte ainda `com_falha` → 1 "situação na ativação"; evento tardio com id menor → processado;
- despachante parado (batimento antigo) → o `vigia` envia 1 alerta direto e o despachante, ao voltar, não duplica;
- `processo_retomado` e `fila.normalizada` encerram os episódios;
- rajada: 30 `extracao_falhou` em 1 h → 10 alertas + 1 consolidado;
- segunda instância de cada laço falha ao obter o lock;
- o despachante não importa `coleta.coletores` nem `painel.web`.

## 11. Ordem de implementação

Um commit por tarefa, em pt-BR, com teste junto. Nada começa antes da aprovação da spec 009 e deste plano.

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T00 | `NNNN_alertas.sql` (schema, visões) + CHECK de `nucleo.trabalho.fila` com `alertas` + esquemas `coleta.processo_retomado`, `fila.normalizada`, `alertas.*` | base | T00 da 002, T04 do 001 |
| T01 | `config/alertas.yaml` + `alertas sincronizar` (listas, rotas, travas, auditoria) | 04, 11 (parte), 12 | D009-07 (lista vazia em dev) |
| T02 | Rotas + travas por categoria + teste de contrato sobre todos os tipos | 11 | — |
| T03 | Render: modelos Jinja2 (fiscal, equipe ClearAI), cartão adaptável, `GuardaPrivacidade` na saída | 06, 10 (conteúdo) | — |
| T04 | Canal e-mail `smtp` (STARTTLS, XOAUTH2 opcional) + SMTP falso | 05 (parte) | D009-04 (só produção) |
| T05 | Canal Teams `workflows` + servidor falso | 05 (parte) | D009-01 (só produção) |
| T06 | Entregador (fila `alertas`, tentativas, conferência da lista, `canal_falhou`/`normalizado`, `falha_envio_aberta`) + aviso na `base.html` | 05, 09 | T04, T05; `base.html` (010 T01) |
| T07 | Consumidor: dedup, episódios, janelas, normalização, ordem fora de sequência, rajada | 07, 08, 10, 13 | T02, T03 |
| T08 | Alta imediato + complemento de diagnóstico | 01 | contrato da 004/005 (§6.2); D009-03 |
| T09 | Agenda + resumo diário | 02 | D009-02 |
| T10 | Resumo semanal | 03 | `ordenar()` (006 T00); D009-10 |
| T11 | Lembretes D-3 (006) | CA006-08, CA006-09 | 006 T01 |
| T12 | Processo `despachante` (3 laços, locks, batimentos), serviço no Compose; `vigia`: batimento do despachante, envio de último recurso, `processo_retomado`, `fila.normalizada` | base, P5 | T06, T07 |
| T13 | `alertas ativar` + "situação na ativação" | ativação | T12 |
| T14 | Segredos: `SecretStr`, filtro de log, validação de host da URL, travas de produção | 09 | — |
| T15 | (Condicional) Canal `graph` e/ou `bot` | 05 | D009-04 = Graph / D009-01 = bot |
| T16 | Runbook: Workflows com conta de serviço, relay/OAuth ou Graph, `alertas testar`, rotação | implantação | D009-01, D009-04, D009-07, D009-08 |

Prioridade: T00 a T07 e T12 primeiro (falhas operacionais e de segurança já acumuladas desde a 001), depois T08 a T11 e T13 (ativação no fim da semana de 16 a 20/11).

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| R1 D009-01 / D009-04 / D009-07 sem resposta até 20/11 | Sem canal em produção | Interfaces + adaptadores falsos; `ALERTAS_ATIVO=false` mantém os eventos sem perda; só o runbook depende das respostas |
| R2 O Workflows e o Graph devolvem 202 sem garantir a publicação | Alerta "entregue" que ninguém viu | Resultado `aceito` (não `sucesso`); o e-mail sai em paralelo; semanal como prova de vida; o bot confirma a entrega se for o caminho |
| R3 Fluxo do Workflows ligado a uma conta pessoal | Para quando a conta é desativada | Conta de serviço ou coproprietários (D009-08); `canal_falhou` avisa |
| R4 SMTP AUTH básico desativado por padrão no fim de 12/2026 | E-mail para | Relay por conector ou XOAUTH2; Graph como alternativa |
| R5 Carga inicial e dias de DOU cheio geram rajada de falhas | Fiscal ignora os alertas | Linha de base sem alerta; um alerta por item; limite de rajada com consolidado (D009-11) |
| R6 Despachante e vigia parados juntos (VM ou banco fora do ar) | Silêncio | Healthcheck + restart; monitoramento externo da VM (plano 001 §12, em aberto) |
| R7 Cartão grande demais para o Teams | Resumo recusado | Truncar com link; o e-mail leva a versão completa |
| R8 Contratos da 004/005 mudam | Retrabalho no consumidor | Contrato explícito na §6.2; testes com eventos de fixture |
| R9 URL do Workflows vazada (o `sig` dá acesso de escrita ao canal) | Mensagens falsas no canal | Só em cofre ou env; nunca logada; rotação = recriar o gatilho |
| R10 Horário de verão ou fuso | Resumo na hora errada | São Paulo sem horário de verão desde 2019 (o `zoneinfo` cobre um eventual retorno); agenda em `America/Sao_Paulo` via `nucleo.tempo` |

## 13. Suposições e dúvidas

| ID | Situação | Suposição do plano | Se a resposta for outra |
| --- | --- | --- | --- |
| D009-01 | aberta (premissa atualizada: os conectores já foram retirados em 05/2026) | Adaptador `workflows` postando no canal do time fiscal; o lembrete aparece no canal | Mensagem direta pelo Workflows: um fluxo com "conversar com o Flow bot", com `destinatario` no corpo. Bot: implementar o adaptador `bot` (T15) e o runbook do Azure Bot; os modelos não mudam |
| D009-02 | aberta | 17h de São Paulo, segunda a sexta; o fim de semana entra no resumo de segunda; dia sem conteúdo não envia | Só configuração (`agenda.resumo_diario`) |
| D009-03 | aberta | Alerta `alta` sai na hora; quando o diagnóstico fica pronto, sai um complemento curto ("pré-diagnóstico pronto para revisão" + link), sem conteúdo da IA | Esperar o diagnóstico: o alerta é retido até `diagnostico.gerado` ou 60 min, o que vier antes; o CA009-01 (15 min) entra em conflito e precisa ser revisto |
| D009-04 | aberta | `smtp` (relay corporativo ou XOAUTH2 no Exchange Online); remetente por variável | Graph: T15, app próprio com `Mail.Send` restrito à caixa remetente |
| D009-06 | aberta (= D006-01) | Lembrete só para responsável da lista `fiscal` | Responsável externo exige mudar o P10 e criar uma terceira lista |
| D009-07 | aberta | Lista `equipe_clearai` vazia em dev; produção não sobe sem ela; envio 24×7 (sem silêncio fora de 8h às 20h) | Janela de silêncio: alertas fora do horário retidos até as 8h (configuração da agenda) |
| **D009-08** | **nova** (registrada na spec) | Os fluxos do Workflows são criados por uma conta de serviço da ClearIT, com a equipe ClearAI como coproprietária | Conta pessoal: risco R3 aceito e registrado no runbook |
| **D009-09** | **nova** (registrada na spec) | Itens `linha_de_base` ficam fora dos imediatos e dos resumos; falhas de processamento deles aparecem só como contagem no resumo diário | Incluí-los no semanal: só o filtro da consulta do resumo |
| **D009-10** | **nova** (registrada na spec) | Resumo semanal traz a contagem de `baixa` com link, sem a lista (RN21) | Lista completa de `baixa` ou nenhuma menção: só o modelo |
| **D009-11** | **nova** (registrada na spec) | Mais de 10 alertas imediatos do mesmo tipo por hora → um alerta consolidado com a contagem | Sem limite: `rajada` desligado |
| — | suposição | `coleta.sem_sucesso_24h` com o episódio `falha:<fonte>` aberto é suprimido (sequência falha → normalizada do CA009-07) | Alerta à parte de "24 h sem sucesso": rota própria, sem agrupamento com `falha:` |
| — | suposição | "Login falho" = recusas vistas pelo painel (plano 010) | Registros de entrada do Entra ID exigem Graph `AuditLog.Read.All` e um coletor novo |
| — | suposição | Tipo de evento sem rota é falha (alerta à equipe ClearAI), nunca "envia para todos" | — |
| — | dependência | Contratos da 004/005 (§6.2) e da 006 (`acoes_para_lembrete`, `ordenar`) | Ajustar este plano antes do código |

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

### Resoluções C2 a C5 (respostas de 30/11)

| Ponto | Resolução | Efeito no plano |
|---|---|---|
| C2 — agrupamento | Linha de base sem alerta → Zona Franca sempre individual → `gatilho=reavaliacao_diaria` agrupado por (dia, data_referencia) → demais: janela de 15 min, 10 individuais + 1 agrupado | Descarta o "10 por tipo por hora" (D009-11) |
| C3 — continuação | Continuação sem conteúdo da IA ("pré-diagnóstico pronto para revisão" + link); fio por `alerta_pai_id`; e-mail com `In-Reply-To`; Teams com mensagem nova "continuação de" | Confirma a proposta da D009-03 |
| C4 — horário | Alerta gravado na hora; entrega retida até as 8h do próximo dia útil para os operacionais da equipe ClearAI; segurança sempre imediata; "sistema fora do ar" (despachante parado ou banco fora) só no desenvolvimento | `PRESUMIDO(c4-horario-clearai)` |
| C5 — canais | Graph como canal principal, com certificado (D010-10) e app separado; a T04 (SMTP) sai; interface `Canal` única | Hoje só o canal `arquivo` |

### Contradições com o plano

- O §6.1 manda `coleta.falha` imediato, o que contradiz a spec revisada: alinhar para só `sem_sucesso_24h`.
- D009-04 (`smtp`) substituída pela C5 (Graph).

### Na demo

- **Motor em Python** (`painel/alertas/motor.py`, `regras.py`, `rajada.py`): regras no código; o YAML de listas e
  de regras fica para depois.
- **Canal `arquivo`**: gera `.eml` no disco (`painel/alertas/canais/arquivo.py`). Sem Teams e sem e-mail.
- Migração `0019_alertas.sql`. Caixa `/alertas` só da lista `fiscal`, com prévias dos resumos diário e semanal
  ("Prévia: ainda não enviado").
- O motor roda pela semente (etapa 009), sobre os eventos pendentes; não há despachante contínuo.
- Destinatários fictícios ligados aos logins de teste.

### Cortes da demo

- Graph, Workflows e bot do Teams; despachante; YAML de listas; vigia; resumo da linha de base.

### Presumidos desta feature

`c4-horario-clearai`, `m365-email`, `m365-teams` e `m365-clearai` (dependem do ADM do M365).
