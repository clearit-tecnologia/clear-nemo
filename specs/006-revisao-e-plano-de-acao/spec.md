# Spec 006 — Revisão e plano de ação

Status: **aprovada em 15/12/2026** · Requisitos: DIA-02, RF31, RF32, RF36, RN12, RN14, RN15, RN16, RN23, RN24 · Prazo: até 23/12/2026

## 1. Objetivo

Garantir o **humano no circuito**: a administradora aprova, ajusta ou descarta cada
pré-diagnóstico, sempre com justificativa; diagnósticos aprovados viram **ações** com um único
responsável, prazo e status, lembrete 3 dias antes do vencimento e conclusão só com evidência.

## 2. Usuários

- **Administradoras**: revisam diagnósticos, criam/gerem ações, concluem com evidência.
- **Leitura**: consulta o plano.
- **Responsável da ação**: ver D006-01. No MVP, cada ação de verificação é atribuída a uma única administradora (Bianca ou Katiane), conforme RN23.

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| RF31 | Revisão do diagnóstico: aprovar, ajustar ou descartar com justificativa. |
| RF32 | Geração de ações a partir do diagnóstico aprovado, com responsável e prazo sugeridos. O responsável sugerido é sempre Bianca, que realoca depois se for o caso (D006-23). |
| RF36 | Plano de ação com responsável, prazo, status e lembrete 3 dias antes do vencimento. |
| RN15 | Nada vira ação sem aprovação do fiscal. A parte "alerta à diretoria" não se aplica ao MVP. |
| RN23 | Ação com um único responsável e prazo. A RN23 oficial prevê escalonamento após 2 dias úteis; no MVP, o aviso será enviado quando a ação aberta tiver mais de 5 dias úteis completos de atraso (contagem exata em D006-19). Fins de semana e feriados não contam, conforme o calendário útil compartilhado. O prazo de 5 dias é uma decisão operacional do MVP e diverge dos 2 dias úteis oficiais; o texto da RN23 permanece inalterado (D006-03). Há um segundo desvio: a RN23 oficial escala ao gestor da área, e no MVP o aviso vai para as duas administradoras, Bianca e Katiane (D006-16). |
| RN24 | Ação só é concluída com evidência anexada. |
| RN12 | Diagnóstico `a_avaliar` aparece com as pendências e permite pedir novo diagnóstico (§5.5). O pedido de novo diagnóstico fica para a próxima entrega (D006-25); até lá, o diagnóstico mostra as pendências. |
| DIA-02 | Ordem sugerida de início das ações por prazo e esforço, indicando por onde começar (§5.6). ID local, já usado na spec 005: pedido do Fiscal na ata de 27/10/2026, que o ligou ao RF07. O RF07 do documento v1.0 trata de outra coisa (extrair data de vigência e prazos de adequação) e não é coberto por esta spec. A ata previa que a IA ordenasse as ações; pela D006-13, a ordem é calculada por código e a IA só sugere. |
| RN14 | Diagnóstico de baixa confiança e contorno com contrato, licitação ou estrutura societária aparecem destacados na revisão (§5.5). O gatilho de impacto ≥ R$ 100 mil da RN14 oficial fica fora do MVP, porque o diagnóstico não traz valores em R$ (Princípio 2; D006-17). |
| RN16 | Diagnóstico com `requer_juridico` gera a ação obrigatória "Submeter ao jurídico" (§5.5). |

Referência: `referencia/requisitos-v1.0.md` (documento de requisitos v1.0). Escopo e prioridade seguem o acordado com o cliente (ver `validacao-requisitos.md`, seção 0). IDs com prefixo local (ex.: `FLT-01`) não existem no documento e são escopo acordado.

## 4. Histórias de usuário

- **H1** Como fiscal, quero aprovar, ajustar ou descartar cada diagnóstico com justificativa, para que só o que eu validei vire trabalho.
- **H2** Como fiscal, quero que o diagnóstico aprovado já sugira as ações, para eu só confirmar responsável e prazo.
- **H3** Como fiscal, quero ser lembrada 3 dias antes do vencimento de cada ação.
- **H4** Como fiscal, quero que uma ação só seja concluída com evidência, para ter prova em auditoria.

## 5. Requisitos funcionais detalhados

### 5.1 Revisão do diagnóstico
- Estados: `aguardando_revisao` → `aprovado` | `ajustado` | `descartado`.
- **Aprovar**: aceita o diagnóstico como está. Justificativa obrigatória (ver D006-04).
- **Ajustar**: a administradora edita campos; o sistema cria **nova versão** do diagnóstico
  (origem `humano`, referência à versão da IA) e a versão ajustada passa a ser a aprovada. O
  ajuste continua sujeito ao schema e às regras do Princípio 2 (fundamento obrigatório, sem R$).
