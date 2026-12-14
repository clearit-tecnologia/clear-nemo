# Spec 006 — Revisão e plano de ação

Status: **aprovada em 14/12/2026** · Requisitos: RF07, RF31, RF32, RF36, RN12, RN14, RN15, RN16, RN23, RN24 · Semana: 16/11 a 20/11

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
| RF32 | Geração de ações a partir do diagnóstico aprovado, com responsável e prazo sugeridos. |
| RF36 | Plano de ação com responsável, prazo, status e lembrete 3 dias antes do vencimento. |
| RN15 | Nada vira ação sem aprovação do fiscal. A parte "alerta à diretoria" não se aplica ao MVP. |
| RN23 | Ação com um único responsável e prazo. A RN23 oficial prevê escalonamento após 2 dias úteis; no MVP, o aviso será enviado depois de transcorridos 5 dias úteis completos desde o vencimento. Fins de semana e feriados não contam, conforme o calendário útil compartilhado. O prazo de 5 dias é uma decisão operacional do MVP e diverge dos 2 dias úteis oficiais; o texto da RN23 permanece inalterado (D006-03). |
| RN24 | Ação só é concluída com evidência anexada. |
| RN12 | Diagnóstico `a_avaliar` aparece com as pendências e permite pedir novo diagnóstico (§5.5). |
| RF07 | Ordem sugerida de início das ações por prazo e esforço, indicando por onde começar (pedido do Fiscal na ata de 27/10/2026; §5.6). |
| RN14 | Diagnóstico de baixa confiança e contorno com contrato ou licitação aparecem destacados na revisão (§5.5). |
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
  alerta o Fiscal sobre a substituição e a necessidade de avaliar o novo diagnóstico.
- As ações ainda abertas relacionadas ao diagnóstico substituído devem ser reavaliadas.

### 5.2 Ações
- Geradas a partir de `o_que_fazer` do diagnóstico **aprovado/ajustado**. A administradora
  confirma, edita, remove ou adiciona ações antes de criá-las.
- Cada ação: descrição, **uma única administradora responsável** (Bianca ou Katiane), prazo (data), **esforço** (`baixo` |
  `medio` | `alto`) e justificativa do esforço definidos por ação, status, diagnóstico de origem,
  item normativo de origem e fundamento. O esforço e sua justificativa podem ser editados antes da
  criação da ação. O esforço agregado do diagnóstico é o maior esforço entre suas ações (D006-10).
  No MVP, as ações de verificação permanecem no time Fiscal; não são alocadas a pessoas de outras
  áreas nem a fornecedores. Inclusão, troca e encerramento da alocação ficam no histórico.
- Status: `a_fazer` → `em_andamento` → `concluida`; também `cancelada` (com justificativa).
  Atraso é derivado (`prazo < hoje` e não concluída/cancelada).
- Mudança de prazo ou responsável exige justificativa e é auditada.

### 5.3 Lembretes
- Lembrete **3 dias antes** do prazo, enviado pelo canal de alertas (spec 009) ao responsável.
- Ação aberta com mais de 5 dias úteis completos de atraso é escalonada automaticamente pela caixa de
  entrada da aplicação ao responsável alocado. Fins de semana e feriados não contam. Se não houver responsável
  disponível, Bianca e Katiane recebem o aviso "Alguém precisa pegar essa atividade". O e-mail
  fica para uma fase posterior. O envio é único por ação e vencimento; falhas e novas tentativas
  ficam registradas pela spec 009 (D006-03).
- Ação vencida também aparece nos resumos diário e semanal.

### 5.4 Conclusão com evidência
- Só conclui com **ao menos uma evidência**: arquivo PDF ou DOCX anexado, com descrição.
- O arquivo precisa passar pelo antivírus antes de ser aceito. Se o antivírus estiver
  indisponível ou não confirmar a verificação, o envio é bloqueado; não há aceitação silenciosa
  nem modo de bypass no MVP.
- Evidências são arquivadas com hash e são imutáveis.
- Links externos não são aceitos como evidência no MVP.
- A guarda mínima é de 5 anos. A IA pode recomendar prazo superior com fontes verificáveis; as
  administradoras tomam a decisão final, e a recomendação não altera a guarda automaticamente.
- As administradoras (Katiane e Bianca) avaliam em conjunto se a evidência é suficiente. Se
  ambas concordarem que não é suficiente, a ação permanece aberta e a evidência precisa ser
  complementada; a avaliação e o acordo ficam registrados na auditoria. A conclusão exige o
  registro do acordo das administradoras de que a evidência é suficiente.

