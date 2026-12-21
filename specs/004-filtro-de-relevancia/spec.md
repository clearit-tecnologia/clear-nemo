# Spec 004 — Filtro de relevância em duas camadas

Status: **rascunho (CHECKPOINT 1)** · Requisitos: O2, RN10, RN22, FLT-01, FLT-02 · Semana: 09/11 a 13/11

## 1. Objetivo

Separar o que importa para a ClearIT do ruído, explicando **sempre** o motivo — por que entrou ou
por que foi descartado — com uma camada determinística barata e explicável e uma segunda camada
de LLM que julga o restante contra o Perfil Fiscal, citando o trecho da norma.

## 2. Usuários

- **Administradoras**: veem a relevância e o motivo; auditam descartes; marcam o conjunto de teste.
- **Sistema**: diagnóstico (005) só roda para relevância `media` ou `alta`; alertas (009) usam a relevância.

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| O2 | 100% dos itens com nota de relevância e justificativa: filtro em duas camadas com motivo sempre registrado. |
| RN22 | Vigência em até 30 dias sobe para relevância `alta`. |
| FLT-01 | Trilha Zona Franca entra como `alta` e vence a lista de exclusão. |
| FLT-02 | Descartados visíveis com motivo, para auditoria. |
| RN10 | Critérios **não financeiros** aplicados como regras de elevação (§5.3): alteração estrutural com vigência em até 90 dias → `alta`; vigência acima de 90 e até 365 dias → `media`. As faixas em R$ ficam fora do MVP. |

Referência: `referencia/requisitos-v1.0.md` (documento de requisitos v1.0). Escopo e prioridade seguem o acordado com o cliente (ver `validacao-requisitos.md`, seção 0). IDs com prefixo local (ex.: `FLT-01`) não existem no documento e são escopo acordado.

## 4. Histórias de usuário

- **H1** Como fiscal, quero receber só o que se aplica à ClearIT, para não me afogar em informação.
- **H2** Como fiscal, quero saber por que um item foi considerado relevante, com o trecho da norma.
- **H3** Como fiscal, quero conferir o que foi descartado e por quê, para confiar no filtro.
- **H4** Como fiscal, quero que tudo que toca a Zona Franca chegue como alta prioridade.
- **H5** Como fiscal, quero medir a precisão e a cobertura do filtro com normas que eu mesma marquei.

## 5. Requisitos funcionais detalhados

### 5.1 Camada 1 — regras determinísticas
Ordem de avaliação:
0. **Lei da reforma** — item de fonte do texto compilado da lei da reforma (`fontes_lei_da_reforma`:
   LC 214), relevância **`alta`**, motivo `lei_da_reforma` ("Lei da reforma (linha de base)"), e não
   `trilha_zona_franca`, mesmo com a fonte marcada como da trilha no catálogo (D004-18).
1. **Trilha Zona Franca** — se o item contém termos da trilha (Suframa, Zona Franca de Manaus/ZFM,
   Amazônia Ocidental, Áreas de Livre Comércio/ALC, crédito presumido, revenda presencial — lista
   editável no perfil), relevância **`alta`**, motivo `trilha_zona_franca` + termo encontrado. Item de
   fonte `zona_franca` (Suframa, Sefaz-AM) só entra por esta regra se o tema principal (título,
   ementa e início do texto) citar termo da trilha, termo condicional ou termo da reforma, sem contar o
   nome do próprio órgão; sem nenhum deles, segue para as regras 2 a 4
   (`PRESUMIDO(fis-d004-trilha-com-termo)`, D004-18). **Nunca** é descartado pela lista de exclusão.
2. **Lista de exclusão** — se o tema principal do item está na lista de exclusão e o item não toca
   nenhum tema de interesse, relevância `nao_se_aplica`, motivo `exclusao:<tema>`.
3. **Sem relação com a reforma** — sem nenhum termo de CBS/IBS/IS/reforma/LC 214 e sem tema do
   perfil → `nao_se_aplica`, motivo `sem_termos_da_reforma`.
4. **Demais** → seguem para a camada 2.

