# Plano 004 — Filtro de relevância em duas camadas

Status: **rascunho** · Spec: 004 (CHECKPOINT 1) · Constituição: v1.1 · Base: planos 001, 002 e 010 · Data: 29/10/2026

> Reusa sem mudança a base do plano 001 (banco, imutabilidade, outbox, auditoria, vigia, padrão de testes), as peças compartilhadas do plano 002 (fila `nucleo.trabalho`, processo `trabalhador`, `painel.nucleo.ia`, `painel.nucleo.texto`, classificação, datas tipadas e diffs) e a base web do plano 010 (`exige`, `registrar`, CSRF, componente de histórico). Propõe cinco mudanças pequenas na base (M1 a M5, §2), todas justificadas; M1 a M4 também servem ao plano 005.

## 1. Resumo

- Pacote `painel.relevancia`, schema `relevancia` e consumidor `relevancia` no `trabalhador`. **Nenhum processo novo.**
- Cada item passa por três passos:
  - **camada 1** por regras, na fila `geral`: trilha Zona Franca, depois exclusão, depois "sem termos da reforma";
  - **camada 2** por LLM, na fila `ia`: prioridade 30 para oficiais, 35 para complementares e 90 para a linha de base;
  - **consolidação** por código: regras de elevação RN22 e RN10 e sinalização de prazo.
  A consolidação roda na mesma transação que grava o resultado da camada que decidiu.
- Cada avaliação é **imutável e numerada por item** (`relevancia.avaliacao`), no mesmo desenho da `classificacao` da 002. O motivo é sempre gravado com regra, termo ou trecho (O2).
- Item `nao_se_aplica` **nunca sobe**. A regra de prazo gera uma **sinalização** (registro imutável) que só a tela lê. Não há evento de alerta nem diagnóstico (P3).
- **Reavaliação diária** só por regras, sem LLM. Ela é uma tarefa periódica do `trabalhador` (M3), conferida pelo `vigia` (M4). Uma versão nova só é criada quando algo muda.
- **NT espera o diff da 002.** Diff não vazio em campos, regras ou códigos conta como `leiaute`: é resolvido por código e sai do enum oferecido ao LLM (CA004-14).
- A reclassificação e a confirmação de descarte usam um serviço único. Há a tela "Descartados" sobre a base web (010, fase A) e uma CLI de apoio, com `exige(RECLASSIFICAR)` e auditoria na mesma transação.
- Há um conjunto de teste fictício (≥ 34 casos, YAML versionado) e o comando `painel relevancia avaliar-conjunto`. No CI ele roda com o adaptador `fixo` e termina com código de saída diferente de 0 abaixo do limite.

## 2. Contexto técnico

**Reusa, sem mudança**

| Item | Uso na 004 |
| --- | --- |
| `nucleo.trabalho`, `enfileirar`, `@tarefa`, `nucleo.eventos.consumir` (plano 002 §6.3) | Consumidor `relevancia`; tarefas `relevancia.avaliar` (geral), `relevancia.camada2` (ia) e `relevancia.reavaliar_prazos` (geral, periódica) |
| `ServicoIA`, adaptadores `local`/`externo`/`fixo`, `ia_artefato`, `ia_chamada`, ADR-17 e ADR-18 | Prompt e schema `relevancia` v1; custo registrado em `ia_chamada` |
| `painel.nucleo.texto` | `contem_trecho`, normalização e casamento por palavra inteira (como o CA001-28) |
| `classificacao.vigente`, `datas_vigentes`, `ultimo_diff_nt`, `ultimo_diff_tabela`, `extracao` | Entrada: tipo, tributos, temas, datas tipadas, texto extraído, diffs |
| `coleta.item` (`papel`, `trilha`, `linha_de_base`, `natureza`) | Papel e trilha vêm do catálogo e nunca são inferidos (P1) |
| `nucleo.auditoria` + `registrar`, `exige`, `ContextoAcesso`, `base.html`, CSRF (plano 010) | Reclassificação, confirmação e tela |
| Leitor do Perfil Fiscal (porta + fake, T12 do plano 002) e `FonteReferencia.resumo_agregado()` (spec 003, CA003-13) | Temas, exclusões, termos da trilha e resumo agregado |
| `nucleo.tempo` | "Hoje" em America/Sao_Paulo para as regras de prazo |

**Acrescenta**

| Item | Escolha |
| --- | --- |
| Pacote | `painel/relevancia/{consumidor, camada1, camada2, ia_modelos, datas, elevacao, sinalizacao, reavaliacao, servico, rotas, conjunto, persistencia}` |
| Configuração | `config/relevancia.yaml`; a versão do arquivo + o SHA-256 formam `regras_versao` |
| Migração | `NNNN_relevancia.sql` (número global atribuído no commit, como na 010) |
| Testes | `tests/conjuntos/relevancia/v1.yaml`, `tests/fixtures/ia/relevancia_camada2/` |

**Mudanças na base (justificadas)**

