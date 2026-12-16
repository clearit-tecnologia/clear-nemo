# Plano 005 — Pré-diagnóstico da IA

Status: **rascunho** · Spec: 005 (CHECKPOINT 1) · Constituição: v1.1 · Base: planos 001, 002 e 010 · Data: 29/10/2026

> Este plano reusa sem mudança a base do plano 001, as peças compartilhadas do plano 002 (fila `nucleo.trabalho`, `trabalhador`, `ServicoIA`, `painel.nucleo.texto`, datas tipadas e diff de NT) e o padrão "correção = nova versão" do plano 010 (§5.4). Também reusa as mudanças M1 a M4 do plano 004 (variação nas novas tentativas, máscara de CNPJ/CPF no texto de norma, tarefas periódicas e vigia de periódicas) e a função `painel.relevancia.datas.data_referencia()`. Acrescenta duas mudanças pequenas na base: M6 (`repriorizar`) e M7 (monitor de SLA no vigia).

## 1. Resumo

- Pacote `painel.diagnostico`, schema `diagnostico` e consumidor `diagnostico` no `trabalhador`. **Nenhum processo novo.**
- **Disparo:** o evento `relevancia.avaliada` de um item **oficial** com relevância final `media` ou `alta` cria um **pedido** imutável. O pedido registra o limite do SLA e gera o trabalho `diagnostico.gerar` na fila `ia`:
  - prioridade 10 a 13 para `alta` e 20 a 23 para `media`, com subfaixa pela proximidade da data;
  - itens complementares geram só a tarefa derivada "buscar ato oficial".
- **Uma chamada de LLM por diagnóstico**, com a entrada montada por código e limitada a cerca de 4.800 tokens. Fazem parte da entrada: janela de texto, trechos e motivos da 004, diff da NT, perfil, mapa, resumo agregado e até 3 itens oficiais relacionados escolhidos por regra.
- **O que a IA não decide é calculado por código** e fixado no schema especializado: data dos prazos, urgência, nível de prioridade (matriz), campos e prazos do briefing de NT, `requer_juridico` final, `baixa_confianca` e a ação da RN19.
- **Validação em cascata (P2):** schema → regras de domínio (fundamento oficial e literal, sem R$ nem %, `a_avaliar` com pendências). A saída descartada é registrada e conta como tentativa (D005-14). Esgotadas as tentativas, publica `diagnostico.falhou`.
- O diagnóstico é uma entidade com **versões imutáveis** (010 §5.4). A versão 1 vem da IA; as seguintes vêm do ajuste humano na 006, revalidado pelo mesmo serviço.
- **SLA de 1 h:** um monitor no `vigia` (M7) publica `diagnostico.atrasado`. Não há contingência externa automática (D005-01, D005-02).

## 2. Contexto técnico

**Reusa, sem mudança**

| Item | Uso na 005 |
| --- | --- |
| `nucleo.trabalho`, `enfileirar`, `@tarefa`, `consumir` (plano 002 §6.3) | Consumidor `diagnostico`; tarefa `diagnostico.gerar` (ia) |
| `ServicoIA`, adaptadores, `ia_artefato`, `ia_chamada`, `GuardaPrivacidade` (com M1 e M2 do plano 004) | Prompt e schema `diagnostico` v1 |
| `classificacao.vigente`, `datas_vigentes`, `extracao`, `diff_nt` + `diff_nt_entrada` | Texto, datas tipadas (`vigencia`, `homologacao`, `producao`) e campos alterados |
| `relevancia.vigente` e `painel.relevancia.datas` (plano 004) | Relevância, motivos, trechos e data de referência |
| `coleta.item`, `coleta.vinculo`, `coleta.item_pendente_ato_oficial` (plano 001) | Papel, relacionados por vínculo e tarefa "buscar ato oficial" |
| Leitores do Perfil Fiscal, do Mapa de Benefícios e `resumo_agregado()` (003; porta + fake) | Contexto da ClearIT |
| `nucleo.auditoria` + `registrar`, `exige(REVISAR_DIAGNOSTICO)`, padrão versionado (010) | Novo pedido humano e versões humanas (006) |
| `nucleo.tempo` | Data de geração e cálculos de prazo em São Paulo |

**Acrescenta**

| Item | Escolha |
| --- | --- |
| Pacote | `painel/diagnostico/{consumidor, pedido, entrada, ia_modelos, validacao, regras/{prazos, prioridade, juridico, rn19, monetario}, briefing, persistencia, servico, sla}` |
| Configuração | `config/diagnostico.yaml` (versão + SHA-256 = `regras_versao`) |
| Migração | `NNNN_diagnostico.sql` (número global no commit) |
| Contratos de teste | `tests/contratos/diagnostico/{validos,invalidos}/*.json`, `tests/fixtures/ia/diagnostico/` |

**Mudanças na base (justificadas)**