### 5.5 Destaques da revisão e jurídico obrigatório (RN12, RN14, RN16)
- Na fila de revisão, recebem destaque (texto e ícone, não só cor): diagnóstico `baixa_confianca`;
  contorno com `contrato` ou `licitacao`; diagnóstico `a_avaliar`, com as pendências.
- Diagnóstico com `requer_juridico = true` mostra o aviso "Exige manifestação do jurídico" e os
  contornos que motivaram (spec 005 §5.9).
- Ao gerar as ações desse diagnóstico, o sistema inclui a ação **"Submeter ao jurídico: <contornos>"**,
  que **não pode ser removida**. Ela segue as regras das demais ações (responsável único, prazo,
  lembrete) e só é concluída com a manifestação do jurídico anexada como evidência (RN24).
- Até essa ação ser concluída, os contornos que a motivaram aparecem como "aguardando jurídico".
- Diagnóstico `a_avaliar`: a administradora pode pedir novo diagnóstico do item quando a
  informação faltante chegar; o novo segue o fluxo do §5.1.

### 5.6 Ordem sugerida de início (RF07)
- O plano de ação mostra as ações abertas (`a_fazer` e `em_andamento`) numa **ordem sugerida de
  início**, calculada por código e explicável:
  1. ações atrasadas primeiro, ordenadas pela data de vencimento mais antiga;
  2. ações que vencem em até 2 dias em seguida, antes das que vencem depois desse prazo,
     independentemente do esforço;
  3. para as demais ações, urgência por proximidade do prazo: até 30 dias, de 31 a 90 dias e
     acima de 90 dias ou sem data;
  4. dentro da mesma faixa de urgência, menor esforço primeiro; em empate, prazo mais próximo e
     ordem de criação.
- No MVP, a IA também produz uma sugestão explicada com base nas ações abertas, esforço e prazo,
  mas não altera a ordem
  determinada pelas regras. Se divergir, a tela mostra a ordem do sistema e a sugestão da IA lado
  a lado, com os motivos; a decisão de trabalho continua humana.
- A primeira ação da ordem do sistema é marcada **"Comece por aqui"**. Cada ação mostra o motivo
  da posição. A ordem é recalculada quando prazo, esforço ou status muda e na virada do dia.
- A ordem é recalculada a cada mudança de prazo, esforço ou status e na virada do dia.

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
Então vê três ações pré-preenchidas com prazo sugerido, que pode editar antes de criar.

**CA006-07 — Responsável único** (RN23)
Dado uma ação sendo criada,
Quando forem informados dois responsáveis ou nenhum,
Então a criação é recusada.

**CA006-08 — Lembrete** (RF36)
Dado uma ação `em_andamento` com prazo em 20/11/2026,
Quando chegar 17/11/2026,
Então o responsável recebe o lembrete uma única vez, e o envio é registrado.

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
Quando Katiane e Bianca registrarem acordo de que a evidência é suficiente e a ação for concluída,
Então o status vira `concluida`, a evidência fica arquivada com hash e a auditoria registra; sem o acordo das duas, a conclusão é recusada.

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
Então é recusada; com a manifestação anexada e aceita pelas duas administradoras, é concluída e os contornos deixam de mostrar "aguardando jurídico".

**CA006-15 — Destaques da revisão** (RN12, RN14)
Dado diagnósticos `baixa_confianca`, `a_avaliar` e com contorno de licitação na fila,
Quando a administradora abrir a revisão,
Então cada um aparece com o destaque correspondente em texto e ícone.

**CA006-16 — Ordem por prazo** (RF07)
Dado as ações abertas A (vence em 30 dias), B (vence em 10 dias) e C (atrasada), todas de esforço baixo,
Quando o plano de ação for exibido,
Então a ordem é C, B, A, e C aparece com "Comece por aqui" e o motivo.

**CA006-17 — Prazo de até 2 dias tem prioridade** (RF07)
Dadas duas ações abertas, A (esforço baixo, vence em 2 dias) e B (esforço alto, vence em 5 dias),
Quando o plano de ação for exibido,
Então A aparece antes de B, ainda que B tenha maior esforço, e os motivos deixam claras as prioridades por prazo e esforço.

**CA006-18 — Menor esforço dentro da mesma faixa de urgência** (RF07)
Dadas duas ações abertas na mesma faixa de urgência e fora da janela de 2 dias, A (esforço baixo, vence em 10 dias) e B (esforço alto, vence em 12 dias),
Quando o plano de ação for exibido,
Então A aparece antes de B pela regra, e a tela pode apresentar a sugestão da IA separadamente caso ela recomende outra ordem.

