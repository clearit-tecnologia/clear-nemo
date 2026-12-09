# Spec 006 — Revisão e plano de ação

Status: **rascunho (CHECKPOINT 1)** · Requisitos: RF07, RF31, RF32, RF36, RN12, RN14, RN15, RN16, RN23, RN24 · Semana: 16/11 a 20/11

## 1. Objetivo

Garantir o **humano no circuito**: a administradora aprova, ajusta ou descarta cada
pré-diagnóstico, sempre com justificativa; diagnósticos aprovados viram **ações** com um único
responsável, prazo e status, lembrete 3 dias antes do vencimento e conclusão só com evidência.

## 2. Usuários

- **Administradoras**: revisam diagnósticos, criam/gerem ações, concluem com evidência.
- **Leitura**: consulta o plano.
- **Responsável da ação**: ver D006-01. A ação mantém um único responsável formal, conforme RN23; outras pessoas relacionadas podem ser registradas com seus papéis e histórico, sem alterar a RN.

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| RF31 | Revisão do diagnóstico: aprovar, ajustar ou descartar com justificativa. |
| RF32 | Geração de ações a partir do diagnóstico aprovado, com responsável e prazo sugeridos. |
| RF36 | Plano de ação com responsável, prazo, status e lembrete 3 dias antes do vencimento. |
| RN15 | Nada vira ação sem aprovação do fiscal. A parte "alerta à diretoria" não se aplica ao MVP. |
| RN23 | Ação com um único responsável e prazo. O escalonamento ao gestor após 2 dias úteis não está no MVP (ver D006-03). |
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
- Quando um diagnóstico novo substituir outro, ele recebe prioridade para revisão e o sistema
  alerta o Fiscal sobre a substituição e a necessidade de avaliar o novo diagnóstico.
- As ações ainda abertas relacionadas ao diagnóstico substituído devem ser reavaliadas.

### 5.2 Ações
- Geradas a partir de `o_que_fazer` do diagnóstico **aprovado/ajustado**. A administradora
  confirma, edita, remove ou adiciona ações antes de criá-las.
- Cada ação: descrição, **um único responsável formal**, prazo (data), **esforço** (`baixo` |
  `medio` | `alto`) e justificativa do esforço definidos por ação, status, diagnóstico de origem,
  item normativo de origem e fundamento. O esforço e sua justificativa podem ser editados antes da
  criação da ação. O esforço agregado do diagnóstico é o maior esforço entre suas ações (D006-10).
  Outras pessoas relacionadas à demanda podem ser registradas
  com seu papel, período de participação, autor e data/hora de cada alteração, sem substituir o
  responsável formal (D006-01).
- Status: `a_fazer` → `em_andamento` → `concluida`; também `cancelada` (com justificativa).
  Atraso é derivado (`prazo < hoje` e não concluída/cancelada).
- Mudança de prazo ou responsável exige justificativa e é auditada.

### 5.3 Lembretes
- Lembrete **3 dias antes** do prazo, enviado pelo canal de alertas (spec 009) ao responsável.
- Ação vencida e não concluída: aparece no resumo diário de atrasos e no resumo semanal. Isso é
  um alerta informativo, não um escalonamento automático; qualquer decisão de escalonar exige
  acordo entre Katiane e Bianca (D006-03).

### 5.4 Conclusão com evidência
- Só conclui com **ao menos uma evidência**: arquivo anexado (PDF, imagem, e-mail exportado,
  planilha) e/ou link, mais descrição.
- Evidências são arquivadas com hash e são imutáveis.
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
- A IA pode produzir uma sugestão explicada com base em esforço e tempo, mas não altera a ordem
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
Dado a ação "Submeter ao jurídico" em andamento,
Quando a administradora tentar concluí-la sem anexo,
Então é recusada; com a manifestação anexada, é concluída e os contornos deixam de mostrar "aguardando jurídico".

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

**CA006-21 — Histórico de participantes**
Dada uma ação com pessoas relacionadas,
Quando uma administradora incluir, editar, alocar ou encerrar um vínculo,
Então a tela mostra quem realizou a mudança e quando, preservando as entradas anteriores.

**CA006-22 — Acordo sobre evidência**
Dada uma ação com evidência anexada,
Quando Katiane e Bianca concordarem que a evidência é suficiente,
Então o acordo de ambas é registrado e a ação pode ser concluída; sem esse acordo, a conclusão é recusada.

## 7. Fora do escopo

- Integração com ferramentas de tarefas externas (Planner, ClickUp, Jira).
- Workflow de aprovação em múltiplos níveis.
- Envio automático de briefing ao fornecedor.

## 8. Dúvidas em aberto

- **D006-01** `[RESPONDIDA]` Como registrar pessoas de outras áreas e participantes de uma ação sem alterar as regras vigentes de responsabilidade e notificação?

  **Resposta:** Uma ação mantém um único responsável formal, conforme RN23. Também podem ser registradas outras pessoas relacionadas à demanda — por exemplo, quem participa, executa ou já executou parte do trabalho — com seu papel, área, período de participação e histórico de inclusão ou encerramento do vínculo. Esse registro organiza a participação sem criar responsáveis formais adicionais nem alterar as regras vigentes de notificação. Não incluir fornecedor externo. Nenhuma RN é alterada por esta resposta.