- **Descartar**: justificativa obrigatória; o diagnóstico fica visível no histórico do item.
- Toda decisão é auditada (spec 010).
- Um item pode receber novo diagnóstico (ex.: nova versão da norma); o anterior fica preservado.
- Cada diagnóstico recebe uma pessoa responsável pela análise, alocada por uma das administradoras
  (Katiane ou Bianca). A alocação e suas alterações ficam registradas com autora e data/hora.
- Cada ação é alocada por uma administradora a Bianca ou Katiane; a própria administradora pode
  alocar a ação para si. A pessoa alocada é o responsável único da ação.
- Quando um diagnóstico novo substituir outro, ele recebe prioridade para revisão e o sistema
  alerta o Fiscal sobre a substituição e a necessidade de avaliar o novo diagnóstico. Vale quando o
  anterior estava aprovado ou ajustado (D006-28); o aviso sai pela caixa de entrada da spec 009, e a
  fila de revisão mostra a marca "substitui diagnóstico anterior" (D006-30).
- As ações ainda abertas relacionadas ao diagnóstico substituído devem ser reavaliadas.

### 5.2 Ações
- Geradas a partir de `o_que_fazer` do diagnóstico **aprovado/ajustado**. A administradora
  confirma, edita, remove ou adiciona ações antes de criá-las.
- Na geração, toda ação vem com **Bianca** como responsável sugerida. Bianca, ou Katiane, pode
  alterar antes da criação ou realocar depois, com justificativa e histórico (D006-23).
- Cada ação: descrição, **uma única administradora responsável** (Bianca ou Katiane), prazo (data), **esforço** (`baixo` |
  `medio` | `alto`) e justificativa do esforço definidos por ação, status, diagnóstico de origem,
  item normativo de origem e fundamento. O esforço e sua justificativa podem ser editados antes da
  criação da ação. O esforço agregado do diagnóstico é o maior esforço entre suas ações (D006-10).
  No MVP, as ações de verificação permanecem no time Fiscal; não são alocadas a pessoas de outras
  áreas nem a fornecedores. Inclusão, troca e encerramento da alocação ficam no histórico.
  Isso vale também para a ação gerada pela RN19, que a regra oficial destina à TI: ela fica com
  Bianca ou Katiane, e a intermediação com a TI ou outra área é feita fora do sistema (D006-15).
- Status: `a_fazer` → `em_andamento` → `concluida`; também `cancelada` (com justificativa).
  É permitido concluir direto de `a_fazer`, com as mesmas exigências de evidência (D006-08).
  `concluida` e `cancelada` são estados finais.
  Atraso é derivado (`prazo < hoje` e não concluída/cancelada).
- Mudança de prazo ou responsável exige justificativa e é auditada.

### 5.3 Lembretes
- Lembrete **3 dias corridos antes** do prazo, enviado pelo canal de alertas (spec 009) ao responsável.
  Se esse dia não for dia útil, o lembrete sai no dia útil anterior, conforme o calendário útil
  compartilhado (D006-20). Exemplo: prazo na terça-feira 01/12/2026 → D-3 cai no sábado 28/11 →
  lembrete na sexta-feira 27/11/2026.
- Ação aberta com mais de 5 dias úteis completos de atraso é escalonada automaticamente pela caixa de
  entrada da aplicação para **as duas administradoras**, Bianca e Katiane, com a indicação de quem
  é a responsável (D006-16). Fins de semana e feriados não contam. O aviso sai no 6º dia útil após o
  vencimento (D006-19). Exemplo: prazo na segunda-feira 07/12/2026; os dias úteis completos de
  atraso são 08, 09, 10, 11 e 14/12; o aviso sai na terça-feira 15/12/2026. Se não houver
  responsável disponível, o aviso traz o texto "Alguém precisa pegar essa atividade". O e-mail
  fica para uma fase posterior. O envio é único por ação, vencimento e destinatária; falhas e novas tentativas
  ficam registradas pela spec 009 (D006-03).
- Não há aviso no dia do vencimento; a ação vencida aparece nos resumos diário e semanal (D006-26).

### 5.4 Conclusão com evidência
- Só conclui com **ao menos uma evidência**: arquivo PDF ou DOCX anexado, com descrição.
- O arquivo precisa passar pelo antivírus antes de ser aceito. Se o antivírus estiver
  indisponível ou não confirmar a verificação, o envio é bloqueado; não há aceitação silenciosa
  nem modo de bypass no MVP. O antivírus é local e offline, instalado na VM pela TI (D006-24).
- Evidências são arquivadas com hash e são imutáveis.
- Links externos não são aceitos como evidência no MVP.
- A guarda mínima é de 5 anos, contados da conclusão ou do cancelamento da ação (D006-05). A IA pode recomendar prazo superior com fontes verificáveis; as
  administradoras tomam a decisão final, e a recomendação não altera a guarda automaticamente.
  A recomendação pela IA fica para a próxima entrega (D006-25).
