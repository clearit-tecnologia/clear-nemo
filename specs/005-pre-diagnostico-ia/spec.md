# Spec 005 — Pré-diagnóstico da IA

Status: **rascunho (CHECKPOINT 1)** · Requisitos: RF29, RF30, RF32, RF26, RN11, RN12, RN13, RN14, RN16, RN19, DIA-01, DIA-02 · Semana: 09/11 a 13/11

## 1. Objetivo

Para cada mudança normativa oficial de relevância `media` ou `alta`, gerar com IA, em até 1 hora
após a captura, um **pré-diagnóstico** estruturado — efeito, como afeta, o que fazer, como
contornar, prioridade, fundamento e briefing para o fornecedor do ERP/emissor — **sem calcular
tributo e sem valores em R$**, sempre fundamentado em trecho de fonte oficial e sujeito à revisão
do fiscal (spec 006).

## 2. Usuários

- **Administradoras**: revisam, aprovam, ajustam ou descartam (spec 006).
- **Fornecedor externo do ERP/emissor**: recebe o briefing (enviado pelo fiscal, fora do sistema).

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| RF29 | Pré-diagnóstico estruturado para itens `media` e `alta` em até 1 h após a captura. |
| RF30 | Fundamento com fonte e trecho obrigatório em todo diagnóstico (§5.4). |
| RN13 | Diagnóstico sem fundamento é descartado automaticamente (§5.4). |
| RF32 | Ações sugeridas com prazo contado da vigência e área sugerida (insumo da spec 006). |
| RF26 | Briefing ao fornecedor do ERP/emissor: campos e regras alterados e prazo. O documento pede prazo de homologação **e** de produção. |
| RN11 | Critérios do efeito (positivo, negativo, misto, neutro), em versão qualitativa, sem R$ (§5.8). |
| RN12 | Efeito `a_avaliar` quando não há base para dizer o sentido do impacto (§5.8). |
| RN14 | Confiança abaixo de 0,6 destaca o diagnóstico na revisão (§5.4). O critério de R$ 100 mil não se aplica ao MVP. |
| RN16 | Contorno com aditivo contratual, revisão de preço em contrato público, estrutura societária ou litígio vai obrigatoriamente ao jurídico (§5.9). |
| RN19 | Nova versão de NT com data de produção gera ação com prazo 15 dias antes dessa data (§5.7). Como o sistema fiscal é externo e a TI interna não atua nele (ata de 27/10/2026), a ação é acompanhar a adequação com o fornecedor do sistema. |
| DIA-01 | Fonte complementar não gera diagnóstico; só dispara a busca do ato oficial (Princípio 1). |
| DIA-02 | Prioridade por matriz urgência × esforço. Pedida pelo Fiscal na ata de 27/10/2026, ligada ao RF07: ordenar as ações por vigência e esforço, indicando por onde começar. |

Referência: `referencia/requisitos-v1.0.md` (documento de requisitos v1.0). Escopo e prioridade seguem o acordado com o cliente (ver `validacao-requisitos.md`, seção 0). IDs com prefixo local (ex.: `FLT-01`) não existem no documento e são escopo acordado.

## 4. Histórias de usuário

- **H1** Como fiscal, quero um rascunho de análise pronto para cada mudança relevante, para revisar em vez de começar do zero.
- **H2** Como fiscal, quero que toda afirmação venha com o trecho da norma, para conferir rápido.
- **H3** Como fiscal, quero ações sugeridas com prazo contado da vigência e prioridade justificada.
- **H4** Como fiscal, quero um texto pronto para mandar ao fornecedor do ERP/emissor dizendo o que mudou, quais campos e o prazo.
- **H5** Como fiscal, quero saber quando a IA está insegura ou quando o caso precisa do jurídico.

## 5. Requisitos funcionais detalhados

### 5.1 Disparo
- Itens **oficiais** com relevância final `media` ou `alta` entram na fila de diagnóstico.
- Prioridade na fila: `alta` antes de `media`; dentro da mesma classe, por vigência mais próxima.
- **SLA**: diagnóstico disponível (ou falha alertada) em até **1 hora após a captura**. Ver D005-01
  sobre a viabilidade em CPU.
- Itens **complementares** nunca geram diagnóstico (RN13): geram uma tarefa "buscar ato oficial"
  visível no painel, vinculada à manchete.