Toda decisão da camada 1 guarda a regra aplicada e o termo que disparou.

### 5.2 Camada 2 — LLM
- Entrada: texto do item (ou trecho relevante), classificação (002), Perfil Fiscal vigente e
  **resumo agregado** das tabelas de referência (Princípio 4).
- Saída (validada por schema): `relevancia` (`alta` | `media` | `baixa` | `nao_se_aplica`),
  `justificativa`, `trechos` (lista com ao menos um trecho literal do item), `temas` e
  `alteracoes` (§5.3). Desde o schema v2 (D004-19, D004-20), também `manchete` e `impacto`, e a
  justificativa diz o fato concreto do item.
- **Manchete da IA** (`PRESUMIDO(fis-d004-manchete-ia)`, D004-20): o feed mostra, antes de abrir o
  item, uma manchete (até 110 caracteres) e o impacto para a ClearIT (1 ou 2 frases), rotulados
  "Resumo gerado pela IA". Todo número dos dois campos precisa estar no título ou num trecho citado;
  senão, o campo cai (null) e o motivo fica registrado. Itens que a camada 1 decide como `alta` ou
  `media` ganham a manchete por um trabalho próprio da fila de IA, que não muda a relevância.
- Trecho que não existe literalmente no texto → saída rejeitada.
- Roda em fila assíncrona, um por vez, com timeout e nova tentativa. Falha persistente → item
  `relevancia_pendente` com alerta (não é descartado em silêncio).

### 5.3 Regras de elevação (aplicadas após as camadas)
- **Vigência em até 30 dias** (a partir da data da avaliação) → sobe para `alta`, motivo
  `vigencia_proxima` (RN22).
- **Alteração estrutural com vigência em até 90 dias** → sobe para `alta`, motivo
  `alteracao_vigencia_90d` (RN10). É alteração estrutural quando o item altera alíquota, base de
  cálculo, crédito, leiaute da nota ou prazo de adequação. A camada 2 informa isso no campo
  `alteracoes` (lista de `aliquota` | `base` | `credito` | `leiaute` | `prazo`, cada uma com trecho
  literal, validado como os demais trechos). Nova versão de NT ou de tabela com diff não vazio em
  campos, regras ou códigos (spec 002) conta como `leiaute` sem chamar o LLM.
- **Vigência acima de 90 e até 365 dias** → sobe para no mínimo `media`, motivo `vigencia_365d` (RN10).
- Para notas técnicas, a data considerada é a de **produção** (spec 002), como no exemplo da RN10
  ("NT com produção em 60 dias = alta"). Ver D004-09.
- As elevações automáticas valem só para itens considerados aplicáveis (`baixa` ou acima). Item
  `nao_se_aplica` **nunca é elevado automaticamente**: quando uma regra que leva a `alta` (30 dias
  ou alteração estrutural em até 90 dias) se aplicaria a ele, o sistema registra uma
  **sinalização de prazo** para a decisão do fiscal (§5.4). A regra de 365 dias não gera
  sinalização, para não encher a aba de avisos.
- Os limites de 30, 90 e 365 dias são parametrizáveis (o documento os trata como proposta
  inicial a definir pela responsável fiscal).
- Itens já classificados são reavaliados diariamente para as regras de prazo.
- Itens complementares mantêm a relevância como **sinal**, mas não geram diagnóstico (spec 005).
- Elevação nunca rebaixa: a relevância final é o máximo entre a camada e as elevações.

### 5.4 Descartados
- Itens `nao_se_aplica` (e `baixa`, ver D004-02) ficam numa aba **recolhida** "Descartados", com
  motivo, camada, regra/trecho e data.
- A administradora pode **reclassificar** um descartado, com justificativa; isso cria nova versão
  da avaliação e alimenta o conjunto de teste.