- No MVP, a avaliação de que a evidência é suficiente é feita por Katiane e Bianca, em acordo,
  **fora do sistema**. O sistema não pede nem registra esse acordo: basta a evidência anexada e
  verificada para concluir a ação. A conclusão fica na auditoria com autora e data/hora (D006-21).

### 5.5 Destaques da revisão e jurídico obrigatório (RN12, RN14, RN16)
- Na fila de revisão, recebem destaque (texto e ícone, não só cor): diagnóstico `baixa_confianca`;
  contorno com `contrato`, `licitacao` ou `estrutura_societaria`; diagnóstico `a_avaliar`, com as
  pendências.
- Diagnóstico com `requer_juridico = true` mostra o aviso "Exige manifestação do jurídico" e os
  contornos que motivaram (spec 005 §5.9).
- Ao gerar as ações desse diagnóstico, o sistema inclui a ação **"Submeter ao jurídico: <contornos>"**,
  que **não pode ser removida**. Ela segue as regras das demais ações (responsável único, prazo,
  lembrete) e só é concluída com a manifestação do jurídico anexada como evidência (RN24).
- Até essa ação ser concluída, os contornos que a motivaram aparecem como "aguardando jurídico".
- Se a ação for cancelada (D006-14), ela aparece com o rótulo "Jurídico cancelado — ver
  justificativa", e os contornos passam a "sem manifestação do jurídico" (D006-22).
- Diagnóstico `a_avaliar`: a administradora pode pedir novo diagnóstico do item quando a
  informação faltante chegar; o novo segue o fluxo do §5.1. *(Próxima entrega, D006-25.)*

### 5.6 Ordem sugerida de início (DIA-02)
- O plano de ação mostra as ações abertas (`a_fazer` e `em_andamento`) numa **ordem sugerida de
  início**, calculada por código e explicável:
  1. ações atrasadas primeiro, ordenadas pela data de vencimento mais antiga;
  2. ações que vencem em até 2 dias em seguida, antes das que vencem depois desse prazo,
     independentemente do esforço;
  3. para as demais ações, urgência por proximidade do **prazo da ação** (não da vigência da
     norma; D006-18): até 30 dias, de 31 a 90 dias e acima de 90 dias ou sem data;
  4. dentro da mesma faixa de urgência, menor esforço primeiro; em empate, prazo mais próximo e
     ordem de criação.
- No MVP, a IA também produz uma sugestão explicada com base nas ações abertas, esforço e prazo,
  mas não altera a ordem
  determinada pelas regras. Se divergir, a tela mostra a ordem do sistema e a sugestão da IA lado
  a lado, com os motivos; a decisão de trabalho continua humana.
- A primeira ação da ordem do sistema é marcada **"Comece por aqui"**. Cada ação mostra o motivo
  da posição. A ordem é recalculada a cada mudança de prazo, esforço ou status e na virada do dia.

## 6. Critérios de aceite

**CA006-01 — Aprovação com justificativa** (RF31)
Dado um diagnóstico `aguardando_revisao`,
Quando a administradora aprovar sem justificativa,
Então a operação é recusada; com justificativa, o estado vira `aprovado` e a auditoria registra.

**CA006-02 — Ajuste cria versão** (RF31, Princípio 7)
Dado um diagnóstico da IA,
Quando a administradora ajustar `como_afeta` e salvar,
Então existe uma nova versão `humano` aprovada, e a versão da IA continua consultável e inalterada.

**CA006-03 — Ajuste respeita o schema** (RF31, Princípio 2)
Dado um ajuste que remove todo o fundamento,
Quando salvar,
Então é recusado com mensagem em pt-BR.

**CA006-04 — Descarte** (RF31)
Dado um diagnóstico,
Quando a administradora descartar com justificativa,
Então nenhuma ação é criada e o descarte aparece no histórico do item.

**CA006-05 — Sem aprovação, sem ação** (RN15)
Dado um diagnóstico `aguardando_revisao`,
Quando qualquer usuária tentar criar ação a partir dele,
Então a operação é negada.

**CA006-06 — Geração de ações** (RF32)
Dado um diagnóstico aprovado com três itens em `o_que_fazer`,
Quando a administradora abrir "Gerar ações",
Então vê três ações pré-preenchidas com prazo sugerido e Bianca como responsável sugerida, que pode editar antes de criar.

**CA006-07 — Responsável único** (RN23)
Dado uma ação sendo criada,
Quando forem informados dois responsáveis ou nenhum,
Então a criação é recusada.

**CA006-08 — Lembrete** (RF36)
Dado uma ação `em_andamento` com prazo em 27/11/2026 (sexta-feira),
Quando chegar 24/11/2026,
Então o responsável recebe o lembrete uma única vez, o envio é registrado e nenhum outro aviso sai em 27/11, dia do vencimento (D006-26).
E, para uma ação com prazo em 01/12/2026 (terça-feira), cujo D-3 cai no sábado, o lembrete sai na sexta-feira 27/11/2026.