- Itens oficiais passam a ser vinculados quando o ato correspondente é coletado.

### 5.2 Entradas da IA
- Texto do item (e da versão anterior + diff, quando for nova versão de NT).
- Classificação (002) e avaliação de relevância (004).
- Perfil Fiscal vigente e Mapa de Benefícios.
- **Resumo agregado** das tabelas de referência — nunca listas (Princípio 4).
- Itens relacionados já coletados, apenas de fontes oficiais: no MVP, por vínculo, versão anterior
  da NT ou norma citada; a busca semântica entra quando o índice da spec 007 existir (plano 005,
  ADR-56).

### 5.3 Saída (schema versionado)
| Campo | Conteúdo |
| --- | --- |
| `efeito` | `positivo` \| `negativo` \| `neutro` \| `misto` \| `a_avaliar` (critérios em §5.8) |
| `pendencias_avaliacao` | lista de textos dizendo o que falta para avaliar; obrigatória quando `efeito = a_avaliar`, vazia nos demais casos |
| `como_afeta` | texto explicando o impacto qualitativo nas operações da ClearIT |
| `o_que_fazer` | lista de `{acao, prazo_sugerido_dias_da_vigencia, prazo_sugerido_data, area_sugerida, esforco, justificativa_esforco}`; o esforço e sua justificativa são definidos para cada ação (D006-10) |
| `como_contornar` | lista de `{alternativa, riscos, envolve[]}` com alternativas **lícitas**; `envolve` usa `aditivo_contratual` \| `revisao_preco_contrato_publico` \| `licitacao` \| `contrato` \| `estrutura_societaria` \| `litigio` (§5.9); pode ser vazia |
| `prioridade` | `{nivel: alta\|media\|baixa, urgencia, esforco, justificativa}` |
| `fundamento` | lista (≥ 1) de `{fonte, item_id, versao, trecho}` |
| `confianca` | número de 0 a 1 |
| `requer_juridico` | booleano **calculado por código** (§5.9); a IA só pode sugerir `true`, com justificativa |
| `briefing_fornecedor_sistema` | `{o_que_mudou, campos_afetados[], prazo}` ou `null` se não houver efeito em sistema |
| `beneficios_afetados` | lista de `{beneficio_id, status_sugerido, trecho}` (sugestão; spec 003) |

Metadados gravados com cada diagnóstico: versões de prompt, schema, modelo, Perfil Fiscal e Mapa;
adaptador usado (`local` ou `externo`); duração; tentativas.

### 5.4 Regras de validação (descartar automaticamente)
- JSON inválido ou fora do schema → nova tentativa → falha persistente = alerta.
- `fundamento` vazio → **descartado**.
- Trecho de fundamento que não aparece literalmente no item citado → trecho removido; se não
  restar fundamento, diagnóstico descartado.
- Fundamento citando fonte `complementar` → descartado.
- Qualquer **valor monetário (R$), alíquota calculada ou base de cálculo** gerada pela IA →
  descartado (Princípio 2). Percentuais/alíquotas **citados literalmente** no trecho da norma são
  permitidos apenas dentro de `fundamento.trecho`.
- `prazo_sugerido_data` deve ser coerente com a vigência (vigência + dias); se a vigência for
  "não identificada", prazos ficam relativos e o diagnóstico é marcado `vigencia_pendente`.
- `confianca` < 0,6 (parametrizável, RN14) → diagnóstico marcado `baixa_confianca` e destacado na
  revisão (spec 006). Não é descartado e não vai ao jurídico só por isso.
- `efeito = a_avaliar` com `pendencias_avaliacao` vazia → saída rejeitada (nova tentativa).

### 5.5 Prioridade
- `urgencia` deriva da proximidade da vigência/prazo; cada ação em `o_que_fazer` recebe uma
  estimativa qualitativa de esforço (`baixo`/`medio`/`alto`) e justificativa própria (D006-10).
  O campo agregado `prioridade.esforco` é calculado por código como o maior esforço entre as ações,
  para resumir o diagnóstico. `nivel` combina urgência e esforço agregado pela matriz configurável.
  A IA propõe; a matriz é aplicada por código para ser explicável.

### 5.6 Adaptadores de LLM
- Interface única; adaptador `local` (padrão) ou `externo` (por variável de ambiente).
- Com adaptador externo: texto anonimizado (sem dados de clientes/fornecedores, que já não entram
  pelo Princípio 4) e configuração de retenção zero.