| # | Mudança | Por quê |
| --- | --- | --- |
| M6 | `nucleo.fila.repriorizar(con, chave, prioridade)`: só **reduz** o número da prioridade de um trabalho `pendente`, com log | Um item que passa de `media` para `alta` com o diagnóstico ainda na fila precisa subir (§5.1 da spec); `enfileirar` é idempotente e não altera trabalho existente |
| M7 | O vigia lê a visão `diagnostico.pedido_atrasado` a cada laço de 5 min e publica `diagnostico.atrasado` uma vez por pedido | CA005-13; a verificação precisa ser independente do `trabalhador`, porque o trabalhador parado é justamente o caso mais grave (mesma lógica do ADR-04) |

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | Só itens `oficial` geram pedido. Complementares geram só a tarefa "buscar ato oficial". No fundamento, `item_id` tem enum restrito aos itens oficiais enviados, e o código confere o `papel` no banco: fundamento complementar descarta a saída. |
| P2 A IA interpreta, não calcula | Datas, urgência, nível, briefing de NT, jurídico, RN19 e baixa confiança são calculados por código e explicáveis. Valor em R$, percentual fora do `fundamento.trecho`, fundamento ausente ou não literal e `a_avaliar` sem pendências levam a descarte. Divergência entre regra e IA vai para `divergencia`. A saída nunca é consertada. |
| P3 Humano no circuito | O diagnóstico nasce `aguardando_revisao`. Ações, mudança de benefício e indexação no chatbot dependem da aprovação na 006. A sugestão de benefício fica pendente (CA005-14). O briefing não é enviado pelo sistema. |
| P4 Privacidade | O contexto da ClearIT recebe só o resumo agregado da 003. A `GuardaPrivacidade` recusa CNPJ/CPF no contexto e mascara esses números no texto de norma (M2). O teste do CA005-11 procura CNPJ e razão social das fixtures no prompt. O adaptador externo fica desligado (D005-02). |
| P5 Falhar alto | Descartes vão para tabela e log WARN. Falha definitiva publica `diagnostico.falhou` para o fiscal. O SLA é vigiado fora do trabalhador (M7). IA indisponível e fila atrasada continuam com os eventos da 002. |
| P6 CPU primeiro | Uma chamada por diagnóstico, com janela limitada e prefixo em cache. Fila `ia` um por vez, com timeout de 420 s e no máximo 3 tentativas. Linha de base só sob demanda (D005-09). |
| P7 Rastreabilidade | Pedido, diagnóstico, versões, fundamento, descartes e divergências são imutáveis. Cada versão registra prompt, schema, modelo, adaptador, perfil, mapa, regras, duração e tentativas. |
| P8 Simplicidade | Sem dependência nova, sem índice vetorial antes da 007 (ADR-56) e sem processo novo. |
| P9 pt-BR | Prompt, briefing, mensagens e eventos em pt-BR; datas `dd/mm/aaaa` no briefing e na tela. |
| P10 Cada informação a quem age | Eventos `diagnostico.*` são da categoria `conteudo` e vão só ao fiscal. O briefing ao fornecedor é texto que o fiscal envia fora do sistema. |

## 4. Arquitetura

```mermaid
flowchart LR
  E004["relevancia.avaliada (004)"] --> CONS["Consumidor diagnostico"]
  CONS -- "oficial media/alta: pedido + trabalho" --> DB[("PostgreSQL: diagnostico, nucleo")]
  CONS -- "subiu para alta: repriorizar (M6)" --> DB
  subgraph TRB["trabalhador (fila ia, 1 por vez)"]
    G["diagnostico.gerar"] --> ENT["Montagem da entrada por código"]
    ENT --> SIA["ServicoIA (M1, M2)"]
    SIA --> VAL["Validação P2 + regras por código: prazos, matriz, jurídico, RN19, briefing"]
  end
  DB --> G
  VAL -- "versão 1 (ia) + eventos" --> DB
  VIG["vigia: SLA (M7)"] --> DB
  DB -- "diagnostico.gerado / falhou / atrasado" --> F009["009 Alertas (fiscal)"]
  DB -- "diagnostico.vigente, sugestões" --> F006["006 Revisão / 003 Mapa / 008"]
  W006["006: ajuste humano"] -- "nova_versao_humana (revalida)" --> DB
```

**Fluxo**

| Gatilho | Ação |
| --- | --- |
| `relevancia.avaliada` com `papel = oficial`, final `media`/`alta`, sem pedido para (`item`, `documento_versao`) e sem linha de base | Cria `pedido` (motivo `relevancia`) e enfileira `diagnostico.gerar`. Chave: `diagnostico:<item>:<documento_versao ou meta>:<pedido>` |
| O mesmo evento, com `anterior = media` → `alta` e trabalho pendente | `repriorizar` para a faixa de `alta` (M6) |
| Reclassificação humana (`origem = humano`, inclusive na linha de base) | Cria pedido com motivo `reclassificacao` |
| `solicitar_diagnostico` (006, a partir do `a_avaliar` ou de outro pedido manual) | Cria pedido com motivo `novo_pedido`; o diagnóstico anterior fica no histórico |
| Complementar `media`/`alta` | Nenhum pedido; o item aparece na visão `buscar_ato_oficial` |
| Relevância cai, ou o pedido já foi atendido | Nada: o diagnóstico existente é preservado |

## 5. Modelo de dados

Migração `NNNN_diagnostico.sql`. Todas as tabelas são imutáveis.

| Tabela | Conteúdo / chaves |
| --- | --- |
| `pedido` | `id`, `item_id`, `documento_versao_id` NULL, `avaliacao_id`, `relevancia`, `motivo` (`relevancia`/`reclassificacao`/`novo_pedido`/`linha_de_base_sob_demanda`), `referencia_sla_em` (captura do item quando o motivo é `relevancia` na 1ª avaliação; senão, criação do pedido — D005-08), `limite_sla_em`, `solicitado_por` NULL, `justificativa` (obrigatória quando humano), `chave_trabalho` UNIQUE, `linha_de_base`, `criado_em` |
| `diagnostico` | `id` uuid, `item_id`, `pedido_id` UNIQUE, `criado_em` |
| `diagnostico_versao` | `id`, `diagnostico_id`, `numero` (UNIQUE com o diagnóstico), `versao_anterior_id`, `origem` (`ia`/`humano`), `autor`, `justificativa`, `conteudo` jsonb (registro `diagnostico_registro` v1: saída validada + campos calculados) e colunas de consulta (`efeito`, `nivel`, `urgencia`, `esforco`, `confianca`, `baixa_confianca`, `requer_juridico`, `origem_juridico` (`regra`/`termo`/`ia`/NULL), `destaque_contrato`, `vigencia_pendente`, `data_referencia`, `rn19_aplicada`, `rn19_prazo_esgotado`, `tem_briefing`), `prompt_versao`, `schema_versao`, `modelo`, `adaptador`, `ia_chamada_id`, `perfil_versao`, `mapa_versao`, `regras_versao`, `duracao_ms`, `tentativas`, `criado_em` |
| `fundamento` | `versao_id`, `ordem`, `item_id`, `documento_versao_id`, `fonte_codigo`, `papel` (CHECK `= 'oficial'`), `trecho`, `pagina` NULL |
| `divergencia` | `versao_id`, `campo` (`requer_juridico`/`briefing`/`acao_rn19`), `valor_ia`, `valor_regra`, `regra`, `termo` NULL |
| `descarte` | `id`, `pedido_id`, `ia_chamada_id`, `tentativa`, `escopo` (`saida`/`fundamento`/`beneficio`), `motivo` (`sem_fundamento`/`trecho_inexistente`/`fonte_complementar`/`item_nao_citavel`/`valor_monetario`/`percentual_fora_do_fundamento`/`a_avaliar_sem_pendencia`/`pendencia_sem_a_avaliar`), `detalhe` (higienizado), `criado_em` |
| `sugestao_beneficio` | `id`, `versao_id`, `beneficio_id`, `status_sugerido`, `trecho`, `item_id`, `criado_em` |