**CA006-09 — Lembrete não repetido para concluída** (RF36)
Dado uma ação concluída antes de D-3,
Quando chegar D-3,
Então nenhum lembrete é enviado.

**CA006-10 — Conclusão sem evidência** (RN24)
Dado uma ação `em_andamento`,
Quando tentar concluí-la sem evidência,
Então a operação é recusada.

**CA006-11 — Conclusão com evidência** (RN24)
Dado uma ação com PDF anexado e descrição,
Quando a administradora concluir a ação,
Então o status vira `concluida`, a evidência fica arquivada com hash e a auditoria registra a conclusão com autora e data/hora.

**CA006-12 — Reprogramação auditada** (RN23)
Dado uma ação,
Quando a administradora mudar o prazo com justificativa,
Então a auditoria guarda prazo anterior, novo, usuária e data.

**CA006-13 — Ação obrigatória do jurídico** (RN16)
Dado um diagnóstico aprovado com `requer_juridico = true`,
Quando a administradora abrir "Gerar ações",
Então a ação "Submeter ao jurídico" está presente e a tentativa de removê-la é recusada.

**CA006-14 — Manifestação do jurídico** (RN16, RN24)
Dada a ação "Submeter ao jurídico" em andamento,
Quando a administradora tentar concluí-la sem um arquivo PDF ou DOCX verificado,
Então é recusada; com a manifestação anexada e verificada, é concluída e os contornos deixam de mostrar "aguardando jurídico".

**CA006-15 — Destaques da revisão** (RN12, RN14)
Dado diagnósticos `baixa_confianca`, `a_avaliar`, com contorno de licitação e com contorno de estrutura societária na fila,
Quando a administradora abrir a revisão,
Então cada um aparece com o destaque correspondente em texto e ícone.

**CA006-16 — Ordem por prazo** (DIA-02)
Dado as ações abertas A (vence em 30 dias), B (vence em 10 dias) e C (atrasada), todas de esforço baixo,
Quando o plano de ação for exibido,
Então a ordem é C, B, A, e C aparece com "Comece por aqui" e o motivo.

**CA006-17 — Prazo de até 2 dias tem prioridade** (DIA-02)
Dadas duas ações abertas, A (esforço alto, vence em 2 dias) e B (esforço baixo, vence em 5 dias),
Quando o plano de ação for exibido,
Então A aparece antes de B, ainda que A tenha maior esforço, e os motivos deixam claras as prioridades por prazo e esforço.

**CA006-18 — Menor esforço dentro da mesma faixa de urgência** (DIA-02)
Dadas duas ações abertas na mesma faixa de urgência e fora da janela de 2 dias, A (esforço baixo, vence em 12 dias) e B (esforço alto, vence em 10 dias),
Quando o plano de ação for exibido,
Então A aparece antes de B pela regra, ainda que B vença antes, e a tela pode apresentar a sugestão da IA separadamente caso ela recomende outra ordem.

**CA006-19 — Alocação do responsável pela análise**
Dado um diagnóstico aguardando revisão,
Quando uma administradora alocar uma pessoa responsável pela análise,
Então a alocação fica visível e o histórico registra quem alocou, para quem e quando.

**CA006-20 — Substituição de diagnóstico**
Dado um diagnóstico novo que substitui outro com ações ainda abertas,
Quando o sistema registrar a substituição,
Então o novo diagnóstico recebe prioridade e a marca "substitui diagnóstico anterior" na fila, e o Fiscal recebe um aviso pela spec 009 (D006-30); as ações abertas do diagnóstico anterior são sinalizadas para reavaliação e não são alteradas automaticamente.

**CA006-21 — Histórico de alocação da ação**
Dada uma ação atribuída a Bianca ou Katiane,
Quando uma administradora alocar, trocar ou encerrar a alocação,
Então o sistema preserva o histórico com autora, responsável anterior/nova e data/hora; a ação vigente permanece atribuída a uma única administradora.

**CA006-22 — Conclusão sem registro de acordo no sistema** (D006-21)
Dada uma ação com evidência PDF ou DOCX anexada e verificada,
Quando uma administradora concluir a ação,
Então a conclusão é aceita sem pedir avaliação ou concordância da outra administradora; a tela não oferece registro de acordo sobre a evidência.

**CA006-23 — Escalonamento automático para as duas administradoras** (RN23)
Dada uma ação aberta com prazo em 07/12/2026 (segunda-feira),
Quando a rotina da 009 processar os escalonamentos em 14/12/2026 e em 15/12/2026,
Então nada é enviado em 14/12; em 15/12, Bianca e Katiane recebem um aviso na caixa de entrada da aplicação, indicando a responsável, uma única vez para aquele vencimento; fins de semana e feriados não contam e a entrega fica registrada.
Se não houver responsável disponível, o aviso traz "Alguém precisa pegar essa atividade".