### 5.7 Ação de adequação do sistema fiscal para nova versão de nota técnica (RN19)
- Quando o item é nova versão de NT com data de `producao` identificada (spec 002), o diagnóstico
  recebe **por código, não pela IA**, a ação "Confirmar com o fornecedor do sistema fiscal a
  adequação à <NT> <versão>" em `o_que_fazer`, com `area_sugerida = fornecedor_sistema`, o
  briefing do §5.3 anexado, `prazo_sugerido_data` = data de produção − 15 dias (parametrizável) e
  origem `regra_rn19`.
- A ação é incluída mesmo que a IA tenha sugerido algo parecido; a administradora remove a
  duplicidade ao gerar as ações (spec 006).
- Se faltarem menos de 15 dias para a produção, o prazo é a data de geração do diagnóstico e a
  ação é destacada como "prazo já esgotado pela RN19" na revisão.
- Sem data de produção identificada, a regra não se aplica; o item segue a fila de vigência não
  identificada (spec 002).
- A ação só vira ação de fato após aprovação do fiscal (spec 006, RN15). O responsável segue D006-01.

### 5.8 Efeito (RN11, RN12)
- Critérios qualitativos, sem valores (Princípio 2):
  - `positivo`: reduz carga ou aumenta crédito líquido da ClearIT;
  - `negativo`: aumenta carga, reduz crédito ou cria exposição a multa;
  - `misto`: componentes nos dois sentidos (ex.: regra de compras governamentais);
  - `neutro`: não altera carga, crédito nem exposição (ex.: ajuste dos totais no rodapé da nota).
    O corte de R$ 1 mil da RN11 não se aplica ao MVP;
  - `a_avaliar`: não há base para dizer o sentido (ex.: a norma depende de regulamentação futura,
    ou o efeito depende de dado da ClearIT que o sistema não tem).