**Visões**

- `diagnostico.vigente`: última versão do último diagnóstico por item.
- `diagnostico.situacao`: por pedido: `na_fila`, `em_execucao`, `gerado`, `falhou`, com `estado_revisao = 'aguardando_revisao'`. A 006 redefine esta visão (CREATE OR REPLACE) para incluir as decisões dela.
- `diagnostico.pedido_atrasado` (M7): pedido sem diagnóstico, sem falha definitiva, com `limite_sla_em < now()`, e com `etapa` igual a `na_fila` (mais a posição) ou `em_execucao`.
- `diagnostico.buscar_ato_oficial`: `coleta.item_pendente_ato_oficial` ∩ `relevancia.vigente` em (`media`, `alta`). Encerra sozinha quando o vínculo é criado (001).
- `diagnostico.sugestao_beneficio_base`: sugestões de diagnósticos não descartados. A visão "pendente" é da 003, que cruza com a tabela de decisões dela.

## 6. Contratos com outras features

### 6.1 Eventos publicados (`versao_esquema = 1`)

| Evento | Categoria | Payload | Consumidor |
| --- | --- | --- | --- |
| `diagnostico.gerado` | conteudo | `item_id`, `diagnostico_id`, `versao_id`, `pedido_id`, `relevancia`, `efeito`, `nivel`, `requer_juridico`, `baixa_confianca`, `vigencia_pendente`, `tem_briefing`, `rn19_aplicada`, `qtd_sugestoes_beneficio`, `linha_de_base`, `titulo`, `substitui_diagnostico_id` (opcional; atualização de 16/12/2026) | 009 (complemento do alerta `alta`, D009-03; resumo diário), 006, 007, 008 |
| `diagnostico.falhou` | conteudo | `item_id`, `pedido_id`, `motivo` (`saida_invalida`/`timeout`/`indisponivel`/`descartado:<motivo>`/`erro_interno`), `tentativas`, `titulo`; `chave_agrupamento = diagnostico:<item>` | 009 (fiscal: "diagnóstico falhou"), 008 |
| `diagnostico.atrasado` (vigia, M7) | conteudo | `item_id`, `pedido_id`, `titulo`, `referencia_sla_em`, `limite_sla_em`, `etapa`, `posicao_fila` NULL | 009 (fiscal), 008 |

### 6.2 Serviços (para 006, 003, 008 e CLI)

```python
def solicitar_diagnostico(con, ctx: ContextoAcesso | AtorSistema, item_id: UUID, justificativa: str) -> UUID: ...
def nova_versao_humana(con, ctx, diagnostico_id: UUID, numero_base: int, conteudo: dict,
                       justificativa: str) -> UUID: ...
#   revalida schema + P2 (fundamento, R$, %, a_avaliar) e recalcula prazos, matriz e jurídico;
#   requer_juridico nunca é desmarcado pelo ajuste (CA006-03 usa a mesma validação)
def validar_registro(conteudo: dict, contexto: ContextoValidacao) -> ResultadoValidacao: ...
```

CLI: `painel diagnostico listar|solicitar|mostrar --ator`.

### 6.3 Contratos por feature

| Feature | Contrato |
| --- | --- |
| 003 | Leitura do perfil, do mapa (`beneficio_id`, nome, tributo, status) e de `resumo_agregado()`. Lê `sugestao_beneficio_base` e grava as decisões na própria tabela. O status do mapa nunca muda pela 005 (CA005-14) |
| 004 | Consome `relevancia.avaliada`; lê `relevancia.vigente` e `datas.data_referencia` |
| 006 | Lê `diagnostico.vigente`; gera ações de `o_que_fazer` (a ação `regra_rn19` pode ser removida, a "Submeter ao jurídico" não); destaques: `baixa_confianca`, `destaque_contrato`, `a_avaliar`, `rn19_prazo_esgotado`; usa `nova_versao_humana` e `solicitar_diagnostico` com `exige(REVISAR_DIAGNOSTICO)` |
| 007 | Indexa só diagnósticos aprovados (evento da 006). RF33 fora do escopo (ADR-56) |
| 008 | Visões `vigente`, `situacao` e `buscar_ato_oficial`; efeito e pendências no Feed Governo |
| 010 | CA010-06 (imutabilidade do diagnóstico) fecha com estas tabelas |

## 7. Prompts, schemas e configuração

### 7.1 Arquivos e entrada

`recursos_ia/prompts/diagnostico/v1.txt` e `schemas/diagnostico/v1.json` (gerado de `painel/diagnostico/ia_modelos.py`). Regras de versão e hash iguais às da 002. A variável `$diagnosticos_relacionados` fica reservada e vazia na v1 (RF33).