**CA006-24 — Upload verificado e tipos permitidos** (D006-05)
Dado um arquivo que não seja PDF ou DOCX, ou um antivírus indisponível,
Quando a usuária tentar anexá-lo,
Então o envio é recusado e nenhuma evidência é aceita.

**CA006-25 — Recomendação de prazo de guarda** *(próxima entrega, D006-25)*
Dada uma evidência com guarda mínima de 5 anos,
Quando a IA recomendar prazo superior,
Então apresenta recomendação e fontes verificáveis para decisão das administradoras, sem alterar automaticamente a política de guarda.

## 7. Fora do escopo

- Integração com ferramentas de tarefas externas (Planner, ClickUp, Jira).
- Workflow de aprovação em múltiplos níveis.
- Envio automático de briefing ao fornecedor.
- Gatilho de impacto ≥ R$ 100 mil da RN14 (D006-17).
- Intermediação com TI ou outras áreas nas ações da RN19 (D006-15).
- Registro, no sistema, do acordo das administradoras sobre a suficiência da evidência; o acordo acontece fora do sistema (D006-21).
- Nesta entrega (até 23/12/2026), sem pedido de novo diagnóstico para `a_avaliar` e sem recomendação de guarda pela IA (CA006-25); os dois ficam para a próxima entrega (D006-25).
- Aviso no dia do vencimento (D006-26).

## 8. Dúvidas em aberto

- **D006-01** `[RESPONDIDA]` Quem pode receber e alocar ações de verificação?

  **Resposta (14/12/2026):** As ações de verificação permanecem no time Fiscal. Uma administradora pode alocar cada ação para Bianca ou Katiane, inclusive para si mesma. A pessoa alocada é a responsável única da ação, preservando a RN23; a alocação e suas alterações ficam auditadas. Não incluir responsáveis de outras áreas ou fornecedores.

- **D006-02** `[RESPONDIDA]` Uma aprovação basta, ou alguns casos (ex.: `requer_juridico = true`) exigem aprovação das duas administradoras? — *Desde 29/10/2026, o jurídico é tratado por ação obrigatória (§5.5).*

  **Resposta:** A aprovação no sistema é exclusivamente do Fiscal; basta uma aprovação. A análise jurídica e sua decisão acontecem fora do sistema, em conversas e reuniões. Quando `requer_juridico = true`, continua existindo a ação obrigatória "Submeter ao jurídico", conforme §5.5.

- **D006-03** `[RESPONDIDA]` Como tratar o escalonamento de uma ação vencida sem alterar o texto da RN23?

  **Resposta (14/12/2026):** O escalonamento automático entra no MVP. Como as ações ficam no time Fiscal,
  uma administradora aloca a ação para Bianca ou Katiane; o aviso vai para a pessoa responsável
  (destinatário alterado pela D006-16: o aviso vai para as duas administradoras).
  Se não houver responsável disponível, ambas recebem "Alguém precisa pegar essa atividade".
  O canal inicial é a caixa de entrada da aplicação; e-mail fica para uma fase posterior. O prazo
  operacional foi definido como mais de 5 dias úteis completos após o vencimento; fins de semana e
  feriados não contam. A RN23 oficial prevê 2 dias úteis, portanto o prazo de 5 dias é um desvio
  operacional do MVP, embora use a mesma unidade. O alerta é deduplicado por ação e vencimento, com tentativas e
  falhas registradas; não altera o status da ação.

- **D006-04** ✅ **Resolvida**: a própria spec já exige justificativa na aprovação (CA006-01, Princípio 3).

- **D006-05** `[RESPONDIDA]` Tipos e tamanho máximo de arquivo de evidência; prazo de guarda.

  **Resposta:**
  - **Tipos aceitos:** PDF e DOCX. Links externos não são aceitos como evidência no MVP.
  - **Tamanho máximo:** 25 MB por arquivo.
  - **Integridade:** o sistema calcula e guarda o hash SHA-256 de cada arquivo no envio e passa o arquivo por antivírus antes de aceitar. Se o antivírus estiver indisponível, o envio é bloqueado.
  - **Prazo de guarda:** pelo menos 5 anos, alinhado à D001-09, contados da conclusão ou do cancelamento da ação. A IA analisa se há fundamento para prazo maior, considerando a legislação tributária vigente e notícias concretas e verificáveis. A recomendação deve apresentar suas fontes; a decisão final sobre estender a guarda cabe às administradoras.

- **D006-06** ✅ **Resolvida** (documento v1.0): IDs confirmados: RF31, RF32, RF36, RN15, RN23 e RN24.

- **D006-07** `[RESPONDIDA]` O ajuste humano pode desmarcar `requer_juridico`? Proposta dos planos 005 e 006: não; o jurídico só é acrescentado, nunca retirado.

  **Resposta:** O ajuste humano pode acrescentar a indicação de necessidade de análise jurídica, mas não pode retirar uma indicação já existente.