| # | Mudança | Por quê |
| --- | --- | --- |
| M1 | `ServicoIA.executar(..., tentativa: int)`. A 1ª tentativa usa temperatura 0. Da 2ª em diante, usa `ia.yaml: nova_tentativa_temperatura` (padrão 0,3) e `seed = 42 + tentativa`, gravados em `ia_chamada.parametros` | Com temperatura 0 e seed fixa, o `llama-server` repete a mesma saída inválida, e a nova tentativa do CA004-06 e do CA005-19 não serviria para nada. Continua reprodutível pelo registro. Vale também para a 002 |
| M2 | A `GuardaPrivacidade` passa a separar dois tipos de variável. **Contexto da ClearIT** (perfil, mapa, resumo agregado): recusa CNPJ/CPF, como hoje. **Texto de norma**: CNPJ/CPF trocados por `[CNPJ]`/`[CPF]` antes do envio. O `contem_trecho` valida contra o texto mascarado, e a contagem vai para `ia_chamada.parametros.mascaras` | Um ato público com CNPJ (por exemplo, um ADE no DOU) travaria o item para sempre (P5). A máscara protege tanto quanto a recusa (P4) |
| M3 | Tarefas periódicas por `@periodica(tipo, hora_local)`. Em cada varredura, o laço consumidor do `trabalhador` enfileira a periódica do dia com chave `<tipo>:<aaaa-mm-dd>` (idempotente) e `disponivel_em` na hora configurada | Reavaliação diária sem agendador novo (P8). O agendador do `coletor` (ADR-03) continua só com as fontes |
| M4 | Vigia: periódica do dia não concluída até `hora + 2 h` gera `fila.periodica_atrasada` (operacional, uma vez por episódio) | P5, com verificação independente (mesma lógica do ADR-04) |
| M5 | Na 002, o `ao_falhar` do `diff_nt` publica `classificacao.diff_nt_falhou` (`item_id`, `causa`, `tentativas`, `titulo`; categoria `conteudo`) | Hoje a falha do diff fica só no estado do trabalho, o que é uma lacuna de P5. Além disso, a 004 espera o diff para avaliar uma NT |

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | O `papel` e a `trilha` vêm de `coleta.item`. Complementares passam pelo filtro, mas a relevância delas é só **sinal**: o evento carrega o `papel`, e a 005 não gera diagnóstico para elas. |
| P2 A IA interpreta, não calcula | O LLM só classifica e cita. Contagem de dias, data de referência, elevação, sinalização e `leiaute` por diff são decididos **por código**, com regra registrada. Saída fora do schema ou com trecho inventado em `trechos` é rejeitada, sem conserto (ADR-42). `alteracoes` sem trecho literal é descartada e não eleva (CA004-17). Quando a regra diverge do LLM, vale a regra e a divergência fica registrada (`motivo` + `descarte_ia`). |
| P3 Humano no circuito | Descartado nunca sobe sozinho. A sinalização fica só na tela. Reclassificar e confirmar exigem `RECLASSIFICAR` e justificativa, e a auditoria é gravada na mesma transação. |
| P4 Privacidade | O prompt recebe só os códigos e descrições dos temas do perfil e o **resumo agregado** (003). A `GuardaPrivacidade` atua no contexto, e a máscara no texto da norma (M2). Um teste busca CNPJ e razão social das fixtures no prompt renderizado (CA004-11). |
| P5 Falhar alto | Camada 2 com falha persistente deixa o item `relevancia_pendente` e publica o evento `relevancia.pendente`, que vai ao fiscal. Diff que falha publica evento (M5) e a avaliação segue sem `leiaute`. Periódica atrasada gera evento do vigia (M4). Não existe `except: pass`. |
| P6 CPU primeiro | A camada 1 resolve sem LLM a trilha ZFM, as exclusões e os itens sem relação com a reforma. Há uma chamada de LLM por item, com janela de 2.500 tokens. A reavaliação diária não usa LLM. A camada 2 é reaproveitada quando texto e perfil não mudam. |
| P7 Rastreabilidade | Avaliações, motivos, trechos, sinalizações e decisões são imutáveis. Cada avaliação aponta para a classificação, o diff, a `ia_chamada` e as versões de prompt, schema, modelo, regras e perfil. |
| P8 Simplicidade | Sem processo novo, sem dependência nova e sem agendador novo: só uma tabela de periódicas no consumidor existente (M3). |
| P9 pt-BR | Motivos, telas, CLI, eventos e mensagens em pt-BR. "Hoje" em São Paulo; datas `dd/mm/aaaa` na tela. |
| P10 Cada informação a quem age | `relevancia.*` é da categoria `conteudo` e só vai ao fiscal. A sinalização não gera evento. `fila.periodica_atrasada` é operacional, sem texto de norma. |

## 4. Arquitetura

```mermaid
flowchart LR
  subgraph TRB["processo trabalhador (002)"]
    CONS["Consumidor relevancia + periódicas (M3)"]
    C1["relevancia.avaliar (geral): camada 1 + consolidação"]
    C2["relevancia.camada2 (ia, prio 30/35/90): LLM + validação + consolidação"]
    RD["relevancia.reavaliar_prazos (geral, diária): só regras"]
  end
  DB[("PostgreSQL: classificacao, relevancia, nucleo")]
  SIA["ServicoIA (M1, M2)"]
  WEB["web (010): aba Descartados, reclassificar, confirmar"]
  VIG["vigia: periódica atrasada (M4)"]
  DB -- "classificacao.concluida / diff_nt_gerado / diff_nt_falhou / diff_tabela_gerado" --> CONS
  CONS --> C1
  C1 -- "passa à camada 2" --> C2
  C2 --> SIA
  C1 --> DB
  C2 --> DB
  RD --> DB
  WEB -- "exige(RECLASSIFICAR) + auditoria" --> DB
  VIG --> DB
  DB -- "relevancia.avaliada" --> F005["005 Diagnóstico"]
  DB -- "relevancia.avaliada / pendente" --> F009["009 Alertas"]
  DB -- "visões vigente, descartados, sinalizacao_pendente" --> F008["008 Dashboard"]
```

**Fluxo por evento** (consumidor `relevancia`)

| Evento | Ação |
| --- | --- |
| `classificacao.concluida` | Se o item é `nota_tecnica` e existe trabalho `classificacao.diff_nt` pendente ou em execução para ele (enfileirado na mesma transação da classificação), não faz nada e espera o diff (ADR-45). Nos demais casos, enfileira `relevancia.avaliar` (gatilho `classificacao`) |
| `classificacao.diff_nt_gerado`, `classificacao.diff_nt_falhou` (M5), `classificacao.diff_tabela_gerado` | Enfileira `relevancia.avaliar` (gatilho `diff`) |
| `classificacao.extracao_falhou`, `classificacao.pendente` | Nada: a 002 já alerta. O item fica sem avaliação (suposição na §13) |
| Periódica `relevancia.reavaliar_prazos` (padrão 00:30 de São Paulo) | Recalcula elevação e sinalização dos candidatos (§7.5); grava só o que mudou |

**Tarefa `relevancia.avaliar`** (geral). Chave: `relevancia:<item>:<classificacao_id>:<diff_id ou 0>`.
1. Roda a camada 1 (§7.4). Se ela decidir, consolida e grava na mesma transação.
2. Senão, reaproveita a camada 2 anterior quando `extracao_id` e `perfil_versao` são os mesmos (gatilho `diff` ou correção de data pela 002), consolida e grava.
3. Senão, enfileira `relevancia.camada2`.

**Tarefa `relevancia.camada2`** (ia). Chama o `ServicoIA`, valida (§7.3), consolida, grava e publica, numa única transação, com a chamada ao LLM fora dela, como na 002. Se a falha persistir, `ao_falhar` publica `relevancia.pendente`.

## 5. Modelo de dados

Migração `NNNN_relevancia.sql`. "I" = imutável (`nucleo.tornar_imutavel`). Todo `*_em` é `timestamptz` UTC; datas normativas e `data_avaliacao` são `date`.