- **D006-02** `[RESPONDIDA]` Uma aprovação basta, ou alguns casos (ex.: `requer_juridico = true`) exigem aprovação das duas administradoras? — *Desde 29/10/2026, o jurídico é tratado por ação obrigatória (§5.5).*

  **Resposta:** A aprovação no sistema é exclusivamente do Fiscal; basta uma aprovação. A análise jurídica e sua decisão acontecem fora do sistema, em conversas e reuniões. Quando `requer_juridico = true`, continua existindo a ação obrigatória "Submeter ao jurídico", conforme §5.5.

- **D006-03** `[RESPONDIDA]` Como tratar o escalonamento de uma ação vencida sem alterar a RN23?

  **Resposta:** O tratamento e qualquer decisão de escalonamento passam pelas administradoras
  Katiane e Bianca, em acordo entre as duas. O acordo pode ocorrer fora do sistema; uma das
  administradoras registra o resultado na auditoria, identificando ambas e a justificativa. Não
  é necessária uma segunda confirmação no sistema. No MVP, esse registro é apenas informativo:
  não executa nem dispara escalonamento ao gestor, que permanece fora do escopo conforme RN23.
  Nenhum texto ou comportamento da RN23 é alterado.

- **D006-04** ✅ **Resolvida**: a própria spec já exige justificativa na aprovação (CA006-01, Princípio 3).

- **D006-05** `[RESPONDIDA]` Tipos e tamanho máximo de arquivo de evidência; prazo de guarda.

  **Resposta:**
  - **Tipos aceitos:** PDF, PNG, JPG, DOCX, XLSX, CSV, TXT, EML e MSG (e-mails). Não aceitar executáveis, scripts nem arquivos compactados (ZIP, RAR), para evitar conteúdo que não possa ser verificado.
  - **Tamanho máximo:** 25 MB por arquivo.
  - **Integridade:** o sistema calcula e guarda o hash SHA-256 de cada arquivo no envio e passa o arquivo por antivírus antes de aceitar.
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

- **D006-11** `[RESPONDIDA]` Um link sozinho (sem arquivo) vale como evidência? Link não tem hash de conteúdo. Proposta: vale, mas o sistema guarda uma cópia da página quando possível.

  **Resposta:** O sistema salva uma cópia da página (PDF ou HTML) e guarda o hash dessa cópia. Se a cópia falhar (página com login, removida ou bloqueada), a evidência é aceita com a marca "link sem cópia", visível na revisão.

- **D006-12** `[RESPONDIDA]` Prazo padrão da ação "Submeter ao jurídico". Proposta: 10 dias, editável.

  **Resposta:** O prazo padrão é de 10 dias úteis e pode ser editado. Se a vigência da norma ocorrer antes do fim desse prazo, o prazo padrão passa a ser 2 dias úteis antes da vigência.

- **D006-13** `[RESPONDIDA]` Na ordem de início, uma ação que vence em 1 ou 2 dias pode ficar atrás de outra de maior esforço na mesma janela de 7 dias? Proposta: não; ações que vencem em até 2 dias vêm sempre primeiro.

  **Resposta:** A ordenação principal é definida por regra: ações atrasadas primeiro; em seguida, ações com vencimento em até 2 dias; depois, faixas de prazo de até 30 dias, até 90 dias e acima de 90 dias, com menor esforço primeiro dentro da faixa. A IA pode apresentar uma sugestão explicada, mas não altera nem substitui a ordem definida pelo sistema. Se houver divergência, a interface apresenta a ordem da regra e a sugestão da IA lado a lado, com os motivos, para apoiar a decisão da pessoa.

- **D006-14** `[RESPONDIDA]` A ação "Submeter ao jurídico" pode ser cancelada? A spec diz que não pode ser removida, mas o status `cancelada` permitiria contornar. Proposta: cancelar exige justificativa e fica destacado.

  **Resposta:** Sim, excepcionalmente. A ação não pode ser removida nem apagada do histórico, mas pode ser cancelada com justificativa obrigatória. O cancelamento cria um novo registro de mudança na trilha da ação, com usuário, data/hora, estado anterior, estado novo (`cancelada`), justificativa e referência à decisão, sem alterar os registros anteriores. O usuário pode consultar o histórico completo na tela da ação e ver quem mudou o status e por quê.

  Não é necessária a confirmação da segunda administradora. A ação cancelada continua visível no diagnóstico como "cancelada pelo jurídico", fica destacada no histórico e entra no próximo resumo. Corrigir ou complementar o cancelamento cria uma nova mudança, nunca apaga a anterior.

### Decisões operacionais registradas
As administradoras podem incluir, editar e encerrar vínculos de participantes e alocar a pessoa
responsável pela análise. O histórico deve mostrar diretamente quem fez cada inclusão, edição,
encerramento ou alocação, com data e hora.

### Decisão sobre substituição de diagnóstico
Quando um diagnóstico novo substituir outro, ele recebe prioridade e o Fiscal é alertado para
avaliá-lo. As ações ainda abertas associadas ao diagnóstico anterior devem ser reavaliadas.