- Com `a_avaliar`, `pendencias_avaliacao` diz o que falta (ex.: "aguarda resolução do CGIBS sobre
  o tema"). O diagnóstico pode trazer ações de acompanhamento normalmente.
- Quando a informação faltante chegar, a administradora pode pedir novo diagnóstico do item
  (spec 006); o anterior fica no histórico.

### 5.9 Encaminhamento ao jurídico (RN14, RN16)
- A IA classifica cada contorno no campo `envolve` (pode ser vazio).
- `requer_juridico` é **calculado por código**: `true` se algum contorno envolve
  `aditivo_contratual`, `revisao_preco_contrato_publico` (Lei 14.133/2021, art. 134),
  `estrutura_societaria` ou `litigio` (RN16 e seção 7 do documento de requisitos).
- **Verificação de reforço por termos** (lista editável): se o texto de um contorno citar, por
  exemplo, "aditivo", "reequilíbrio", "revisão de preço", "cisão", "incorporação", "ação judicial"
  ou "mandado de segurança" sem a categoria correspondente, o sistema marca `requer_juridico = true`
  e registra a divergência com o termo encontrado.
- A IA pode sugerir `requer_juridico = true` em outros casos, com justificativa; nunca consegue
  desmarcar o que a regra marcou.
- Contornos com `contrato` ou `licitacao`, sem as categorias acima, não vão obrigatoriamente ao
  jurídico, mas recebem destaque na revisão (RN14).
- O efeito na revisão e nas ações está na spec 006 §5.5.

## 6. Critérios de aceite

**CA005-01 — Diagnóstico gerado** (RF29)
Dado um item oficial `alta` capturado às 10h00,
Quando a fila processar,
Então até 11h00 existe um diagnóstico válido no schema, com status `aguardando_revisao`.

**CA005-02 — Relevância baixa** (RF29)
Dado um item `baixa` ou `nao_se_aplica`,
Quando o pipeline rodar,
Então nenhum diagnóstico é gerado.

**CA005-03 — Complementar** (DIA-01)
Dado uma manchete complementar `alta`,
Quando o pipeline rodar,
Então nenhum diagnóstico é gerado e aparece a tarefa "buscar ato oficial" vinculada.

**CA005-04 — Sem fundamento** (RF30, RN13, Princípio 2)
Dado uma saída da IA com `fundamento` vazio,
Quando for validada,
Então é descartada, registrada em log e não aparece para revisão.

**CA005-05 — Trecho inexistente** (RF30, RN13, Princípio 2)
Dado uma saída cujo único trecho de fundamento não existe no texto do item,
Quando for validada,
Então é descartada.

**CA005-06 — Valor em R$** (Princípio 2)
Dado uma saída que contém "impacto estimado de R$ 120 mil" em `como_afeta`,
Quando for validada,
Então é descartada por conter cálculo/valor monetário.

**CA005-07 — Prazo da vigência** (RF32)
Dado vigência em 01/01/2027 e ação com `prazo_sugerido_dias_da_vigencia = -30`,
Quando for validada,
Então `prazo_sugerido_data` é 02/12/2026.

**CA005-08 — Prioridade explicável** (DIA-02)
Dado urgência alta e esforço alto,
Quando a matriz for aplicada,
Então o nível resultante é o definido na matriz configurada e a justificativa é exibida.

**CA005-09 — Briefing** (RF26)
Dado uma nova versão de NT com campos de cClassTrib alterados,
Quando o diagnóstico for gerado,
Então `briefing_fornecedor_sistema` lista os campos afetados (vindos do diff da 002) e o prazo, em texto pronto para envio.

**CA005-10 — Sem efeito em sistema** (RF26)
Dado uma mudança que não afeta ERP/emissor,
Quando o diagnóstico for gerado,
Então `briefing_fornecedor_sistema` é `null`.

**CA005-11 — Privacidade** (Princípio 4)
Dado tabelas de referência carregadas,
Quando o prompt for montado,
Então um teste garante que nenhum CNPJ ou razão social das tabelas está presente.

**CA005-12 — Timeout e nova tentativa** (Princípio 6)
Dado um LLM que não responde no tempo limite,
Quando a fila processar,
Então há nova tentativa até o limite e, se persistir, alerta "diagnóstico falhou" ao fiscal.

**CA005-13 — SLA estourado** (Princípio 5)
Dado um item que completa 1 hora sem diagnóstico,
Quando o monitor do SLA rodar,
Então gera alerta de atraso.

**CA005-14 — Sugestão de benefício** (RF29, Princípio 3)
Dado um diagnóstico com `beneficios_afetados` não vazio,
Quando for gerado,
Então a sugestão aparece pendente no Mapa (spec 003) sem alterar o status.

**CA005-15 — Contrato do schema**
Dado o schema do diagnóstico versionado,
Quando os testes de contrato rodarem,
Então exemplos válidos passam e exemplos inválidos (sem fundamento, com R$, campos faltando) falham.

**CA005-16 — Ação de adequação pela RN19** (RN19)
Dado uma nova versão de NT com produção em 01/02/2027,
Quando o diagnóstico for gerado,
Então `o_que_fazer` contém a ação com `area_sugerida = fornecedor_sistema`, o briefing anexado, prazo 17/01/2027 e origem `regra_rn19`, independentemente da saída da IA.

**CA005-17 — Prazo da RN19 já esgotado** (RN19)
Dado uma nova versão de NT com produção em 10 dias,
Quando o diagnóstico for gerado,
Então a ação de adequação tem prazo igual à data de geração e aparece destacada na revisão.

**CA005-18 — Efeito a avaliar** (RN12)
Dado uma norma que remete a regulamentação posterior do CGIBS,
Quando o diagnóstico for gerado com `efeito = a_avaliar` e `pendencias_avaliacao` preenchida,
Então ele é válido e aparece como "A avaliar", com as pendências.

**CA005-19 — A avaliar sem pendência** (RN12)
Dado uma saída com `efeito = a_avaliar` e `pendencias_avaliacao` vazia,
Quando for validada,
Então é rejeitada e há nova tentativa.

**CA005-20 — Jurídico pela regra** (RN16)
Dado um contorno com `envolve = [revisao_preco_contrato_publico]` e a IA com `requer_juridico = false`,
Quando o diagnóstico for validado,
Então `requer_juridico` é `true`, com origem `regra`.

**CA005-21 — Jurídico pelo termo** (RN16)
Dado um contorno com o texto "propor aditivo de reequilíbrio ao contrato" e `envolve` vazio,
Quando o diagnóstico for validado,
Então `requer_juridico` é `true` e a divergência é registrada com o termo "aditivo".

**CA005-22 — Baixa confiança** (RN14)
Dado um diagnóstico com `confianca = 0,45` e sem contorno que exija jurídico,
Quando for validado,
Então é marcado `baixa_confianca`, aparece destacado na revisão, não é descartado e `requer_juridico` continua `false`.

## 7. Fora do escopo

- Impacto em R$ e Calculadora de Tributos (RF15–RF22, RN02).
- Envio automático do briefing ao fornecedor.
- Validação de XML de notas.

## 8. Dúvidas em aberto

- **D005-01** `✅ Resolvida (09/12/2026)` O SLA de 1 hora em CPU com modelo 7–8B pode estourar em dias de muitos itens (ex.: DOU com várias matérias + nova NT longa). Se a fila acumular, o que vale: aceitar o atraso com alerta, ou usar o adaptador externo como contingência (se autorizado)?

  **Resolução:** por padrão, aceitar o atraso com alerta, reduzindo o impacto pela ordem da fila:
  - **Prioridade na fila:** primeiro itens `alta` da trilha Zona Franca, depois notas técnicas com data de produção, depois os demais `alta` e por fim os `media`.
  - **Alerta antecipado:** quando a estimativa da fila indicar que algum item vai passar de 1 h, o sistema avisa a equipe ClearAI (D009-07) e mostra o atraso no cartão de pendências (D008-07).
  - **Contingência externa:** só pode ser usada se a D005-02 for autorizada e, ainda assim, apenas por acionamento manual de uma administradora, nunca automático.

- **D005-02** `[PRECISA ESCLARECER — DECISÃO DA CLEARIT]` O uso de provedor externo (Anthropic) está autorizado pela ClearIT? Há contrato de retenção zero vigente? — *Documento v1.0 prevê "API corporativa com retenção zero" (RNF11); o acordado para o MVP é adaptador local por padrão.*

  **Proposta de encaminhamento:** a decisão cabe à diretoria, com parecer do jurídico e de segurança da informação, porque o diagnóstico envia ao provedor o texto da norma **e** dados do Perfil Fiscal da empresa. Até haver autorização formal e acordo de retenção zero assinado:
  - o adaptador externo fica implementado, mas desligado por configuração;
  - quando ligado, o envio passa pelo mesmo mascaramento de CPF e CNPJ da D007-08.

- **D005-03** `✅ Resolvida (09/12/2026)` Matriz urgência × esforço: quais os cortes (ex.: vigência ≤ 30 dias = urgência alta)?

  **Resolução:**
  | Urgência | Corte (dias até a vigência; produção, no caso de NT) |
  |---|---|
  | Alta | até 30 dias (alinhado à RN22) |
  | Média | de 31 a 90 dias (alinhado à faixa da D004-08) |
  | Baixa | mais de 90 dias ou sem data |

  | Esforço | Critério |
  |---|---|
  | Baixo | ajuste de cadastro ou parametrização, feito pelo próprio time fiscal em até 1 dia |
  | Médio | depende de outra área ou do fornecedor do sistema fiscal, com até 2 semanas de trabalho |
  | Alto | mudança estrutural: contratos, formação de preço, processos ou mais de 2 semanas |

  Ordem de ataque: urgência alta primeiro; dentro da mesma urgência, menor esforço primeiro (coerente com a D006-13). Cortes parametrizáveis.

- **D005-04** ✅ **Resolvida** (decisão em 29/10/2026): confiança abaixo de 0,6 (RN14, parametrizável) só marca `baixa_confianca` e destaca na revisão; não descarta nem envia ao jurídico. O jurídico segue a regra do §5.9.

- **D005-05** `✅ Resolvida (09/12/2026)` Percentual citado literalmente na norma (ex.: "redução de 60%") pode aparecer em `como_afeta`, ou só no `fundamento`?

  **Resolução:** pode aparecer em `como_afeta`, desde que:
  - seja cópia literal da norma, com a mesma marcação de texto citado da D008-06;
  - o mesmo trecho conste no `fundamento`, que serve de prova.

  Percentuais calculados ou combinados pela IA (ex.: somar reduções ou aplicar percentual sobre valor) continuam proibidos, assim como qualquer "R$".

- **D005-06** `[PRECISA ESCLARECER — DECISÃO DA CLEARIT]` Quem é o jurídico (interno ou escritório externo)? `requer_juridico` só sinaliza, ou deve gerar algum encaminhamento? — *Mecanismo definido em 29/10/2026 (§5.9 e spec 006 §5.5): a ação obrigatória "Submeter ao jurídico" é concluída com a manifestação anexada. Continua aberto quem é o jurídico.*

  **Proposta de encaminhamento:** a definição de quem é o jurídico cabe à ClearIT. Para o sistema não depender disso:
  - criar um campo configurável "destino do jurídico" (interno ou escritório, com nome e contato), exibido na ação;
  - no MVP, o sistema não envia nada diretamente ao jurídico: o acompanhante fiscal da ação faz o encaminhamento (coerente com a D006-01) e anexa a manifestação para concluir.

- **D005-07** ✅ **Resolvida** (documento v1.0): RF26 = "listar, para cada nova nota técnica, os campos e regras alterados e os ajustes no emissor", com prazo de homologação e produção; é o briefing. RF29 = parecer em até 1 h; RF30 = fundamento obrigatório. A prioridade não tem ID (DIA-02).

- **D005-08** `✅ Resolvida (09/12/2026)` Para item que sobe para `media`/`alta` depois da primeira avaliação (ou pedido humano), o prazo de 1 h conta de quando? Proposta do plano 005: da criação do pedido; na primeira avaliação, da captura.

  **Resolução:** sim, seguir a proposta.

- **D005-09** `✅ Resolvida (09/12/2026)` Itens da linha de base geram diagnóstico automático? Proposta: não (seriam centenas, dias de CPU); só por reclassificação ou pedido.

  **Resolução:** sim, seguir a proposta. Para os itens do resumo único da linha de base (D001-14), o resumo traz o botão "pedir diagnóstico", para facilitar o pedido dos mais relevantes.

- **D005-10** `✅ Resolvida (09/12/2026)` A RN19 vale também para a primeira versão coletada de uma NT (não só para "nova versão")? Proposta: sim, sempre que houver data de produção.

  **Resolução:** sim, seguir a proposta.

- **D005-11** `✅ Resolvida (09/12/2026)` O briefing ao fornecedor traz dois prazos, homologação e produção (como pede o RF26), em vez de um prazo único? Proposta: sim, preenchidos por código.

  **Resolução:** sim, seguir a proposta. Se a NT não trouxer uma das datas, o campo mostra "não informado na NT" e o item vai para a fila de revisão; o sistema nunca estima a data.

- **D005-12** `✅ Resolvida (09/12/2026)` Valores possíveis de `area_sugerida`. Proposta: fiscal, fornecedor_sistema, juridico, contratos_e_precos (área do Paulo, citada na ata) e outra.

  **Resolução:** seguir a proposta, acrescentando `comercial` e `ti`, áreas citadas na seção 7 do documento v1.0. Lista final: `fiscal`, `fornecedor_sistema`, `juridico`, `contratos_e_precos`, `comercial`, `ti` e `outra`. O campo é informativo e não gera notificação para a área (D006-01).

- **D005-13** `✅ Resolvida (09/12/2026)` A tarefa "buscar ato oficial" pode ser encerrada manualmente, ou só quando o ato for coletado? Proposta: só pelo vínculo com o ato.

  **Resolução:** seguir a proposta como regra, com uma exceção: uma administradora pode cancelar a tarefa com justificativa obrigatória quando não houver ato correspondente (ex.: notícia equivocada ou medida apenas anunciada). Sem essa saída, tarefas assim ficariam abertas para sempre. O cancelamento é registrado na auditoria.

- **D005-14** `✅ Resolvida (09/12/2026)` Uma saída descartada (sem fundamento, com R$ etc.) conta como tentativa e gera nova tentativa? Proposta: sim, até o limite de 3.

  **Resolução:** sim, seguir a proposta. Cada tentativa fica registrada em `ia_chamada` com o motivo do descarte. Após a terceira falha, o item vai para a fila de revisão com a marca "falha de geração" e aparece no cartão de pendências (D008-07).

- **D005-15** `✅ Resolvida (09/12/2026)` Quem mantém a lista de termos que levam ao jurídico (aditivo, reequilíbrio, cisão...)? Proposta: configuração versionada mantida pela equipe ClearAI, com revisão do fiscal.

  **Resolução:** configuração versionada, com a mesma governança da lista de termos do DOU (D001-15): **o fiscal define o conteúdo** e a equipe ClearAI aplica a alteração. Cada versão registra quem pediu, quem aplicou, quando e por quê.