- **D006-08** `[RESPONDIDA]` Decisão de revisão é definitiva? Ação concluída ou cancelada pode ser reaberta? Pode-se concluir direto de `a_fazer`? Proposta: decisão definitiva (correção = novo diagnóstico); concluída e cancelada são finais; concluir direto de `a_fazer` é permitido.

  **Resposta:** A decisão de revisão é definitiva; ações concluídas ou canceladas são finais. É permitido concluir diretamente de `a_fazer`, com a mesma evidência e justificativa exigidas para uma conclusão normal.

- **D006-09** `[RESPONDIDA]` A ação gerada pela RN19 pode ser removida ou cancelada? A spec 005 manda remover duplicidade, o que poderia apagar a ação da regra. Proposta: não pode ser removida; pode ser cancelada com justificativa.

  **Resposta:** A ação gerada pela RN19 não é removida nem apagada. Ao consolidar duplicidades, a ação da RN19 permanece e as duplicadas são unidas a ela, mantendo o histórico.

- **D006-10** `[RESPONDIDA]` O esforço deveria ser por ação (hoje vem um valor por diagnóstico), para o desempate da ordem de início funcionar entre ações do mesmo diagnóstico?

  **Resposta:** Sim. O esforço e sua justificativa são definidos em cada ação de `o_que_fazer`, conforme o schema atualizado da spec 005. O valor agregado `prioridade.esforco` é calculado por código como o maior esforço entre as ações; as ações não herdam um único valor agregado do diagnóstico.

- **D006-11** `[RESPONDIDA]` Um link sozinho vale como evidência?

  **Resposta (14/12/2026):** Não. No MVP, evidências são anexos PDF ou DOCX; links externos não são aceitos.

- **D006-12** `[RESPONDIDA]` Prazo padrão da ação "Submeter ao jurídico". Proposta: 10 dias, editável.

  **Resposta:** O prazo padrão é de 10 dias úteis e pode ser editado. Se a vigência da norma ocorrer antes do fim desse prazo, o prazo padrão passa a ser 2 dias úteis antes da vigência.

- **D006-13** `[RESPONDIDA]` Na ordem de início, uma ação que vence em 1 ou 2 dias pode ficar atrás de outra de maior esforço na mesma janela de 7 dias? Proposta: não; ações que vencem em até 2 dias vêm sempre primeiro.

  **Resposta:** A ordenação principal é definida por regra: ações atrasadas primeiro; em seguida, ações com vencimento em até 2 dias; depois, faixas de prazo de até 30 dias, até 90 dias e acima de 90 dias, com menor esforço primeiro dentro da faixa. A IA pode apresentar uma sugestão explicada, mas não altera nem substitui a ordem definida pelo sistema. Se houver divergência, a interface apresenta a ordem da regra e a sugestão da IA lado a lado, com os motivos, para apoiar a decisão da pessoa.

- **D006-14** `[RESPONDIDA]` A ação "Submeter ao jurídico" pode ser cancelada? A spec diz que não pode ser removida, mas o status `cancelada` permitiria contornar. Proposta: cancelar exige justificativa e fica destacado.

  **Resposta:** Sim, excepcionalmente. A ação não pode ser removida nem apagada do histórico, mas pode ser cancelada com justificativa obrigatória. O cancelamento cria um novo registro de mudança na trilha da ação, com usuário, data/hora, estado anterior, estado novo (`cancelada`), justificativa e referência à decisão, sem alterar os registros anteriores. O usuário pode consultar o histórico completo na tela da ação e ver quem mudou o status e por quê.

  Não é necessária a confirmação da segunda administradora. A ação cancelada continua visível no diagnóstico como "cancelada pelo jurídico" (rótulo substituído por "Jurídico cancelado — ver justificativa" na D006-22), fica destacada no histórico e entra no próximo resumo. Corrigir ou complementar o cancelamento cria uma nova mudança, nunca apaga a anterior.

- **D006-15** `[RESPONDIDA]` Quem é o responsável pela ação gerada pela RN19? A RN19 oficial gera a ação "para TI", mas a §5.2 e a D006-01 restringem o responsável a Bianca ou Katiane e proíbem outras áreas. Proposta: a ação fica atribuída a uma administradora, que acompanha a entrega da TI; a descrição da ação deixa explícito que a execução é da TI.

  **Resposta (15/12/2026):** No caso fica só com a Katiane e a Bianca mesmo; se a decisão precisar de algum intermediário, isso é tratado fora do sistema.

- **D006-16** `[RESPONDIDA]` O escalonamento pode ir para a própria responsável? A RN23 oficial escala ao gestor da área. No MVP o aviso vai para a administradora alocada, que já recebeu o lembrete de D-3, o que funciona como um segundo lembrete. Proposta: confirmar o desvio, ou enviar o aviso para as duas administradoras (responsável e a outra).

  **Resposta (15/12/2026):** Enviar para as duas administradoras.