**CA006-19 — Alocação do responsável pela análise**
Dado um diagnóstico aguardando revisão,
Quando uma administradora alocar uma pessoa responsável pela análise,
Então a alocação fica visível e o histórico registra quem alocou, para quem e quando.

**CA006-20 — Substituição de diagnóstico**
Dado um diagnóstico novo que substitui outro com ações ainda abertas,
Quando o sistema registrar a substituição,
Então o novo diagnóstico recebe prioridade e gera um aviso ao Fiscal; as ações abertas do diagnóstico anterior são sinalizadas para reavaliação e não são alteradas automaticamente.

**CA006-21 — Histórico de alocação da ação**
Dada uma ação atribuída a Bianca ou Katiane,
Quando uma administradora alocar, trocar ou encerrar a alocação,
Então o sistema preserva o histórico com autora, responsável anterior/nova e data/hora; a ação vigente permanece atribuída a uma única administradora.

**CA006-22 — Acordo sobre evidência**
Dada uma ação com evidência anexada,
Quando Katiane e Bianca concordarem que a evidência é suficiente,
Então o acordo de ambas é registrado e a ação pode ser concluída; sem esse acordo, a conclusão é recusada.

**CA006-23 — Escalonamento automático para a administradora responsável** (RN23)
Dada uma ação aberta com mais de 5 dias úteis completos de atraso,
Quando a rotina da 009 processar os escalonamentos,
Então a administradora alocada recebe um aviso na caixa de entrada da aplicação, uma única vez para aquele vencimento; fins de semana e feriados não contam e a entrega fica registrada.
Se não houver responsável disponível, Bianca e Katiane recebem "Alguém precisa pegar essa atividade".

**CA006-24 — Upload verificado e tipos permitidos** (D006-05)
Dado um arquivo que não seja PDF ou DOCX, ou um antivírus indisponível,
Quando a usuária tentar anexá-lo,
Então o envio é recusado e nenhuma evidência é aceita.

**CA006-25 — Recomendação de prazo de guarda**
Dada uma evidência com guarda mínima de 5 anos,
Quando a IA recomendar prazo superior,
Então apresenta recomendação e fontes verificáveis para decisão das administradoras, sem alterar automaticamente a política de guarda.

## 7. Fora do escopo

- Integração com ferramentas de tarefas externas (Planner, ClickUp, Jira).
- Workflow de aprovação em múltiplos níveis.
- Envio automático de briefing ao fornecedor.

## 8. Dúvidas em aberto

- **D006-01** `[RESPONDIDA]` Quem pode receber e alocar ações de verificação?

  **Resposta (14/12/2026):** As ações de verificação permanecem no time Fiscal. Uma administradora pode alocar cada ação para Bianca ou Katiane, inclusive para si mesma. A pessoa alocada é a responsável única da ação, preservando a RN23; a alocação e suas alterações ficam auditadas. Não incluir responsáveis de outras áreas ou fornecedores.

- **D006-02** `[RESPONDIDA]` Uma aprovação basta, ou alguns casos (ex.: `requer_juridico = true`) exigem aprovação das duas administradoras? — *Desde 29/10/2026, o jurídico é tratado por ação obrigatória (§5.5).*

  **Resposta:** A aprovação no sistema é exclusivamente do Fiscal; basta uma aprovação. A análise jurídica e sua decisão acontecem fora do sistema, em conversas e reuniões. Quando `requer_juridico = true`, continua existindo a ação obrigatória "Submeter ao jurídico", conforme §5.5.

- **D006-03** `[RESPONDIDA]` Como tratar o escalonamento de uma ação vencida sem alterar o texto da RN23?

  **Resposta (14/12/2026):** O escalonamento automático entra no MVP. Como as ações ficam no time Fiscal,
  uma administradora aloca a ação para Bianca ou Katiane; o aviso vai para a pessoa responsável.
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

  Não é necessária a confirmação da segunda administradora. A ação cancelada continua visível no diagnóstico como "cancelada pelo jurídico", fica destacada no histórico e entra no próximo resumo. Corrigir ou complementar o cancelamento cria uma nova mudança, nunca apaga a anterior.

### Decisões operacionais registradas
As administradoras podem alocar cada ação de verificação para si ou para a outra administradora.
Também alocam a pessoa responsável pela análise do diagnóstico. O histórico mostra quem fez cada
alocação, troca ou encerramento, para quem e quando. No MVP, as ações permanecem no time Fiscal.

### Decisão sobre substituição de diagnóstico
Quando um diagnóstico novo substituir outro, ele recebe prioridade e o Fiscal é alertado para
avaliá-lo. As ações ainda abertas associadas ao diagnóstico anterior devem ser reavaliadas.