| Bloco (ordem) | Origem | Tokens (máx.) |
| --- | --- | --- |
| Instruções, critérios de efeito (RN11/RN12), proibições (sem cálculo, R$ ou %) — prefixo em cache | prompt | 900 |
| Perfil (regime, operações, temas), Mapa (id, nome, status), resumo agregado | 003 | 750 |
| Item: título, tipo, fonte, datas tipadas, relevância, motivos e trechos da 004 | 002, 004 | 250 |
| Diff de NT: até 20 entradas por seção (chave, antes, depois, página); o restante como contagem | 002 | 600 |
| Itens citáveis: o próprio item + até 3 relacionados oficiais (título + 1 trecho) por vínculo, NT anterior ou `chave_referida` | 001, 002 | 300 |
| Texto: trechos da 004 + janelas em torno de temas e datas + início | 002 | 2.000 |
| **Total** | | **≤ 4.800** (saída ≤ 1.400; contexto 8.192) |

### 7.2 Schema `diagnostico.v1` (saída da IA, resumo)

```json
{ "type": "object", "additionalProperties": false,
  "required": ["efeito","pendencias_avaliacao","como_afeta","o_que_fazer","como_contornar","esforco",
               "justificativa_esforco","fundamento","confianca","requer_juridico","justificativa_juridico",
               "briefing_fornecedor_sistema","beneficios_afetados"],
  "properties": {
    "efeito": { "enum": ["positivo","negativo","neutro","misto","a_avaliar"] },
    "pendencias_avaliacao": { "type": "array", "items": { "type": "string", "maxLength": 300 } },
    "como_afeta": { "type": "string", "maxLength": 1500 },
    "o_que_fazer": { "type": "array", "maxItems": 6, "items": { "type": "object", "additionalProperties": false,
        "required": ["acao","prazo_sugerido_dias_da_vigencia","area_sugerida","esforco","justificativa_esforco"],
        "properties": { "acao": { "type": "string", "maxLength": 300 },
                        "prazo_sugerido_dias_da_vigencia": { "type": ["integer","null"], "minimum": -365, "maximum": 365 },
                        "area_sugerida": { "enum": ["fiscal","fornecedor_sistema","juridico","contratos_e_precos","outra"] },
                        "esforco": { "enum": ["baixo","medio","alto"] },
                        "justificativa_esforco": { "type": "string", "maxLength": 300 } } } },
    "como_contornar": { "type": "array", "maxItems": 4, "items": { "type": "object", "additionalProperties": false,
        "required": ["alternativa","riscos","envolve"],
        "properties": { "alternativa": { "type": "string", "maxLength": 500 }, "riscos": { "type": "string", "maxLength": 500 },
                        "envolve": { "type": "array", "items": { "enum": ["aditivo_contratual","revisao_preco_contrato_publico",
                                     "licitacao","contrato","estrutura_societaria","litigio"] } } } } },
    "esforco": { "enum": ["baixo","medio","alto"] },
    "fundamento": { "type": "array", "minItems": 1, "maxItems": 6, "items": { "type": "object", "additionalProperties": false,
        "required": ["item_id","trecho"], "properties": { "item_id": { "enum": ["<itens citáveis>"] },
                                                         "trecho": { "type": "string", "maxLength": 400 } } } },
    "confianca": { "type": "number", "minimum": 0, "maximum": 1 },
    "requer_juridico": { "type": "boolean" },
    "briefing_fornecedor_sistema": { "type": ["object","null"], "...": "o_que_mudou (texto); campos_afetados só sem diff" },
    "beneficios_afetados": { "type": "array", "items": { "...": "beneficio_id (enum do mapa), status_sugerido, trecho" } } } }
```

**Especialização determinística** (hash em `ia_chamada`):
- enums de `item_id` e `beneficio_id`;
- sem `campos_afetados` quando há diff, porque eles vêm do código (CA005-09).

**Registro gravado** (`diagnostico_registro` v1) = saída validada + campos de código:
- `o_que_fazer[].prazo_sugerido_data` e `origem` (`ia`/`regra_rn19`);
- `prioridade {nivel, urgencia, esforco, justificativa}`, com `esforco` agregado calculado por
  código como o maior esforço das ações;
- `requer_juridico` final + `motivos_juridico`;
- `briefing.prazo {homologacao, producao}` + `texto_pronto`;
- fundamento com `fonte`, `versao` e `pagina`, resolvidos no banco.

### 7.3 Validação e regras por código (em ordem)

| # | Etapa | Se falhar / resultado |
| --- | --- | --- |
| 1 | Schema (gramática + pydantic `extra="forbid"`) | `saida_invalida` → nova tentativa (M1) |
| 2 | `efeito = a_avaliar` exige `pendencias_avaliacao` não vazia; nos demais efeitos, a lista deve ser vazia | Rejeitada (`saida_invalida`), nova tentativa (CA005-19) |
| 3 | Fundamento: `item_id` citável e `papel = oficial` no banco | Complementar ou fora da lista → **saída descartada** |
| 4 | Fundamento: `contem_trecho` no texto extraído completo da versão citada (mascarado, M2) | Trecho removido (`descarte` escopo `fundamento`); sem fundamento restante → saída descartada (CA005-04, 05) |
| 5 | Detector monetário em todo texto fora de `fundamento.trecho`: `R\$`, `reais`, `mil reais`, `milh(ão\|ões) de reais`, `\d+(,\d+)?\s*%`, `por cento` | Saída descartada (`valor_monetario` / `percentual_fora_do_fundamento`; D005-05) |
| 6 | `beneficios_afetados[].trecho` literal | Sugestão removida (escopo `beneficio`) |
| 7 | Prazos: `data_referencia` (004); `prazo_sugerido_data = data_referencia + dias` | Sem data: datas `null` e `vigencia_pendente = true` (CA005-07) |
| 8 | Matriz: urgência pela data; nível = matriz[urgência][esforço]; justificativa gerada por código | CA005-08 |
| 9 | Jurídico: `true` se algum `envolve` ∈ {aditivo_contratual, revisao_preco_contrato_publico, estrutura_societaria, litigio} (origem `regra`); senão, termo da lista em `alternativa` ou `riscos` (origem `termo` + divergência com o termo); senão, `true` da IA com justificativa (origem `ia`). Só vale o OU, a IA nunca desmarca | CA005-20, 21 |
| 10 | `destaque_contrato` se `envolve` ∩ {contrato, licitacao} e jurídico `false` | Destaque na 006 |
| 11 | `baixa_confianca` se `confianca < limiar` (0,6) | Não descarta nem leva ao jurídico (CA005-22) |
| 12 | Briefing de NT (§7.4) e ação da RN19 (§7.5) | — |