- **D006-17** `[RESPONDIDA]` O gatilho de impacto ≥ R$ 100 mil da RN14 entra no MVP? O Princípio 2 proíbe valores em R$ no diagnóstico, então não há dado para aplicar o gatilho. Proposta: registrar como fora do MVP, mantendo os demais gatilhos da RN14.

  **Resposta (15/12/2026):** Seguir com a proposta: fora do MVP.

- **D006-18** `[RESPONDIDA]` Qual é a base das faixas de urgência da ordem de início? A spec 005 (D005-03) conta os cortes de 30 e 90 dias até a **vigência da norma**; a §5.6 conta até o **prazo da ação**; a ata pede ordenar "por vigência e esforço". Proposta: na ordem de início das ações, usar o prazo da ação (é o que vence de fato), mantendo a vigência para a prioridade do diagnóstico na spec 005.

  **Resposta (15/12/2026):** Seguir com a proposta: prazo da ação na ordem de início; vigência na prioridade do diagnóstico (spec 005).

- **D006-19** `[RESPONDIDA]` Em que dia útil o escalonamento dispara? "Mais de 5 dias úteis completos de atraso" admite duas leituras. Proposta, com exemplo: ação com prazo na segunda-feira 07/12/2026; os dias úteis completos de atraso são 08, 09, 10, 11 e 14/12; o aviso sai no 6º dia útil, terça-feira 15/12/2026.

  **Resposta (15/12/2026):** Seguir com a proposta: o aviso sai no 6º dia útil após o vencimento.

- **D006-20** `[RESPONDIDA]` O lembrete de 3 dias antes conta dias corridos ou úteis? O escalonamento usa dias úteis. Se D-3 cair em fim de semana ou feriado, o lembrete é antecipado para o dia útil anterior? Observação: o CA006-08 usa prazo em 20/11/2026, feriado nacional (Dia da Consciência Negra). Proposta: dias corridos; se D-3 não for dia útil, enviar no dia útil anterior; trocar o exemplo do CA006-08 por uma data que não seja feriado.

  **Resposta (15/12/2026):** Seguir com a proposta: dias corridos, recuando para o dia útil anterior; exemplo do CA006-08 trocado.

- **D006-21** `[RESPONDIDA]` O que acontece quando as administradoras discordam sobre a suficiência da evidência, ou quando uma delas está ausente? A §5.4 só trata o caso em que as duas acham a evidência insuficiente. Exigir as duas bloqueia a conclusão na ausência de uma delas, o que contrasta com a D006-02 ("basta uma aprovação") e a D006-14 (sem confirmação da segunda administradora). Proposta: sem acordo, a ação permanece aberta e aparece no resumo como "evidência em discussão"; não há substituição por terceiros no MVP.

  **Resposta (15/12/2026):** Para o MVP, o acordo entre as duas é feito fora do sistema.

  **Confirmação (15/12/2026):** Basta anexar a evidência; o acordo fica só fora do sistema. O sistema não exige nem registra a concordância das duas para concluir a ação.

- **D006-22** `[RESPONDIDA]` Ação "Submeter ao jurídico" cancelada: (a) o rótulo "cancelada pelo jurídico" (D006-14) é adequado, já que quem cancela é uma administradora? (b) os contornos continuam como "aguardando jurídico" ou passam a outro estado? Proposta: rótulo "Jurídico cancelado — ver justificativa" e contornos marcados como "sem manifestação do jurídico".

  **Resposta (15/12/2026):** Seguir com a proposta.

- **D006-23** `[RESPONDIDA]` Como é sugerido o responsável na geração de ações? O RF32 oficial exige responsável **e** prazo sugeridos, mas o schema da spec 005 traz só `area_sugerida`. Proposta: sugerir a pessoa responsável pela análise do diagnóstico (§5.1), editável antes da criação; incluir a verificação no CA006-06.

  **Resposta (15/12/2026):** Por padrão, o responsável sugerido é a Bianca, que depois faz a alocação.

- **D006-24** `[RESPONDIDA]` Há antivírus disponível na VM? A §5.4 manda bloquear o envio de evidência quando o antivírus estiver indisponível, e a conclusão exige evidência. Hoje o código da demo não tem antivírus e grava cada arquivo como "sem verificação". Sem antivírus, nenhuma ação pode ser concluída. Proposta: a TI instala um antivírus local e offline na VM (por exemplo, ClamAV) antes de 23/12/2026.

  **Resposta (15/12/2026):** Seguir com a proposta: a TI instala um antivírus local e offline na VM antes de 23/12/2026.