- **Sinalização de prazo** (§5.3): o descartado sinalizado aparece no topo da aba, com destaque
  por texto e ícone (não só por cor), e mostra:
  - a relevância que a regra indicaria e a regra (ex.: "Pelo prazo, este item seria **alta** —
    vigência em 20 dias (RN22)");
  - a data considerada (vigência ou produção) e o trecho de onde ela foi extraída;
  - o motivo do descarte (ex.: `exclusao:combustiveis`).
- Diante da sinalização, a administradora **confirma o descarte** ou **reclassifica**, sempre com
  justificativa. A decisão é auditada e alimenta o conjunto de teste. Descarte confirmado não volta
  a ser sinalizado, a menos que a data do item mude.
- A sinalização fica **só na tela**: não muda a relevância, não gera alerta (spec 009) nem
  diagnóstico (spec 005). O perfil `leitura` vê a sinalização, mas não decide.

### 5.5 Validação do filtro
- **Conjunto de teste**: arquivo versionado com itens e a relevância esperada marcada pelo fiscal.
  Inicialmente **fictício** (mínimo de 30 itens cobrindo ZFM, exclusões, temas de interesse,
  vigência próxima e casos-limite).
- **Script de avaliação**: roda o filtro sobre o conjunto e reporta, por classe e no agregado
  "relevante (alta+media) vs. não relevante": **precisão**, **cobertura (recall)**, matriz de
  confusão e a lista de erros com o motivo dado pelo filtro.
- O script funciona com o adaptador de LLM local e com um adaptador "fixo" (respostas gravadas)
  para teste determinístico em CI.

## 6. Critérios de aceite

**CA004-01 — Zona Franca vence exclusão** (FLT-01)
Dado um item que menciona "Áreas de Livre Comércio" e "combustíveis",
Quando for filtrado,
Então a relevância é `alta` com motivo `trilha_zona_franca` e o termo encontrado.

**CA004-02 — Fonte da trilha** (FLT-01; redação de 20/12/2026, D004-18)
Dado um item vindo da fonte "Suframa — notas técnicas" que cita, no título, na ementa ou no início do
texto, termo da trilha (ex.: "Zona Franca de Manaus"), termo condicional ou termo da reforma (ex.: "IBS"),
Quando for filtrado,
Então a relevância é `alta` sem chamar o LLM.
E um item da mesma fonte sem nenhum desses termos (ex.: notícia institucional que só cita a Suframa)
segue as demais regras (exclusão, sem termos da reforma ou camada 2).

**CA004-03 — Exclusão** (O2)
Dado um item sobre "regime específico de combustíveis" sem tema de interesse,
Quando for filtrado,
Então a relevância é `nao_se_aplica`, motivo `exclusao:combustiveis`, e o LLM não é chamado.

**CA004-04 — Simples: emissão vs. recebimento** (O2)
Dado um item sobre **emissão** de NF por optantes do Simples,
Quando for filtrado,
Então é `nao_se_aplica` por exclusão;
E dado um item sobre **crédito de IBS/CBS na aquisição de fornecedor do Simples**,
Quando for filtrado,
Então não é excluído e segue para a camada 2 (tema `fornecedores_simples`).

**CA004-05 — Camada 2 com trecho** (O2)
Dado um item sobre faturas de locação para órgão municipal que passou pela camada 1,
Quando o LLM avaliar,
Então a saída tem relevância, justificativa e ao menos um trecho literal do item.

**CA004-06 — Trecho inventado** (O2, Princípio 2)
Dado uma saída do LLM cujo trecho não aparece no texto do item,
Quando for validada,
Então é rejeitada, há nova tentativa e, se persistir, o item fica `relevancia_pendente` com alerta.

**CA004-07 — Vigência próxima** (RN22)
Dado um item `media` com vigência em 20 dias,
Quando for avaliado,
Então a relevância final é `alta` com motivo `vigencia_proxima`.

**CA004-08 — Reavaliação diária** (RN22)
Dado um item `media` com vigência em 31 dias,
Quando passar um dia,
Então a reavaliação diária eleva o item para `alta`.

**CA004-09 — Aba de descartados** (FLT-02)
Dado itens descartados nas camadas 1 e 2,
Quando a fiscal abrir a aba "Descartados",
Então cada item mostra motivo, camada, regra ou trecho, e data.

**CA004-10 — Reclassificação** (FLT-02)
Dado um item descartado,
Quando a administradora reclassificar para `media` com justificativa,
Então é criada nova versão da avaliação, auditada, e o item segue para diagnóstico.

**CA004-11 — Privacidade na camada 2** (Princípio 4)
Dado tabelas de referência carregadas,
Quando o prompt da camada 2 for montado,
Então ele contém só o resumo agregado; um teste verifica a ausência de qualquer CNPJ ou razão social das tabelas.

**CA004-12 — Script de avaliação** (O2)
Dado o conjunto de teste fictício,
Quando o script de avaliação rodar com o adaptador fixo,
Então imprime precisão, cobertura e matriz de confusão, e termina com código de saída ≠ 0 se a cobertura de `alta` ficar abaixo do limite configurado.

**CA004-13 — Alteração estrutural em até 90 dias** (RN10)
Dado um item `media` em que a camada 2 indicou alteração de crédito, com trecho literal, e vigência em 60 dias,
Quando for avaliado,
Então a relevância final é `alta` com motivo `alteracao_vigencia_90d`.

**CA004-14 — Nova versão de NT** (RN10)
Dado uma nova versão de NT cujo diff (spec 002) tem campos alterados e produção em 75 dias,
Quando for avaliada,
Então a relevância final é `alta`, sem chamar o LLM para identificar a alteração.

**CA004-15 — Vigência em até 365 dias** (RN10)
Dado um item `baixa` com vigência em 200 dias,
Quando for avaliado,
Então a relevância final é `media` com motivo `vigencia_365d`.

**CA004-16 — Não aplicável não sobe pela data, mas é sinalizado** (RN10, RN22, FLT-02)
Dado um item `nao_se_aplica` por exclusão com vigência em 20 dias,
Quando for avaliado,
Então continua `nao_se_aplica`, aparece no topo da aba "Descartados" com "Pelo prazo, este item seria alta (RN22)", a data, o trecho e o motivo do descarte, e nenhum alerta ou diagnóstico é gerado.

**CA004-17 — Alteração sem trecho** (RN10, Princípio 2)
Dado uma saída da camada 2 com `alteracoes = [aliquota]` e trecho que não existe no item,
Quando for validada,
Então a alteração é descartada e não provoca elevação.

**CA004-18 — Confirmação do descarte sinalizado** (FLT-02)
Dado um descartado com sinalização de prazo,
Quando a administradora confirmar o descarte com justificativa,
Então o item continua `nao_se_aplica`, a decisão é auditada, a sinalização sai do topo e não volta enquanto a data do item não mudar.

**CA004-19 — Reclassificação a partir da sinalização** (FLT-02)
Dado um descartado com sinalização de prazo,
Quando a administradora reclassificar para `alta` com justificativa,
Então é criada nova versão da avaliação e o item segue para diagnóstico (spec 005) e alerta (spec 009).

**CA004-20 — Sem sinalização pela regra de 365 dias** (RN10)
Dado um item `nao_se_aplica` com vigência em 200 dias,
Quando for avaliado,
Então não há sinalização de prazo.

**CA004-21 — Sinalização sem decisão para leitura** (FLT-02, RNF07)
Dado uma usuária `leitura`,
Quando abrir a aba "Descartados",
Então vê as sinalizações, mas não tem as opções de confirmar ou reclassificar.

## 7. Fora do escopo

- Aprendizado automático a partir das reclassificações (as reclassificações só alimentam o conjunto de teste).
- Filtro por valor financeiro.

## 8. Dúvidas em aberto

- **D004-01** `✅ Resolvida (09/12/2026)` Meta mínima de precisão e cobertura para o MVP (sugestão: cobertura ≥ 95% para `alta`, precisão ≥ 70% para "relevante")? — *Documento v1.0 (O2): 100% dos itens com relevância e justificativa; não há meta de precisão.*

  **Resolução:** adotar a sugestão como meta do MVP: cobertura ≥ 85% para `alta` e precisão ≥ 60% para "relevante", mantendo a meta O2 (100% dos itens com relevância e justificativa). No MVP, cobertura tem prioridade sobre precisão: perder um item `alta` custa mais que revisar um falso positivo. As métricas são medidas no conjunto de teste real (D004-06) e revistas após 30 dias de operação.

- **D004-02** `✅ Resolvida (09/12/2026)` Itens `baixa` aparecem no feed principal ou também ficam na aba recolhida?

  **Resolução:** ficam na aba recolhida. O feed principal mostra só `alta` e `media`; itens `baixa` continuam acessíveis por filtro e pela busca.

- **D004-03** `✅ Resolvida (09/12/2026)` "Crédito presumido" e "revenda presencial" sozinhos (sem menção a ZFM/ALC) devem disparar a trilha Zona Franca? São termos que também aparecem em outros contextos e podem gerar muitos falsos positivos.

  **Resolução:** não. Sozinhos, esses termos não disparam a trilha. Eles a disparam quando:
  - aparecem junto de um termo territorial ("Zona Franca de Manaus", "Áreas de Livre Comércio", "Amazônia Ocidental", "Suframa"); ou
  - o item vem de fonte territorial (Suframa ou Sefaz-AM).

  Fora desses casos, contam só como reforço na pontuação de relevância.

- **D004-04** `✅ Resolvida (09/12/2026)` A regra de 30 dias conta da data da avaliação ou da data de publicação?

  **Resolução:** da data da avaliação. A regra mede quanto falta, a partir de hoje, até a data de vigência, e é recalculada diariamente (ver D004-13). A data de publicação não entra no cálculo.

- **D004-05** `✅ Resolvida (09/12/2026)` Item complementar (notícia) sobre a Zona Franca entra como `alta` também? Sugestão: sim, como sinal para buscar o ato oficial, sem diagnóstico.

  **Resolução:** sim, seguir a sugestão. Entra como `alta`, com a marca "sinal: buscar ato oficial", sem diagnóstico. Vale só quando o item atende aos critérios da trilha Zona Franca (D004-03). Quando o ato oficial correspondente for coletado, os dois itens ficam ligados.

- **D004-06** `✅ Resolvida (09/12/2026)` Quando o fiscal fornecerá o conjunto de teste real (normas marcadas) para substituir o fictício?

  **Proposta de encaminhamento:** pedir ao fiscal uma data anterior ao início da homologação e um conjunto mínimo que cubra todos os níveis (`alta`, `media`, `baixa`, `nao_se_aplica`) e itens da trilha Zona Franca. Até a entrega, as metas do D004-01 são medidas no conjunto fictício, apenas como referência.

- **D004-07** ✅ **Resolvida** (documento v1.0): RN22 = vigência em até 30 dias sobe para alta. RN10, RN11 e RN12 tratam de outros assuntos (critérios de relevância, efeito e "a avaliar"). Trilha Zona Franca e Descartados não têm ID (FLT-01, FLT-02).

- **D004-08** ✅ **Resolvida** (decisão em 29/10/2026): item `nao_se_aplica` não é elevado automaticamente pelo prazo; quando RN22 ou RN10 (até 90 dias) se aplicaria, a tela mostra uma sinalização com a relevância indicada e o fiscal confirma o descarte ou reclassifica (§5.3, §5.4, CA004-16 e CA004-18 a 21).

- **D004-09** `✅ Resolvida (09/12/2026)` Para notas técnicas, a data das regras de prazo é a de produção? A spec assume que sim, pelo exemplo da RN10.

  **Resolução:** sim, a data de produção, conforme a spec assume. A data de homologação não conta (ver D004-14).

- **D004-10** `✅ Resolvida (09/12/2026)` Uma data que já passou eleva o item? Proposta do plano 004: não; as regras de prazo só valem para datas futuras.

  **Resolução:** sim, seguir a proposta: só datas futuras elevam o item.

- **D004-11** `✅ Resolvida (09/12/2026)` Quando a data passa, o item elevado por prazo volta à relevância anterior? Proposta: não; só uma pessoa rebaixa.

  **Resolução:** sim, seguir a proposta: o rebaixamento é sempre manual. Para facilitar a revisão, o item recebe a marca "prazo vencido".

- **D004-12** `✅ Resolvida (09/12/2026)` A regra de 365 dias (RN10) vale para qualquer item, como diz o documento? Com a CBS em 01/01/2027, quase todo item `baixa` viraria `media` e geraria diagnóstico, pesando na fila de IA e no prazo de 1 h da spec 005. Alternativa: exigir alteração estrutural também nessa faixa.


  **Resolução:** adotar a alternativa. Na faixa de 31 a 365 dias, o item só sobe para `media` se também houver alteração estrutural. Sem ela, mantém a relevância, mas a data fica visível no item.
  **Desvio registrado:** altera a RN10 do documento v1.0 (que não exige alteração estrutural nessa faixa). Decisão aprovada em 09/12/2026 para evitar sobrecarga da fila de IA com a CBS plena em jan/2027.

- **D004-13** `✅ Resolvida (09/12/2026)` Em 02/12/2026, tudo o que vigora em 01/01/2027 entra na janela de 30 dias e sobe para `alta` de uma vez. Esses alertas saem um a um ou agrupados num aviso só? Proposta: a spec 004 publica um a um, marcados como "reavaliação diária", e a spec 009 decide o agrupamento.

  **Resolução:** sim, seguir a proposta. Recomendação para a spec 009: agrupar num aviso único os itens elevados no mesmo dia pela mesma data de vigência, com a lista completa no corpo, para evitar dezenas de alertas em 02/12/2026. Além disso, o modelo também indicará quais itens parecem mais arriscados.

  **Decisão de 30/11/2026:** essa indicação do modelo é uma **recomendação**, não uma regra. Ela aparece como "Sugestão da IA" ao lado do item, com a justificativa, e não altera a relevância nem a ordem definidas pelas regras. Quem decide é a pessoa (Princípios 2 e 3).

- **D004-14** `✅ Resolvida (09/12/2026)` Quais datas contam nas regras de prazo? Proposta: vigência (produção, no caso de NT), a futura mais próxima; homologação e prazos de adequação não contam.

  **Resolução:** sim, seguir a proposta.

- **D004-15** `✅ Resolvida (09/12/2026)` Itens complementares que passam da camada 1 vão à camada 2 (IA) só com título e ementa? Proposta: sim, com prioridade menor que a dos oficiais.

  **Resolução:** sim, seguir a proposta.

- **D004-16** `✅ Resolvida (09/12/2026)` Uma nova versão do Perfil Fiscal reavalia os itens antigos? Proposta: não automaticamente; reprocessamento sob demanda (como a D002-11).

  **Resolução:** sim, seguir a proposta, mantendo a mesma regra da D002-11.

- **D004-17** `✅ Resolvida (09/12/2026)` O que é o "tema principal" na regra de exclusão (§5.1)? Proposta: a palavra-chave da exclusão aparece no título ou na ementa.

  **Resolução:** sim, seguir a proposta, com duas salvaguardas:
  - O casamento segue as mesmas regras da D001-15 (sem diferenciar maiúsculas e acentos, palavra inteira para siglas).
  - A exclusão não se aplica se o título ou a ementa também contiver termo da trilha Zona Franca. Nesse caso, o item segue para avaliação normal.

- **D004-18** `PRESUMIDO(fis-d004-trilha-com-termo)` (decisão do usuário em 20/12/2026; aguarda validação fiscal) Item de fonte da trilha Zona Franca entra como `alta` sem ler o conteúdo?

  **Contexto:** na homologação, 182 itens entraram como `alta` só pela fonte (Suframa, Sefaz-AM e o texto compilado da LC 214), inclusive "Suframa abriga ave símbolo do lavrado" e "Fale Conosco".
  **Decisão:** não. A fonte da trilha só leva a `alta` quando o tema principal (título, ementa e início do texto, como nas outras regras) cita termo da trilha (Perfil e territoriais), termo condicional (crédito presumido, revenda presencial; com fonte da trilha eles contam, D004-03) ou termo da reforma (`termos_reforma`). Nesses itens, o nome do próprio órgão ("Suframa" e "Superintendência da Zona Franca de Manaus") não conta como termo, porque aparece em toda notícia dele; ele ainda vale para a salvaguarda da exclusão (D004-17). Sem termo, o item segue as regras 2 a 4. O texto compilado da LC 214 sai com o motivo próprio `lei_da_reforma` ("Lei da reforma (linha de base)"). Avaliações já gravadas não mudam sozinhas (D004-16).

- **D004-19** `PRESUMIDO(fis-d004-prompt-relevancia-v2)` (20/12/2026; aguarda validação fiscal) Critérios da camada 2.

  **Contexto:** na homologação, a v1 marcou como `baixa`, com justificativa genérica ("Trata de CBS"), notícias de adiamento do pagamento de CBS/IBS na importação e de aprovação da alíquota da CBS.
  **Decisão:** prompt e schema `relevancia` v2 (as versões anteriores ficam intactas, com hash em `nucleo.ia_artefato`). Prazo, data de vigência, alíquota, mudança de recolhimento ou apuração (inclusive split payment), obrigações acessórias e documentos fiscais (NF-e, NFS-e, cClassTrib) e regras dos temas do Perfil contam como `alta` ou `media`; evento, entrevista, nota institucional e impacto macroeconômico, `baixa`. A justificativa diz o fato concreto do item. O schema v2 pede os trechos e a justificativa antes do nível.

- **D004-20** `PRESUMIDO(fis-d004-manchete-ia)` (20/12/2026; aguarda validação fiscal) Manchete e impacto da IA no feed (§5.2).

  **Decisão:** a camada 2 (schema v2) escreve a `manchete` (até 110 caracteres, factual) e o `impacto` (1 ou 2 frases para uma integradora de TI), gravados em `relevancia.manchete_ia` junto da avaliação. Itens `alta`/`media` decididos pela camada 1 ganham o trabalho `relevancia_manchete.gerar` (fila `ia`, prioridade 70), que só escreve os dois campos e nunca muda a relevância. Todo número precisa estar no título ou num trecho citado (mesma regra do chatbot); senão, o campo cai e o motivo é registrado. A API expõe `manchete`, `impacto` e `manchete_origem = "IA"`.

  **Adendo (21/12/2026):** no homolog3, só 6 dos 29 itens decididos pela camada 1 tinham manchete. Causas: o trabalho do lote recebia o texto da camada 2 (`camada2_caracteres_texto`, 1000 caracteres), que em atos longos é só o sumário (ATO CONJUNTO RFB/CGIBS nº 12) ou o cabeçalho e a ementa (RESOLUÇÃO CGIBS nº 23); item sem texto extraído (notícia da Suframa) ficava sem manchete mesmo com título informativo; e o modelo devolvia o texto "null". **Decisão:** o trabalho do lote tem texto próprio: ementa primeiro e o texto extraído sem linhas de sumário (pontilhado + página), números de página e linhas repetidas (cabeçalho de página, título de novo), até `manchete.max_caracteres` de `config/relevancia.yaml` (6000), limitado por `max_tokens_entrada` da tarefa (2 caracteres por token). A camada 2 continua com 1000 caracteres (D004-15, sem mudança). Prompt `relevancia_manchete` v2 (schema v2 com os mesmos campos; v1 intactos): sem texto, a manchete sai do título quando ele diz um fato; ato normativo diz o que faz (a partir da ementa), não só que foi publicado; ausência é o null do JSON. O texto compilado da LC 214 (motivo `lei_da_reforma`, linha de base) pode ficar sem manchete: o título não diz fato novo e a razão "Lei da reforma (linha de base)" já explica o item. Itens já gravados sem manchete: `painel relevancia manchetes --refazer-vazias` enfileira de novo os itens cuja tentativa do lote ficou sem manchete com prompt anterior ao vigente (uma vez por versão; nenhuma linha é apagada ou alterada, a mais recente passa a valer).