| Tabela | I | Conteúdo / chaves |
| --- | --- | --- |
| `avaliacao` | sim | Colunas principais: `id` uuid, `item_id`, `numero` (UNIQUE com o item), `anterior_id` NULL, `papel`, `linha_de_base`. Origem e decisão: `origem` (`regra`/`ia`/`sistema`/`humano`, vocabulário do 010 §5.4), `gatilho` (`classificacao`/`diff`/`reavaliacao_diaria`/`reclassificacao`/`reprocessamento`), `camada` (`1`/`2`/`humano`), `relevancia_camada`, `relevancia_final` (ambas `alta`/`media`/`baixa`/`nao_se_aplica`), `motivo_principal`, `justificativa` (texto da camada 2 ou da pessoa). Datas: `data_referencia` NULL, `tipo_data_referencia` (`vigencia`/`producao`) NULL, `trecho_data` NULL, `dias_ate_data` NULL, `data_avaliacao` (São Paulo). Vínculos: `classificacao_id`, `extracao_id` NULL, `diff_nt_id` NULL, `diff_tabela_id` NULL, `camada2_origem_id` NULL (avaliação cuja camada 2 foi reaproveitada), `ia_chamada_id` NULL. Versões: `prompt_versao`, `schema_versao`, `modelo`, `adaptador`, `regras_versao`, `perfil_versao`. Autoria: `ator`, `criado_em`. CHECK: `justificativa` obrigatória quando `origem = 'humano'`; `relevancia_final` ≥ `relevancia_camada`, exceto quando `origem = 'humano'` |
| `motivo` | sim | `avaliacao_id`, `ordem`, `codigo` (`trilha_zona_franca`/`exclusao`/`sem_termos_da_reforma`/`camada2`/`vigencia_proxima`/`alteracao_vigencia_90d`/`vigencia_365d`/`reclassificacao_humana`), `detalhe` NULL (ex.: `combustiveis`, `aliquota`), `regra` (nome da regra + versão), `termo` NULL, `trecho` NULL, `pagina` NULL, `data` NULL. Exibição: `exclusao:combustiveis` |
| `trecho_ia` | sim | `avaliacao_id`, `tipo` (`justificativa`/`tema`/`alteracao`), `valor` NULL (tema ou tipo de alteração), `trecho`, `pagina` NULL. Só trechos validados |
| `descarte_ia` | sim | `ia_chamada_id`, `item_id`, `campo` (`trechos`/`temas`/`alteracoes`), `valor`, `trecho`, `motivo` (`trecho_nao_encontrado`/`tema_inexistente`/`alteracao_resolvida_por_regra`), `criado_em` |
| `sinalizacao` | sim | `avaliacao_id` PK, `regra` (`RN22`/`RN10_90d`), `relevancia_indicada` (`alta`), `data_referencia`, `tipo_data`, `trecho_data`, `pagina` NULL, `motivo_descarte` (ex.: `exclusao:combustiveis`) |
| `decisao_sinalizacao` | sim | `id`, `item_id`, `avaliacao_id`, `data_referencia`, `decisao` (`confirmar_descarte`/`reclassificar`), `nova_avaliacao_id` NULL, `ator`, `justificativa` NOT NULL, `criado_em` |

A entidade estável é o próprio `coleta.item`. Como na `classificacao` da 002, `numero` e `anterior_id` cumprem o padrão do 010 §5.4: concorrência otimista pelo UNIQUE (`numero_base + 1`), visão vigente e auditoria `nova_versao` com `item_id`.

**Visões (contrato de leitura)**

- `relevancia.vigente`: última avaliação por item, com motivos e trechos.
- `relevancia.item_situacao`: `aguardando` (trabalho pendente), `aguardando_diff`, `pendente` (camada 2 falhou sem avaliação válida), `avaliada`.
- `relevancia.descartados`: vigente com `relevancia_final = 'nao_se_aplica'`, mais `baixa` se `descartados_inclui_baixa` (D004-02). Mostra camada, motivo, regra ou trecho, data e `linha_de_base`. Ordem: sinalização pendente primeiro.
- `relevancia.sinalizacao_pendente`:

```sql
CREATE VIEW relevancia.sinalizacao_pendente AS
SELECT s.*, v.item_id
  FROM relevancia.vigente v JOIN relevancia.sinalizacao s ON s.avaliacao_id = v.id
 WHERE NOT EXISTS (SELECT 1 FROM relevancia.decisao_sinalizacao d
                    WHERE d.item_id = v.item_id AND d.data_referencia = s.data_referencia
                      AND d.decisao = 'confirmar_descarte');
```

A reclassificação humana para `nao_se_aplica` vale como confirmação da data vigente: a consolidação não sinaliza uma avaliação humana com a mesma `data_referencia`.

## 6. Contratos com outras features

### 6.1 Eventos publicados (`versao_esquema = 1`, em `painel/nucleo/eventos/esquemas.py`)

| Evento | Categoria | Payload | Consumidor |
| --- | --- | --- | --- |
| `relevancia.avaliada` | conteudo | `item_id`, `avaliacao_id`, `numero`, `papel`, `linha_de_base`, `relevancia_final`, `relevancia_anterior` NULL, `origem`, `gatilho`, `motivos` (códigos), `data_referencia` NULL, `titulo`. Publicado só quando a relevância final ou os motivos mudam | 005 (disparo e repriorização), 009 (`alta` imediato se `anterior ≠ alta` e sem linha de base; `media` no resumo diário; gatilho `reavaliacao_diaria` permite agrupar, D004-13), 008 |
| `relevancia.pendente` | conteudo | `item_id`, `motivo` (`saida_invalida`/`timeout`/`indisponivel`/`erro_interno`), `tentativas`, `titulo`; `chave_agrupamento = relevancia:<item>` | 009 (fiscal, falha de processamento), 008 |
| `fila.periodica_atrasada` (M4) | operacional | `tipo`, `data`, `limite_em` | 009 (equipe ClearAI e fiscal) |

A sinalização de prazo **não publica evento**. Isso é intencional: nenhum consumidor pode transformá-la em alerta (CA004-16).

### 6.2 Serviços, rotas e CLI

```python
def reclassificar(con, ctx: ContextoAcesso | AtorSistema, item_id: UUID, numero_base: int,
                  relevancia: Relevancia, justificativa: str) -> UUID: ...   # nova avaliação 'humano'
def confirmar_descarte(con, ctx, item_id: UUID, avaliacao_id: UUID, justificativa: str) -> None: ...
def reprocessar(con, ator, item_ids: list[UUID] | None, desde: date | None) -> int: ...  # nova avaliação (D004-16)
```

| Rota (base 010) | Permissão |
| --- | --- |
| `GET /relevancia/descartados` (sinalizações no topo, texto e ícone) | `VER` |
| `POST /relevancia/itens/{id}/reclassificar` | `RECLASSIFICAR` |
| `POST /relevancia/itens/{id}/confirmar-descarte` | `RECLASSIFICAR` |

O template usa `ctx.pode(RECLASSIFICAR)` para esconder os botões (CA004-21), sem dispensar a checagem no servidor. A 008 incorpora a aba e o contador de sinalizações pendentes. A CLI `painel relevancia reclassificar|confirmar|reprocessar|listar --ator` serve antes da tela, como na 002.

### 6.3 Contrato com a 003 (Perfil Fiscal)

O perfil vigente precisa expor:
- `temas[]`: `codigo`, `descricao`, `palavras_chave`;
- `exclusoes[]`: `codigo` (ex.: `combustiveis`), `descricao`, `palavras_chave`;
- `trilha_zona_franca.termos[]`.

A spec 003 foi ajustada em 29/10/2026 e o plano 003 (§5.1 e §6, `LeitorPerfil`) entrega exatamente esses campos. O fake do plano 002 (T12) recebe esses campos até o plano 003 fixá-los. Também é usado o `resumo_agregado()` da 003.

### 6.4 Consumo pela 005 e pela 009

- A 005 consome `relevancia.avaliada` e lê `relevancia.vigente` (motivos e trechos entram no prompt do diagnóstico). Ela também reusa `painel.relevancia.datas.data_referencia()`, para que a mesma data valha nas duas features.
- A 009 decide o alerta só pelo evento. A 004 não conhece destinatários.

## 7. Prompts, schemas e configuração

### 7.1 Arquivos