- **D006-25** `[RESPONDIDA]` O que entra até 23/12/2026? Comparado à spec, faltam no código: mudar prazo ou responsável depois de criada a ação (CA006-12, CA006-21), responsável pela análise do diagnóstico (CA006-19), substituição de diagnóstico (CA006-20), pedido de novo diagnóstico para `a_avaliar` (§5.5), recomendação de guarda pela IA (CA006-25) e inclusão de ação nova na geração (§5.2). Além disso, é preciso corrigir o que já existe: responsável única, Bianca sugerida, escalonamento para as duas, lembrete no dia útil anterior e evidência só PDF/DOCX. Proposta: até 23/12, as correções e os três primeiros itens que faltam (mudar prazo/responsável, incluir ação nova, responsável pela análise); substituição, novo diagnóstico e recomendação de guarda logo depois.

  **Resposta (15/12/2026):** Entram até 23/12/2026 as correções e os itens 1 a 4: mudar prazo ou responsável, incluir ação nova na geração, responsável pela análise do diagnóstico e substituição de diagnóstico. O pedido de novo diagnóstico para `a_avaliar` e a recomendação de guarda pela IA ficam para a próxima entrega.

- **D006-26** `[RESPONDIDA]` Mantém o alerta "vence hoje"? O código manda um segundo aviso no dia do vencimento, que a spec não prevê (§5.3 fala só do lembrete D-3, uma única vez, e do escalonamento). Proposta: retirar; a ação vencida já aparece nos resumos diário e semanal.

  **Resposta (15/12/2026):** Seguir com a proposta: não há aviso no dia do vencimento.

- **D006-27** `[RESPONDIDA]` O que fazer com as ações já gravadas na demo? Elas têm executor de outras áreas, evidências por link e tipos de arquivo que a spec não aceita. Proposta: são só dados de demonstração; apagar e recriar a demo com as regras aprovadas.

  **Resposta (15/12/2026):** Apagar as ações da demo e montar uma nova semente com as regras aprovadas.

- **D006-28** `[RESPONDIDA]` *(Com o Vinicius.)* Quando o diagnóstico novo conta como substituição? O formato combinado com o Kaike em 15/12/2026 é o campo `substitui_diagnostico_id`, que aponta para o diagnóstico anterior do mesmo item. A §5.1 não diz se o anterior precisa estar aprovado. Proposta: o campo sempre aponta para o anterior, em qualquer estado; a prioridade na fila, o aviso ao Fiscal e a reavaliação das ações (CA006-20) só valem quando o anterior estava aprovado ou ajustado, que é quando existem ações.

  **Resposta (16/12/2026):** Seguir com a proposta (Vinicius; aplicada nas specs 008 e 009 no commit 6d5f871). O campo sempre aponta para o diagnóstico anterior; a prioridade, a marca na fila e a reavaliação das ações só valem quando o anterior estava aprovado ou ajustado.

- **D006-29** `[RESPONDIDA]` *(Com o Vinicius.)* Quem cria o campo `substitui_diagnostico_id`? Ele fica em `diagnostico.vigente`, `diagnostico.situacao` e no evento `diagnostico.gerado`, e é preenchido na geração do diagnóstico (spec 005). O Vinicius se ofereceu para fazer. Proposta: o Vinicius cria o campo na 005; a T09 da 006 usa o campo para a fila, o aviso e a reavaliação. A T02 da 008 e a T18 da 009 dependem dele.

  **Resposta (16/12/2026):** O Vinicius cria o campo na 005 (migração 0021). A T09 da 006 usa o campo; a T02 da 008 e a T18 da 009 dependem dele, não da T09.

- **D006-30** `[RESPONDIDA]` *(Com o Vinicius.)* O aviso de diagnóstico substituído sai pela 006 ou pela 009? Se sair pelas duas, o Fiscal recebe em dobro.

  **Resposta (16/12/2026):** Só pela 009 (T18). A 006 mostra a prioridade na fila e a marca "substitui diagnóstico anterior" na tela, sem aviso próprio.

- **D006-31** `[RESPONDIDA]` Em qual interface entram as correções da 006 até 23/12/2026? Hoje as telas de revisão e de ações existem duas vezes: nas telas Jinja2 e no React, que passou a ser a interface oficial (ADR-01 revisto, plano 010). As duas repetem as regras antigas da demo (área e pessoa executora, acompanhante, evidência por link). Corrigir as duas dobra o trabalho de tela até o prazo. Proposta: as correções entram só na API e nas telas React; as telas Jinja2 da 006 deixam de receber correções e saem do menu, e o plano da 006 é atualizado para o React.

  **Resposta (16/12/2026):** Seguir a proposta. As correções entram só na API e nas telas React; as telas Jinja2 da 006 não recebem mais correções e saem do menu.

### Decisões operacionais registradas
As administradoras podem alocar cada ação de verificação para si ou para a outra administradora.
Também alocam a pessoa responsável pela análise do diagnóstico. O histórico mostra quem fez cada
alocação, troca ou encerramento, para quem e quando. No MVP, as ações permanecem no time Fiscal.

### Decisão sobre substituição de diagnóstico
Quando um diagnóstico novo substituir outro, ele recebe prioridade e o Fiscal é alertado para
avaliá-lo. As ações ainda abertas associadas ao diagnóstico anterior devem ser reavaliadas.