Toda saída descartada é registrada em `descarte` e conta como tentativa. Ao esgotar `max_tentativas`, publica `diagnostico.falhou` (D005-14). Nada descartado aparece para revisão.

### 7.4 Briefing ao fornecedor do sistema fiscal (RF26)

- **NT com diff não vazio:** o código monta `campos_afetados` a partir de `diff_nt_entrada` (seções `campo` e `regra`: chave, operação, antes e depois). O prazo vem das datas tipadas (`homologacao`, `producao`). A IA contribui só com `o_que_mudou`, sujeito ao detector monetário. Se a IA devolver `null`, o código gera o briefing assim mesmo e registra a divergência.
- **Demais itens:** vale o briefing da IA, ou `null` (CA005-10).
- `texto_pronto` é renderizado por template pt-BR com datas `dd/mm/aaaa`. Não há envio automático.

### 7.5 RN19 por código

- **Condição:** `tipo = nota_tecnica` com `producao` identificada (inclusive a 1ª versão coletada, D005-10).
- **Ação:** "Confirmar com o fornecedor do sistema fiscal a adequação à NT <número> <versão>", com `area_sugerida = fornecedor_sistema`, origem `regra_rn19` e o briefing anexado.
- **Prazo:** `producao − rn19.dias_antes` (15). Se esse prazo já for anterior à data de geração, o prazo passa a ser a data de geração e `rn19_prazo_esgotado = true` (CA005-16, 17). A ação é incluída mesmo que a IA tenha sugerido algo parecido.

### 7.6 Configuração

`config/diagnostico.yaml`:

```yaml
versao: 1
sla_min: 60
limiar_baixa_confianca: 0.6
rn19: { dias_antes: 15 }
urgencia_dias: { alta: 30, media: 90 }        # > 90 ou sem data = baixa (D005-03)
matriz:                                        # nivel[urgencia][esforco]
  alta:  { baixo: alta,  medio: alta,  alto: alta }
  media: { baixo: media, medio: media, alto: alta }
  baixa: { baixo: baixa, medio: baixa, alto: media }
juridico_termos:                               # D005-15
  aditivo_contratual: ["aditivo", "termo aditivo"]
  revisao_preco_contrato_publico: ["reequilíbrio", "revisão de preço", "repactuação", "reajuste contratual"]
  estrutura_societaria: ["cisão", "incorporação", "fusão", "reorganização societária"]
  litigio: ["ação judicial", "mandado de segurança", "liminar", "medida judicial"]
areas: [fiscal, fornecedor_sistema, juridico, contratos_e_precos, outra]   # D005-12
relacionados: { modo: deterministico, max: 3 }
```

Em `config/ia.yaml`, tarefa `diagnostico`:
- `max_tokens_entrada: 4800`, `max_tokens_saida: 1400`;
- `timeout_s: 420`, `max_tentativas: 3`, `espera_min: [1, 2]`;
- prioridade `alta` 10 + subfaixa e `media` 20 + subfaixa, em que a subfaixa vale 0 (≤ 30 dias), 1 (≤ 90 dias), 2 (≤ 365 dias) ou 3 (sem data).

## 8. Decisões técnicas (ADRs curtos)

**ADR-49 Disparo por `relevancia.avaliada`, com pedido imutável que carrega o SLA.**
- Decisão: um pedido por (item, versão do documento) ou por solicitação humana; limite do SLA gravado; chave idempotente.
- Alternativa: disparar direto da 004 (acoplamento; a 004 passaria a conhecer o SLA).
- Consequência: o SLA é auditável e o vigia o confere só por SQL.

**ADR-50 Uma chamada por diagnóstico, com entrada montada por código.**
- Decisão: janela de cerca de 4.800 tokens; diff em vez do texto da versão anterior; prefixo fixo para cache.
- Alternativas: duas chamadas (análise + ações), com o dobro do custo em CPU; NT inteira no prompt (inviável).
- Consequência: uma NT longa é analisada pelos trechos e pelo diff, e não pelo documento inteiro.

**ADR-51 O que é regra fica fora da IA, fixado no schema especializado.**
- Decisão: datas, urgência, nível, campos do briefing de NT e RN19 são calculados por código; a IA dá dias relativos e esforço.
- Alternativa: deixar a IA preencher e só conferir (P2 proíbe a IA calcular).

**ADR-52 Validação em cascata; descarte conta como tentativa.**
- Decisão: as regras da §7.3, com registro de cada descarte e nova tentativa com variação (M1).
- Alternativa: falha definitiva no primeiro descarte (mais falhas visíveis e mais pedidos manuais).
- Consequência: no pior caso, 3 tentativas × 420 s + 3 min de espera, cerca de 24 min, o que ainda cabe no SLA de um item isolado.