```
src/painel/recursos_ia/prompts/relevancia/v1.txt   # $titulo $tipo $papel $tributos $temas $datas $perfil $exclusoes $resumo_referencia $alteracoes_resolvidas $texto
src/painel/recursos_ia/schemas/relevancia/v1.json  # gerado de painel/relevancia/ia_modelos.py
```

Mesmas regras da 002 (§7.1): versão nova a cada mudança de texto, hash em `ia_artefato` e teste de contrato schema = pydantic. O bloco fixo (instruções + perfil) vem primeiro, para aproveitar o `cache_prompt`. O texto do item vem por último.

Janela de texto (até 2.500 tokens): título, ementa, início do texto e janelas em torno das palavras-chave dos temas, dos termos da reforma e das datas. Para complementares, só título e ementa. Para nova versão de tabela, um resumo do diff renderizado por código: códigos incluídos, removidos e alterados, com descrição. Nesse caso, os trechos são validados contra esse resumo.

### 7.2 Schema `relevancia.v1` (resumo)

```json
{ "type": "object", "additionalProperties": false,
  "required": ["relevancia", "justificativa", "trechos", "temas", "alteracoes"],
  "properties": {
    "relevancia":    { "enum": ["alta", "media", "baixa", "nao_se_aplica"] },
    "justificativa": { "type": "string", "minLength": 10, "maxLength": 600 },
    "trechos":       { "type": "array", "minItems": 1, "maxItems": 4,
                       "items": { "type": "string", "maxLength": 300 } },
    "temas":         { "type": "array", "items": { "type": "object", "additionalProperties": false,
                       "required": ["codigo", "trecho"],
                       "properties": { "codigo": { "enum": ["<temas do perfil>"] },
                                       "trecho": { "type": "string", "maxLength": 300 } } } },
    "alteracoes":    { "type": "array", "items": { "type": "object", "additionalProperties": false,
                       "required": ["tipo", "trecho"],
                       "properties": { "tipo": { "enum": ["aliquota", "base", "credito", "leiaute", "prazo"] },
                                       "trecho": { "type": "string", "maxLength": 300 } } } } } }
```

**Especialização determinística**, com o hash registrado em `ia_chamada`:
- `temas.codigo` usa o enum do perfil vigente;
- quando o diff de NT ou de tabela é não vazio, `leiaute` sai do enum de `alteracoes.tipo`, porque já foi resolvido por regra (CA004-14).

### 7.3 Validação de domínio (`painel.relevancia.camada2`)

| Verificação | Se falhar |
| --- | --- |
| Schema (gramática + pydantic `extra="forbid"`) | `FalhaTemporaria("saida_invalida")` → nova tentativa (M1) |
| **Qualquer** elemento de `trechos` que não esteja literalmente no texto enviado (`contem_trecho`, sobre o texto mascarado, M2) | Saída inteira rejeitada (`saida_invalida`, ADR-42); depois de `max_tentativas`, `relevancia_pendente` + evento (CA004-06) |
| `alteracoes[i].trecho` não literal | Só a alteração é descartada (`descarte_ia`), sem elevação (CA004-17) |
| `temas[i]` fora do perfil ou com trecho não literal | Tema descartado (`descarte_ia`), log WARN |
| `alteracoes` com `leiaute` já resolvido por regra (só sem gramática: `externo`/`fixo`) | Descartada (`alteracao_resolvida_por_regra`) |

### 7.4 Camada 1 (regras, nesta ordem)

O texto analisado é título + ementa + texto extraído normalizado (NFC, sem acento para comparar, palavra inteira). Em complementares, só título e ementa.

| # | Regra | Condição | Resultado |
| --- | --- | --- | --- |
| 1 | `trilha_zona_franca` | `coleta.item.trilha = 'zona_franca'` (fonte da trilha) **ou** algum termo de `trilha_zona_franca.termos` no texto | `alta`; motivo com o termo, ou com `fonte:<codigo>`, e um trecho de ±150 caracteres com a página. A lista de exclusão **nunca** é avaliada depois desta regra (CA004-01, 02) |
| 2 | `exclusao` | Alguma palavra-chave de uma exclusão aparece no **título ou na ementa** (ou nos primeiros 1.000 caracteres, se não houver ementa) — é a definição de "tema principal" (D004-17) — **e** `classificacao.temas ∩ temas do perfil = ∅` **e** nenhuma palavra-chave de tema do perfil aparece no texto | `nao_se_aplica`, motivo `exclusao:<codigo>` (CA004-03, 04) |
| 3 | `sem_termos_da_reforma` | Nenhum termo de `termos_reforma` no texto **e** `tributos = []` **e** nenhum tema do perfil na classificação | `nao_se_aplica`, motivo `sem_termos_da_reforma` |
| 4 | — | Demais casos | Camada 2 |

O CA004-04 depende das palavras-chave: `simples_emissao` (exclusão) não pode casar com "aquisição de optante". Os casos do conjunto de teste cobrem isso.

### 7.5 Consolidação (`painel.relevancia.elevacao`, funções puras)

**Data de referência** (`datas.data_referencia`):
- para `nota_tecnica`, a data de `producao` (D004-09); se ela não existir, a de `vigencia`;
- para os demais tipos, a de `vigencia`;
- havendo várias, a **futura mais próxima**;
- `homologacao` e `prazo` não entram (D004-14).

`dias = data_referencia − hoje (São Paulo)`. Regra de prazo só vale com `0 ≤ dias` (D004-10).

**Alteração estrutural**: alguma entrada válida em `alteracoes`, ou `leiaute` por diff (`qtd_campos + qtd_regras > 0` na NT; `incluídos + removidos + alterados > 0` na tabela).

| Regra | Condição | Indica |
| --- | --- | --- |
| `vigencia_proxima` (RN22) | `0 ≤ dias ≤ limite_30` | `alta` |
| `alteracao_vigencia_90d` (RN10) | estrutural e `0 ≤ dias ≤ limite_90` | `alta` |
| `vigencia_365d` (RN10) | `limite_90 < dias ≤ limite_365` | no mínimo `media` |

1. Base `nao_se_aplica`: a relevância não muda. Se `RN22` ou `RN10_90d` indicariam `alta`, grava-se uma `sinalizacao`. Isso não acontece se a avaliação vigente for humana com a mesma data. `vigencia_365d` nunca sinaliza (CA004-20).
2. Base `baixa`, `media` ou `alta` (inclusive humana): `final = max(base, indicações)`. Cada elevação vira um `motivo`.
3. Monotonicidade (D004-11): a reavaliação diária **não rebaixa** uma relevância final elevada por prazo. Só a pessoa rebaixa.

A **reavaliação diária** pega como candidatos os itens com `data_referencia` futura até `limite_365`, a vigente não humana elevada ou com sinalização, e as sinalizações confirmadas cuja data mudou. Ela reaproveita a camada da vigente e cria versão `origem = sistema`, `gatilho = reavaliacao_diaria`, só se a relevância final, os motivos ou a sinalização mudarem.

### 7.6 Configuração

`config/relevancia.yaml` (versionado; versão + SHA-256 = `regras_versao`):