**ADR-53 Jurídico monotônico: categoria, termo ou IA, nessa ordem de origem.**
- Decisão: OU lógico; ninguém desmarca, nem o ajuste humano da 006; divergência registrada com o termo.
- Alternativa: confiar só no `envolve` (falso negativo quando a IA esquece a categoria).
- Consequência: alguns falsos positivos (ex.: "incorporação" no sentido contábil), aceitos pelo lado seguro.

**ADR-54 RN19 como ação gerada por código.**
- Decisão: §7.5, independentemente da saída da IA; destaque de prazo esgotado.
- Alternativa: instruir a IA no prompt (não garante a presença da ação, P2).

**ADR-55 Matriz de prioridade em configuração versionada.**
- Decisão: tabela 3 × 3 aplicada por código, com justificativa textual gerada (D005-03).
- Alternativa: fórmula com pesos (menos legível para o fiscal).

**ADR-56 Relacionados por regra no MVP; RF33 fora do escopo.**
- Contexto: a "busca semântica" do §5.2 depende do índice da 007, previsto para 23 a 30/11. A RF33 exigiria um campo novo no schema, o que muda a spec.
- Decisão: relacionados por vínculo, NT anterior e `chave_referida`, até 3. `relacionados.modo: semantico` fica previsto para quando a 007 existir. `$diagnosticos_relacionados` reservado e vazio.
- Consequência: menos contexto em normas sem vínculo explícito. Nenhuma dependência nova.

**ADR-57 SLA: monitor no vigia, repriorização e nenhuma contingência externa automática.**
- Decisão: M6 e M7; `fila.atrasada` (45 min) da 002 continua valendo. O adaptador externo só entra com D005-01 e D005-02 respondidas.
- Alternativas: preempção da fila (inviável com o `llama-server` de slot único); segundo modelo, menor, para o diagnóstico (mais RAM e operação, contra o ADR-16).

**ADR-58 Diagnóstico como entidade com versões (010 §5.4); sugestões de benefício em registro próprio.**
- Decisão: `diagnostico` + `diagnostico_versao` (a 006 cria versões humanas); `sugestao_beneficio` lida pela 003, que é dona da decisão.
- Alternativa: a 005 gravar direto no mapa (fere P3 e a fronteira entre features).

## 9. Dependências

Nenhuma nova. Usa psycopg, pydantic, PyYAML, `string.Template`, `re` e `datetime` da stdlib e as peças da 002 e da 010.

## 10. Estratégia de testes

Base dos planos 001, 002, 004 e 010. Adaptador `fixo` ou espião, relógio falso e fixtures fictícias da 003. Nenhum LLM real no CI.

| CA | Tipo | Como testar |
| --- | --- | --- |
| 01 | integração | Item `alta` capturado às 10h00 (relógio); cadeia 002 → 004 → 005 com `fixo`: versão 1 válida criada antes das 11h00 e `situacao.estado_revisao = aguardando_revisao` |
| 02 | integração | Eventos com `baixa` e `nao_se_aplica`: 0 pedidos e 0 trabalhos |
| 03 | integração | Manchete complementar `alta`: 0 pedidos; item em `buscar_ato_oficial`; vínculo criado → sai da visão |
| 04 | integração | `fixo` com `fundamento: []` (sem gramática): `descarte` com `sem_fundamento`, log WARN, 0 versões |
| 05 | integração | Único trecho inexistente: trecho removido e saída descartada |
| 06 | unidade + integração | "impacto estimado de R$ 120 mil" em `como_afeta`: `valor_monetario`; tabela de casos do detector (R$, %, "por cento", data e número de artigo não disparam) |
| 07 | unidade | Vigência 01/01/2027 e −30 → 02/12/2026; sem vigência → `null` + `vigencia_pendente` |
| 08 | unidade | Tabela da matriz (9 casos); urgência alta × esforço alto → nível configurado e justificativa com a regra |
| 09 | integração | NT v1.20 → v1.30 com `cClassTrib` alterado: `campos_afetados` vindos do diff, prazos de homologação e produção, `texto_pronto` em pt-BR |
| 10 | integração | Item sem efeito em sistema, `fixo` com `null`: `briefing = null`, `tem_briefing = false` |
| 11 | integração | Prompt renderizado com as fixtures da 003: nenhum CNPJ nem razão social; CNPJ no texto de norma sai como `[CNPJ]` |
| 12 | integração | Servidor falso estoura o timeout 3 vezes: 3 tentativas, `diagnostico.falhou` com `timeout` |
| 13 | integração | Pedido das 10h00 sem diagnóstico; vigia às 11h05 (relógio): um `diagnostico.atrasado` com etapa; 2º ciclo sem repetição |
| 14 | integração | `beneficios_afetados` com IPI `extinto`: linha em `sugestao_beneficio`; status do mapa inalterado |
| 15 | contrato | Exemplos válidos e inválidos (sem fundamento, com R$, campos faltando, `a_avaliar` sem pendência) por `validar_registro`; schema JSON = pydantic |
| 16 | integração | NT com produção em 01/02/2027: ação `regra_rn19`, `fornecedor_sistema`, prazo 17/01/2027, briefing anexado, mesmo com `o_que_fazer` vazio da IA |
| 17 | integração | Produção em 10 dias: prazo = data de geração, `rn19_prazo_esgotado = true` |
| 18 | integração | `a_avaliar` com pendências: versão válida, efeito "A avaliar" e pendências no registro |
| 19 | integração | `a_avaliar` sem pendências: `saida_invalida`, 2ª tentativa com temperatura 0,3 (M1) |
| 20 | unidade + integração | `envolve = [revisao_preco_contrato_publico]` e IA `false`: `requer_juridico = true`, origem `regra`, divergência |
| 21 | unidade + integração | "propor aditivo de reequilíbrio ao contrato" e `envolve` vazio: `true`, origem `termo`, divergência com o termo "aditivo" |
| 22 | integração | `confianca = 0,45` sem contorno jurídico: `baixa_confianca = true`, `requer_juridico = false`, versão gravada |

Testes de base:
- imutabilidade das tabelas;
- `repriorizar` só reduz e só em pendente (M6);
- `nova_versao_humana` não desmarca o jurídico e recusa ajuste sem fundamento;
- relacionados só oficiais;
- o vigia não importa `painel.diagnostico` (só a visão).

## 11. Ordem de implementação

Um commit por tarefa (`005-Tnn: ...`). Pré-requisitos: tarefas T00 a T08 do plano 004 (evento `relevancia.avaliada`, M1 a M4) e T00 a T06, T08, T12 e T16 do plano 002.

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T00 | `NNNN_diagnostico.sql` + teste de catálogo | base, CA010-06 | 002 T08 |
| T01 | M6 (`repriorizar`) | base | 002 T01 |
| T02 | Consumidor, pedido, prioridades e visão `buscar_ato_oficial` | 02, 03 | 004 T05 |
| T03 | Schema e prompt v1, modelos pydantic, especialização, exemplos de contrato | 15 | — |
| T04 | Montagem da entrada (janelas, diff, relacionados, contexto 003) + privacidade | 11 | Leitores da 003 (fake) |
| T05 | Validação P2 (etapas 1 a 6), `descarte`, falha definitiva | 04, 05, 06, 12, 18, 19 | T03; D005-05 (suposição) |
| T06 | Regras por código: prazos, matriz, baixa confiança | 07, 08, 22 | D005-03 (suposição) |
| T07 | Jurídico (categoria + termos + IA) e divergências | 20, 21 | D005-15 (suposição) |
| T08 | Briefing (diff e template) e RN19 | 09, 10, 16, 17 | 002 T16; D005-10, D005-11 |
| T09 | Tarefa `diagnostico.gerar` ponta a ponta + eventos + sugestões de benefício | 01, 14 | T02 a T08 |
| T10 | M7 (SLA no vigia) + `diagnostico.atrasado` | 13 | 002 T03 |
| T11 | Serviços `solicitar_diagnostico` e `nova_versao_humana` + CLI | base 006 | 010 T05/T06 |
| T12 | Medição na VM (suíte `llm_real`): tempo por diagnóstico e cenários de lote; resultado anexado à D005-01 | SLA | 002 T18 |

## 12. Riscos

| Risco | Mitigação |
| --- | --- |
| R1 SLA de 1 h estoura em lotes (fila única com 002 e 004) | Prioridade por etapa, subfaixa por data, `repriorizar`, alerta; medição na T12; alavancas da D005-01 |
| R2 Regra de 365 dias da 004 multiplica os pedidos `media` | D004-12; métrica de pedidos por motivo de relevância |
| R3 Modelo de 8B gera R$/% ou trechos parafraseados | Prompt explícito; descarte + nova tentativa com variação; taxa de descarte por motivo em `descarte` |
| R4 Saída longa (cerca de 1.400 tokens) é lenta em CPU | `maxItems` nos arrays e `maxLength` nos textos; timeout de 420 s |
| R5 Termos do jurídico com falso positivo | Lado seguro; divergência visível; lista em configuração |
| R6 A 003 ainda sem plano (mapa, resumo, sugestões) | Portas com fake; contrato da §6.3 |
| R7 Mesma semana da 004 | T03 a T08 testáveis com eventos sintéticos, sem esperar a 004 completa |

Estimativa (hipóteses do plano 002 §12; medir na T12):

| Trabalho na fila `ia` | 8B | 4B |
| --- | --- | --- |
| Diagnóstico (cerca de 3.800 tokens fora do cache / 700 a 1.200 de saída) | 2–4,5 min | 1–2,5 min |
| Item `alta` isolado (002 + 004 + 005) | 4–7 min | 2–4 min |
| Lote de 10 oficiais, 3 relevantes | 19–36 min | 10–19 min |
| Lote de 20 oficiais, 6 relevantes | 39–72 min (estoura no fim do lote) | 20–37 min |

## 13. Suposições e dúvidas