```yaml
versao: 1
termos_reforma: ["CBS", "IBS", "Imposto Seletivo", "reforma tributária", "LC 214", "Lei Complementar nº 214", "LC 227", "cClassTrib", "Comitê Gestor"]
termos_reforma_sensiveis_a_caixa: ["IS"]       # "IS" só em caixa alta e palavra inteira
limites_dias: { vigencia_proxima: 30, alteracao_estrutural: 90, vigencia_365: 365 }
descartados_inclui_baixa: true                   # D004-02
reavaliacao: { hora_local: "00:30" }
avaliacao_conjunto: { cobertura_minima_alta: 0.95, precisao_minima_relevante: 0.70 }   # D004-01
```

Em `config/ia.yaml`, tarefa `relevancia_camada2`:
- prompt e schema `relevancia` v1;
- `max_tokens_entrada: 2500`, `max_tokens_saida: 400`;
- `timeout_s: 180`, `max_tentativas: 3`, `espera_min: [1, 3]`;
- `prioridade: 30` (complementar 35; linha de base 90 pela regra geral).

### 7.7 Conjunto de teste e script

`tests/conjuntos/relevancia/v1.yaml`: cada caso tem `id`, `descricao`, `papel`, `trilha`, `fonte_codigo`, `titulo`, `ementa`, `texto`, `classificacao` (tipo, tributos, temas, datas), `diff` opcional, `data_avaliacao`, `esperado` (`relevancia_final`, `motivo`, `sinalizacao`) e `resposta_llm` (para gerar o fixo).

| Grupo | Casos |
| --- | --- |
| Zona Franca (fonte da trilha, termo + exclusão, "crédito presumido" isolado, complementar ZFM) | 5 |
| Exclusões (combustíveis, agro, saúde, seguros, emissão Simples, bens minerais) | 6 |
| Fornecedor do Simples (crédito na aquisição) e casos que parecem exclusão mas tocam tema | 3 |
| Temas de interesse pela camada 2 (locação municipal, notas de débito, split payment, cClassTrib, compras públicas, NFS-e, transição) | 8 |
| Prazos (20 dias, 31 dias, 60 dias com crédito, NT com produção em 75 dias, 200 dias `baixa`, data passada) | 6 |
| Sinalização (exclusão + 20 dias, exclusão + 200 dias, sinalização já confirmada) | 3 |
| Limite (NT sem produção, vigência não identificada, tabela com diff, trecho inventado, alteração sem trecho) | 5 |
| **Total** | **36** |

`painel relevancia avaliar-conjunto --conjunto <yaml> --adaptador fixo|local [--limites <yaml>]`:
- roda o mesmo pipeline (camada 1, `ServicoIA`, validação, consolidação) com a `data_avaliacao` de cada caso, contra um banco efêmero (template no CI, banco `painel_avaliacao` na VM);
- imprime precisão e cobertura por classe e no agregado "relevante (alta+media) × não relevante", a matriz de confusão e os erros com o motivo dado pelo filtro;
- código de saída: 0 = ok; 1 = cobertura de `alta` ou precisão de "relevante" abaixo do limite (CA004-12); 2 = erro de execução.

Com `fixo`, o CI mede **regras e contrato**. A qualidade do modelo se mede com `--adaptador local` na VM, fora do CI.

## 8. Decisões técnicas (ADRs curtos)

**ADR-40 Filtro em três passos sobre a fila da 002, com resultado versionado por item.**
- Contexto: O2 exige motivo sempre. A camada 1 é barata, e só a camada 2 precisa da fila `ia`.
- Decisão: `relevancia.avaliar` (geral) para a camada 1 e a consolidação; `relevancia.camada2` (ia) para o LLM e a consolidação. Gravação, motivos e evento numa transação. Tabela `avaliacao` numerada como a `classificacao` da 002.
- Alternativas: tudo numa tarefa da fila `ia` (a camada 1 ocuparia o slot de IA); tabela mutável `relevancia_atual` (viola P7).
- Consequência: um item excluído na camada 1 nunca toca a fila `ia`.

**ADR-41 Camada 1 por termos e temas da 002, com regra e termo gravados.**
- Decisão: termos do perfil e do `relevancia.yaml`, casamento por palavra inteira sobre o texto normalizado e uso de `classificacao.temas` e `tributos` já validados pela 002. "Tema principal" = palavra-chave da exclusão no título ou na ementa (D004-17).
- Alternativas: pedir ao LLM o tema principal (custo e falta de explicabilidade); similaridade semântica (sem índice antes da 007).
- Consequência: a qualidade depende das palavras-chave da 003, e o conjunto de teste mede isso.

**ADR-42 Trecho inventado em `trechos` rejeita a saída inteira; em `temas` e `alteracoes`, só o elemento cai.**
- Contexto: o ADR-17 da 002 descarta o campo. A spec 004 (§5.2, CA004-06) exige rejeição e nova tentativa, porque a justificativa é o produto da camada 2 (O2).
- Decisão: rejeição em `trechos`; descarte por elemento nos campos de apoio (CA004-17).
- Consequência: mais novas tentativas, mitigadas por M1.

**ADR-43 Regras de prazo puras, data de referência única e relevância monotônica.**
- Decisão: funções sem efeito colateral, testadas por tabela. A data de referência fica numa função compartilhada com a 005. Só datas futuras contam (D004-10). A reavaliação não rebaixa (D004-11). Os limites ficam em configuração.
- Alternativa: recalcular o máximo a cada dia, o que rebaixaria itens e geraria realertas na 009.
- Consequência: um item `alta` com data passada continua `alta` até alguém decidir o contrário.

**ADR-44 Sinalização como registro imutável + decisão, sem evento.**
- Decisão: a `sinalizacao` faz parte da avaliação. A decisão fica em `decisao_sinalizacao` e a pendência é derivada pela visão (data igual = não volta, CA004-18).
- Alternativa: elevar a `alta` com bandeira (viola P3 e geraria alerta).
- Consequência: a 009 e a 005 não têm como reagir a uma sinalização.

**ADR-45 NT espera o diff; `leiaute` por diff resolve sem LLM.**
- Contexto: `classificacao.concluida` chega antes de `diff_nt_gerado`. Avaliar duas vezes geraria dois eventos, e a 005 começaria sem o diff (CA005-09).
- Decisão: o consumidor confere se há `diff_nt` pendente para o item e espera `diff_nt_gerado` ou `diff_nt_falhou` (M5). Com diff não vazio, `leiaute` sai do enum do schema.
- Alternativa: avaliar e reavaliar (duplica alertas e diagnóstico).
- Consequência: depende de M5. Sem M5, uma falha do diff deixaria a NT sem avaliação.

**ADR-46 Reavaliação diária como tarefa periódica do `trabalhador`, só com regras.**
- Decisão: M3 + M4. Lê a camada vigente e recalcula só a consolidação. Grava apenas o que mudou.
- Alternativas: cron ou APScheduler (peça nova, P8); agendador do `coletor` (acopla coleta e relevância); `pg_cron` (extensão).
- Consequência: se o `trabalhador` parar, o vigia avisa duas vezes (processo parado e periódica atrasada).

**ADR-47 Novas tentativas com variação controlada (M1) e máscara de identificadores no texto de norma (M2).**
- Decisão: temperatura 0 só na 1ª tentativa; seed e temperatura gravadas. CNPJ/CPF mascarados no texto público; recusa mantida no contexto da ClearIT.
- Alternativa: manter a recusa genérica (um ato público com CNPJ fica pendente para sempre).

**ADR-48 Avaliação do filtro pelo mesmo pipeline, com conjunto YAML versionado.**
- Decisão: o script chama as mesmas funções da produção. As respostas do `fixo` são geradas do campo `resposta_llm` (`painel ia gravar-fixos --tarefa relevancia_camada2 --conjunto ...`). As reclassificações humanas viram casos candidatos (`painel relevancia exportar-casos --desde`), revisados em PR.
- Alternativas: métrica por consulta SQL sobre produção (sem gabarito); aprendizado automático com as reclassificações (fora do escopo).
- Consequência: mudar o prompt exige regravar os fixos (o comando existe para isso).

## 9. Dependências

Nenhuma nova. Usa psycopg, pydantic, PyYAML, httpx (via `ServicoIA`), FastAPI/Jinja2 (010) e a stdlib (`statistics`, `argparse`) para as métricas.

## 10. Estratégia de testes

Base dos planos 001, 002 e 010: banco clonado de template, relógio injetável, adaptador `fixo` e `AdaptadorEspiao`, provedor OIDC falso. **Nenhum teste usa LLM real.**

| CA | Tipo | Como testar |
| --- | --- | --- |
| 01 | unidade + integração | Texto com "Áreas de Livre Comércio" e "combustíveis": `alta`, motivo `trilha_zona_franca`, termo e trecho gravados; a regra de exclusão não é avaliada; 0 chamadas no espião |
| 02 | integração | Item com `trilha = zona_franca` vindo da fonte "Suframa — notas técnicas": `alta`, motivo com `fonte:<codigo>`, 0 chamadas no espião |
| 03 | integração | "Regime específico de combustíveis" sem tema do perfil: `nao_se_aplica`, motivo `exclusao:combustiveis`, 0 chamadas |
| 04 | integração | Emissão por optante do Simples → `exclusao:simples_emissao`; crédito na aquisição de fornecedor do Simples (tema `fornecedores_simples` na classificação) → trabalho `relevancia.camada2` enfileirado |
| 05 | integração | Locação para órgão municipal; o `fixo` devolve `media` com trecho literal: avaliação com justificativa, `trecho_ia` e `ia_chamada_id`; evento `relevancia.avaliada` |
| 06 | integração | O `fixo` devolve trecho inexistente 3 vezes: 3 tentativas `saida_invalida`, temperatura 0 → 0,3 em `ia_chamada.parametros` (M1), `item_situacao = pendente`, evento `relevancia.pendente`, nenhuma avaliação |
| 07 | unidade + integração | `media` com vigência em 20 dias (relógio falso): `alta`, motivo `vigencia_proxima` |
| 08 | integração | `media` com vigência em 31 dias; o relógio avança 1 dia; a periódica (M3) roda: nova avaliação `sistema`/`reavaliacao_diaria` `alta`; uma 2ª execução no mesmo dia não duplica (chave) |
| 09 | integração (web) | Descartados das camadas 1 e 2: o HTML mostra motivo, camada, regra ou trecho e data `dd/mm/aaaa` |
| 10 | integração | `reclassificar` para `media` com justificativa: avaliação nº N+1 `humano`, `anterior_id`, auditoria `nova_versao` com `item_id`; evento `relevancia.avaliada` (a 005 enfileira o pedido; verificado no CA005 correspondente); sem justificativa → recusa em pt-BR; `numero_base` antigo → conflito |
| 11 | integração | Tabelas de referência das fixtures da 003 carregadas: o prompt renderizado tem o resumo agregado e nenhum CNPJ (com ou sem máscara de pontuação) nem razão social; texto de norma com CNPJ sai com `[CNPJ]` (M2) |
| 12 | integração | Conjunto v1 com `fixo`: saída com precisão, cobertura e matriz; caso com resposta gravada errada → cobertura de `alta` abaixo de 0,95 → código de saída 1 |
| 13 | unidade + integração | `media` + `alteracoes=[credito]` com trecho literal + vigência em 60 dias: `alta`, `alteracao_vigencia_90d` |
| 14 | integração | NT nova versão; `concluida` chega com `diff_nt` pendente: nenhuma avaliação; `diff_nt_gerado` (campos alterados, produção em 75 dias): `alta`; o schema enviado ao espião não tem `leiaute` no enum |
| 15 | unidade + integração | `baixa` com vigência em 200 dias: `media`, `vigencia_365d` |
| 16 | integração | Exclusão + vigência em 20 dias: continua `nao_se_aplica`; `sinalizacao` RN22 com data, trecho e motivo do descarte; topo de `descartados`; nenhum evento além de `relevancia.avaliada` com `nao_se_aplica`; nenhum pedido da 005 |
| 17 | unidade + integração | `alteracoes=[aliquota]` com trecho inexistente: `descarte_ia` e nenhuma elevação |
| 18 | integração | `confirmar_descarte` com justificativa: `decisao_sinalizacao` + auditoria; sai de `sinalizacao_pendente`; a reavaliação do dia seguinte não volta a sinalizar; nova classificação com data diferente → sinaliza de novo |
| 19 | integração | Reclassificar para `alta` a partir da sinalização: decisão `reclassificar` com `nova_avaliacao_id`; evento `relevancia.avaliada` com `alta` e `anterior = nao_se_aplica` |
| 20 | unidade | `nao_se_aplica` + 200 dias: sem sinalização |
| 21 | integração (web) | Sessão `leitura`: vê as sinalizações, sem botões; `POST` direto → 403 + auditoria `acesso_negado` |

Testes de base (sem CA):
- imutabilidade das tabelas novas;
- tabela de casos das regras de prazo (limites 0, 30, 31, 90, 91, 365, 366 e data passada);
- teste de contrato schema = pydantic;
- `diff_nt_falhou` libera a avaliação sem `leiaute` (M5);
- `fila.periodica_atrasada` com relógio falso (M4);
- a camada 2 é reaproveitada quando só a data muda (0 chamadas).

## 11. Ordem de implementação