| ID | Situação | Suposição do plano | Se a resposta for outra |
| --- | --- | --- | --- |
| D005-01 | aberta | Aceitar o atraso com alerta (`fila.atrasada` aos 45 min e `diagnostico.atrasado` aos 60 min). Alavancas, em ordem: medir na T12; modelo de 4B (ADR-16) se o p95 do lote típico passar de 45 min; camada 1 antes do LLM da 002 (mudança na 002); externo só com D005-02 | Contingência externa autorizada: regra de desvio por tarefa quando `fila.atrasada`, registrada em `ia_chamada.adaptador` |
| D005-02 | aberta | Adaptador externo desligado | Só configuração + guardas da 002 |
| D005-03 | aberta | Urgência alta ≤ 30 dias, média ≤ 90, baixa > 90 ou sem data; matriz da §7.6 | Só configuração |
| D005-05 | aberta | % e R$ só em `fundamento.trecho` (texto da spec) | Permitir % literal em `como_afeta` quando o mesmo valor está no fundamento: uma regra no detector |
| D005-06 | aberta | Não afeta a 005 (a ação do jurídico é da 006) | — |
| **D005-08** | **nova** (registrada na spec) | SLA conta da captura na 1ª avaliação; para elevação posterior, reclassificação ou novo pedido, conta da criação do pedido | Contar sempre da captura: itens elevados nascem atrasados; muda só `referencia_sla_em` |
| **D005-09** | **nova** (registrada na spec) | Linha de base não gera diagnóstico automático; só por reclassificação ou pedido | Gerar: centenas de diagnósticos em prioridade 90 (dias de CPU) |
| **D005-10** | **nova** (registrada na spec) | RN19 vale para toda NT com produção identificada, inclusive a 1ª versão coletada | Só "nova versão": exigir `diff_nt` na condição |
| **D005-11** | **nova** (registrada na spec) | `briefing.prazo` com homologação e produção (RF26), preenchido por código | Prazo único: uma chave a menos no registro |
| **D005-12** | **nova** (registrada na spec) | `area_sugerida` ∈ {fiscal, fornecedor_sistema, juridico, contratos_e_precos, outra} | Só configuração + enum do schema (v2) |
| **D005-13** | **nova** (registrada na spec) | "Buscar ato oficial" só para complementares `media`/`alta`; encerra só por vínculo | Encerramento manual: tabela de decisão + auditoria |
| **D005-14** | **nova** (registrada na spec) | Saída descartada conta como tentativa e gera nova tentativa | Falha direta: `max_tentativas = 1` para descartes |
| **D005-15** | **nova** (registrada na spec) | Lista de termos do jurídico em configuração versionada (equipe ClearAI, via PR) | Edição pelas administradoras: mover para o Perfil Fiscal (003), com versão e auditoria |
| — | fora do escopo | RF33 (diagnóstico novo cita aprovados): exige campo novo no schema; entrada reservada (ADR-56) | Spec 005 + schema v2 depois da 007 |
| — | suposição | Antes da 006, consulta e pedido pela CLI com `--ator` | — |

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
| D005-01 | Prioridade fixa 10/11/12/20 (alta da Zona Franca → NT com produção → demais altas → média) | Depois da demo |
| D005-02 | Adaptador externo desligado | `PRESUMIDO(dir-d005-02)` em `config/ia.yaml` |
| D005-03 | Matriz de prioridade | `config/diagnostico.yaml` com `PRESUMIDO(fis-d005-03)` |
| D005-05 | R$ ou "reais" → descarte; percentual só em `como_afeta`, entre aspas e presente em algum `fundamento.trecho` | Regra `percentual_fora_do_fundamento` no detector |
| D005-06 | Destino do jurídico configurável | `juridico_destino` com `PRESUMIDO(dir-d005-06)` |
| D005-11 | Prazos do briefing por código (`classificacao.datas_vigentes`) | Coluna `briefing_prazo_pendente` |
| D005-12 | `area_sugerida` inclui `comercial` e `ti` | Enum do schema |
| D005-13 | Cancelamento | Depois da demo |
| D005-14 | Falha → `diagnostico.falhou` + situação `falhou`; motivo em `diagnostico.descarte` | `ia_chamada` é imutável: ajustar a spec |
| D005-15 | Termos do jurídico em YAML com histórico | `PRESUMIDO(fis-d005-15)` |
| D006-09 | RN19 é `o_que_fazer[0]` com `origem=regra_rn19` | Quem une duplicadas é a 006 |
| D006-10 | Esforço e justificativa por ação no schema v1 | Esforço do diagnóstico = maior entre as ações (por código); a 006 usa o valor de cada ação |

### Contradições a registrar

- Spec §5.3, §5.4 e §5.7 e plano §7.2, §7.3 e §7.6 desatualizados em relação às respostas acima.
- Nomes divergentes entre o plano 006 §6.1 e a 005 (`requer_juridico_origem`, nomes dos serviços): valem os da 005.
- D006-09 × ADR da 006 (RN19 não removível).
- Ordem de início: D005-03 × plano 006 × D006-13.
- Na demo, a data de referência é calculada de `classificacao.datas_vigentes`.
- Coluna `adaptador` em texto livre (`fixo` na demo).

### Na demo

- Geração pela função real `gerar()` com o `AdaptadorFixo` (ADR-D005-demo): validação P2, regras por código, RN19,
  briefing da NT, jurídico por termo e descarte de saída com R$ (nova tentativa registrada).
- Migração `0016_diagnostico.sql`. Telas de detalhe com os selos "Demo" e "Gerado com respostas prontas de
  demonstração (sem LLM)".
- O consumidor não está registrado no trabalhador: os diagnósticos vêm da semente (etapa 005).

### Presumidos desta feature

`dir-d005-02`, `dir-d005-06`, `fis-d005-03` e `fis-d005-15`.

## Atualização de 16/12/2026 — marca de substituição (`substitui_diagnostico_id`)

> Formato combinado com o Kaike e a Ágatha em 15/12/2026 (D006-28, D006-29; D008-12; plano 009 §6.2). Registrado
> pelo Vinicius, que implementa esta parte a pedido da 006; **aprovado pela Rachel, dona desta spec, em 16/12/2026**
> (commit só com os testes passando). As demais seções deste plano não foram reescritas.

- **Dado:** `diagnostico.diagnostico.substitui_diagnostico_id` (uuid, opcional, FK para o próprio
  `diagnostico.diagnostico`) aponta para o diagnóstico anterior do mesmo item, **em qualquer estado**. Exposto no fim
  de `diagnostico.vigente` e de `diagnostico.situacao` e no payload de `diagnostico.gerado` (campo opcional, sem
  mudar `versao_esquema`: eventos antigos não o têm).
- **Preenchimento:** gatilho `BEFORE INSERT` (migração `0021_diagnostico_substituicao.sql`) escolhe o diagnóstico
  mais recente do item; com valor informado, confere que é do mesmo item (senão `P0002`). Lock por item contra dois
  diagnósticos simultâneos. Vale para o serviço e para a semente da demo.
- **Quem decide o que fazer com isso é quem lê:** a 006 prioriza e avisa só quando o anterior estava aprovado ou
  ajustado (D006-28); a 008 (selo nas Prioridades) e a 009 (resumo diário) seguem a mesma regra; a 007 tira o
  substituído da base.
- **Sem preenchimento retroativo:** diagnósticos anteriores à 0021 ficam com o campo nulo (tabelas imutáveis; até
  aqui, só dados de demonstração).
- **Tarefa:** T13.