Um commit por tarefa (`004-Tnn: ...`), em pt-BR, com teste junto. Nada começa antes da aprovação da spec 004 e deste plano. Pré-requisitos: tarefas T00 a T06, T08, T12 e T13 do plano 002, e T00 a T06 do plano 010.

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T00 | `NNNN_relevancia.sql` (tabelas e visões da §5) + teste de catálogo | base | 002 T08 |
| T01 | M1 e M2 no `ServicoIA` e na `GuardaPrivacidade` | 06, 11 (base) | 002 T05 |
| T02 | M3 (periódicas no consumidor) e M4 (vigia) | 08 (base) | 002 T03 |
| T03 | M5 na 002 (`diff_nt_falhou`) | 14 (base) | 002 T16 |
| T04 | `config/relevancia.yaml`, contrato do perfil (§6.3) no fake, `datas.data_referencia` | base | D004-09, D004-14 (suposições) |
| T05 | Camada 1 + consumidor `relevancia` + `relevancia.avaliar` + evento `avaliada` | 01, 02, 03, 04 | D004-03, D004-17 (suposições) |
| T06 | Camada 2: prompt e schema v1, especialização, validação, `descarte_ia`, `pendente` | 05, 06, 11, 17 | T01 |
| T07 | Consolidação: elevação, sinalização, monotonicidade | 07, 13, 15, 16, 20 | D004-10, D004-11, D004-12 |
| T08 | Espera do diff e `leiaute` por diff de NT e tabela | 14 | T03 |
| T09 | Reavaliação diária (periódica) | 08 | T02, T07 |
| T10 | Serviços `reclassificar`, `confirmar_descarte`, `reprocessar` + CLI + auditoria | 10, 18, 19 | 010 T05/T06 |
| T11 | Tela "Descartados" (rotas, template, permissões) | 09, 21 | 010 T04 |
| T12 | Conjunto fictício v1 (36 casos), `ia gravar-fixos`, `avaliar-conjunto`, `exportar-casos` | 12 | D004-01 (limites padrão) |
| T13 | Suíte `llm_real` do conjunto na VM (fora do CI) e registro do resultado | qualidade | 002 T18; D004-06 |

Ordem: T00 a T05 primeiro (destravam o evento que a 005 consome); depois T06 a T09; T10 a T12 em paralelo; T13 quando houver a VM.

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| R1 Regra de 365 dias + CBS em 01/01/2027: quase todo `baixa` vira `media` | A classe `baixa` some; diagnóstico para quase tudo; fila `ia` e SLA da 005 | D004-12; limite em configuração; métrica de elevações por regra no conjunto e em produção |
| R2 Elevação em massa em 02/12/2026 (vigência de 01/01/2027 a 30 dias) | Avalanche de alertas imediatos | Gatilho `reavaliacao_diaria` no evento para a 009 agrupar (D004-13) |
| R3 Palavras-chave do perfil fracas (Simples emissão × fornecedor) | Exclusão errada ou camada 2 em excesso | Casos dedicados no conjunto; métricas por regra; perfil editável (003) |
| R4 "Crédito presumido" e "revenda presencial" isolados | Falso positivo `alta` (D004-03) | Medição no conjunto; mover para termos condicionais é só configuração |
| R5 Qualidade da camada 2 com o modelo de 8B | Precisão baixa | Validação rígida de trecho; script na VM (T13); conjunto real (D004-06) |
| R6 Fixos quebram a cada versão de prompt | CI vermelho | `ia gravar-fixos` a partir do YAML |
| R7 Sinalizações da linha de base enchem a aba | Ruído | A visão expõe `linha_de_base`; a 008 agrupa e recolhe, como na D002-10 |
| R8 Mesma semana da 005 (09 a 13/11) | Atraso | T00 a T05 primeiro; T11 e T12 podem escorregar sem bloquear a 005 |

Custo de CPU, com as hipóteses do plano 002 §12 (a medir na T18):

| Trabalho | Entrada / saída | 8B | 4B |
| --- | --- | --- | --- |
| Camada 1 e consolidação | — | < 1 s | < 1 s |
| Camada 2, oficial | cerca de 2.500 (cerca de 1.000 em cache) / 250 tokens | 40–65 s | 20–35 s |
| Camada 2, complementar | cerca de 600 / 150 tokens | 15–30 s | 8–15 s |
| Reavaliação diária (milhares de itens) | — | < 2 min (fila `geral`) | — |

## 13. Suposições e dúvidas

| ID | Situação | Suposição do plano | Se a resposta for outra |
| --- | --- | --- | --- |
| D004-01 | aberta | Limites do script: cobertura de `alta` ≥ 0,95 e precisão de "relevante" ≥ 0,70 (sugestão da spec), em configuração | Só configuração |
| D004-02 | aberta | `baixa` também aparece na aba "Descartados" (`descartados_inclui_baixa: true`) | Uma linha de configuração; a 008 mostra `baixa` no feed |
| D004-03 | aberta | Lista da spec como está: "crédito presumido" e "revenda presencial" disparam a trilha sozinhos | Lista de termos condicionais (exige ZFM/ALC/Amazônia Ocidental no texto): configuração + regra pequena |
| D004-04 | aberta (a spec §5.3 já diz "da data da avaliação") | Conta a partir da data da avaliação (São Paulo) | Da publicação: `data_avaliacao` → `publicado_em` em `datas`; a reavaliação diária perde o sentido para a RN22 |
| D004-05 | aberta | Complementar ZFM = `alta` como sinal, sem diagnóstico | Outra relevância: exceção na regra 1 por `papel` |
| D004-06 | aberta | Conjunto fictício até a entrega do real | Novo arquivo `v2.yaml`; nada no código |
| D004-09 | aberta | NT usa `producao`; sem produção, `vigencia` | Usar vigência: uma linha em `datas.data_referencia` (afeta a 005) |
| **D004-10** | **nova** (registrada na spec) | Regras de prazo só para datas futuras (`0 ≤ dias`) | Datas passadas contam: todo item vigente vira `alta` (inclusive a linha de base) |
| **D004-11** | **nova** (registrada na spec) | Relevância elevada por prazo não é rebaixada automaticamente quando a data passa | Rebaixar: a reavaliação recalcula o máximo; a 009 precisa ignorar quedas |
| **D004-12** | **nova** (registrada na spec) | Regra de 365 dias sem exigir alteração estrutural (texto da spec) | Exigir estrutural: uma condição a mais em `elevacao`; reduz o volume da 005 |
| **D004-13** | **nova** (registrada na spec) | Elevações da reavaliação diária saem como eventos individuais com `gatilho = reavaliacao_diaria`; o agrupamento é decisão da 009 | Alerta individual imediato: nada muda na 004 |
| **D004-14** | **nova** (registrada na spec) | Datas consideradas: vigência (produção para NT), a futura mais próxima; `homologacao` e `prazo` (D002-14) não contam | Incluir `prazo`: uma linha em `datas`; mais elevações |
| **D004-15** | **nova** (registrada na spec) | Complementares que passam da camada 1 vão à camada 2 só com título e ementa (prioridade 35) | Só regra (`baixa` fixa): sem custo de LLM; complementar só fica `alta` pela trilha ZFM |
| **D004-16** | **nova** (registrada na spec) | Nova versão do Perfil Fiscal não reavalia itens antigos; `painel relevancia reprocessar` sob demanda (como a D002-11) | Reavaliação automática: periódica disparada por `perfil.nova_versao`, com custo de LLM |
| **D004-17** | **nova** (registrada na spec) | "Tema principal" da exclusão = palavra-chave no título ou na ementa | Outra definição (ex.: frequência no texto): só a regra 2 muda |
| — | suposição | Item com extração ou classificação pendente (002) não é avaliado; a 002 já alerta o fiscal | Avaliar pela trilha ZFM só pela fonte: regra 1 sem texto |
| — | suposição | Antes da tela (T11), reclassificação e confirmação pela CLI com `--ator` | — |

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
| D004-01 | Cobertura ≥ 85 %, precisão ≥ 60 % | `avaliacao_conjunto: {0.85, 0.60}` (o plano tinha 0,95/0,70). Corrigir o texto da spec ("adotar a sugestão" com números diferentes) |
| D004-02 | `baixa` recolhida | `/feed` com bloco recolhido; `/relevancia/descartados` só com `nao_se_aplica`. Ajustar a spec §5.4 |
| D004-03 | Termos condicionais só valem com termo territorial ou fonte da Zona Franca | `termos_zf_condicionais` em `config/relevancia.yaml`; sozinhos, viram reforço. Ajustar a spec §5.1 |
| D004-05 | Notícia da Zona Franca = `alta` + "sinal: buscar ato oficial" | Marca na visão; a ligação com o ato reusa o vínculo da coleta |
| D004-06 | Conjunto real do fiscal | `PRESUMIDO(fis-d004-06)`; fora da demo |
| D004-11 | Rebaixamento manual; marca "prazo vencido" | Marca calculada na visão |
| D004-12 | De 31 a 365 dias, só sobe com alteração estrutural | `exigir_estrutural_365: true # PRESUMIDO(fis-d004-12)`; atua de 91 a 365 dias. **Reescrever o CA004-15** e a T07 |
| D004-13 | Sugestão da IA é recomendação | Nova tarefa `relevancia.sugestao` + tabela `sugestao_ia`; teste "o feed não muda" |
| D004-15 | Notícia vai à camada 2 com título e ementa | Não existe ementa: notícia só com título (+ resumo do RSS); ato oficial com os 1.000 primeiros caracteres |
| D004-17 | Tema principal no título ou na ementa | Salvaguarda: termo da Zona Franca anula a exclusão; código `emissao_simples_mei` |

### Contradições com o código

- M1, M2 e M5 já existem: a T01 e a T03 saem. M3 (periódicas) não existe: versão mínima.
- Serviço `perfil_vigente` (PerfilVigente completo) no trabalhador.
- Payload de `relevancia.avaliada` = união dos planos 004 e 009 (`motivo_principal`, `motivos`, `natureza`,
  `titulo`, `gatilho`). `relevancia.pendente` com `desde` (pedido da 008).
- Aba "Mercado (complementar)" no feed (008). Detalhe do item em `/itens/<id>` (009).
- Migração da demo: `0015_relevancia.sql`. Rotas em `painel/web/rotas/feed.py` (padrão da 010, fase A).

### Na demo

- Camada 1 por regras, camada 2 e Sugestão da IA pelo adaptador `fixo`, regras de prazo, trilha Zona Franca e
  reavaliação diária (`painel relevancia reavaliar`), com a lógica real.
- Telas: `/feed` (abas Governo e Mercado), `/itens/<id>`, `/relevancia/descartados` com sinalização RN22.

### Cortes da demo

- `avaliar-conjunto`, `reprocessar` (D004-16), `exportar-casos`, M4, CLI `listar`/`confirmar`, suíte com LLM real (T13).
- Sugestão da IA gerada pela semente; reavaliação só manual (sem agenda); caso "pendente" fora.

### Presumidos desta feature

`fis-d004-06` (conjunto de avaliação) e `fis-d004-12` (regra dos 365 dias, com selo no feed).

## Adendo (20/12/2026) — trilha com termo, prompt v2 e manchete da IA

Decisões do usuário com dados reais da homologação (spec D004-18 a D004-20). Presumidos novos:
`fis-d004-trilha-com-termo`, `fis-d004-prompt-relevancia-v2` e `fis-d004-manchete-ia`.

- **Camada 1** (§7.4): nova regra 0 `lei_da_reforma` (fonte em `fontes_lei_da_reforma` → `alta`). Na regra 1, item
  de fonte da trilha precisa de termo da trilha, condicional ou da reforma no tema principal (os mesmos
  `tema_principal_caracteres` da exclusão), sem contar `termos_institucionais_trilha`; sem termo, pula a regra 1
  por termo e segue para 2 a 4. Salvaguarda da exclusão: em fonte da trilha, qualquer termo da trilha no tema
  principal (inclusive o nome do órgão). `config/relevancia.yaml` v2.
- **Camada 2** (§7.1 a §7.3): prompt e schema `relevancia` v2 (`SaidaRelevanciaV2`: `trechos`, `justificativa`,
  `relevancia`, `manchete`, `impacto`, `temas`, `alteracoes`). O modelo pydantic segue a versão configurada
  (`camada2.MODELOS`). `manchete`/`impacto` validados por `manchete.validar` (números no título ou nos trechos
  citados, `nucleo.texto.numeros_ausentes`; manchete até 110 caracteres); campo inválido vira null, sem nova
  tentativa nem rejeição da avaliação.
- **Manchete de itens da camada 1**: tarefa de IA `relevancia_manchete` (prompt e schema v1, `SaidaManchete`),
  trabalho `relevancia_manchete.gerar` na fila `ia` (prioridade 70; fora de `relevancia.%` para não marcar "em
  avaliação"), um por (item, classificação), enfileirado quando a camada 1 grava `alta`/`media`. Trecho fora do
  texto → os dois campos caem. Itens antigos: `painel relevancia manchetes [--limite N]`.
- **Dados** (migração `0034_relevancia_manchete.sql`): tabela imutável `relevancia.manchete_ia` (item, avaliação,
  classificação, origem `camada2`|`lote`, campos, motivo de descarte, versões); `lei_da_reforma` aceito em
  `relevancia.motivo.codigo`. A leitura (`consultas._complementos`) pega a manchete mais recente da classificação
  da avaliação vigente.
- **API**: `ItemFeed.manchete`, `ItemFeed.impacto` e `ItemFeed.manchete_origem` (`"IA"`), opcionais.

## Adendo (21/12/2026) — texto próprio da manchete e prompt v2

- **Texto** (`manchete.texto_para_manchete`): título à parte; ementa primeiro (se não estiver já no início do
  texto); texto extraído sem linhas de sumário (pontilhado + número de página, inclusive a entrada quebrada em duas
  linhas), linhas só de pontilhado, números de página e linhas repetidas de 20 caracteres ou mais. Limite
  `manchete.max_caracteres` (`config/relevancia.yaml`, 6000) e `limite_texto` (no máximo 2 caracteres por token de
  `max_tokens_entrada`, que subiu para 4500). Sem heurística por fonte. A camada 2 segue com
  `camada2_caracteres_texto` (1000).
- **IA**: prompt e schema `relevancia_manchete` v2 em `config/ia.yaml` (v1 intactos, com SHA no teste).
- **Regeração**: `tem_manchete(..., versao_prompt=N)` ignora registro `lote` sem manchete (null ou texto "null") de
  prompt < N; `enfileirar_manchetes_pendentes(refazer_vazias=True)` usa a versão vigente e põe `versao_prompt` no
  payload (a tarefa confere de novo antes de chamar o LLM e antes de gravar). Item com trabalho pendente fica de
  fora. Comando: `painel relevancia manchetes --refazer-vazias [--limite N]`.
