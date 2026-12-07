# Spec 006 — Revisão e plano de ação

Status: **rascunho (CHECKPOINT 1)** · Requisitos: RF07, RF31, RF32, RF36, RN12, RN14, RN15, RN16, RN23, RN24 · Semana: 16/11 a 20/11

## 1. Objetivo

Garantir o **humano no circuito**: a administradora aprova, ajusta ou descarta cada
pré-diagnóstico, sempre com justificativa; diagnósticos aprovados viram **ações** com um único
responsável, prazo e status, lembrete 3 dias antes do vencimento e conclusão só com evidência.

## 2. Usuários

- **Administradoras**: revisam diagnósticos, criam/gerem ações, concluem com evidência.
- **Leitura**: consulta o plano.
- **Responsável da ação**: ver D006-01 (só administradoras ou qualquer pessoa da ClearIT).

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

### 5.2 Ações
- Geradas a partir de `o_que_fazer` do diagnóstico **aprovado/ajustado**. A administradora
  confirma, edita, remove ou adiciona ações antes de criá-las.
- Cada ação: descrição, **um único responsável**, prazo (data), **esforço** (`baixo` | `medio` |
  `alto`, herdado do diagnóstico e editável), status, diagnóstico de origem, item normativo de
  origem, fundamento.
- Status: `a_fazer` → `em_andamento` → `concluida`; também `cancelada` (com justificativa).
  Atraso é derivado (`prazo < hoje` e não concluída/cancelada).
- Mudança de prazo ou responsável exige justificativa e é auditada.

### 5.3 Lembretes
- Lembrete **3 dias antes** do prazo, enviado pelo canal de alertas (spec 009) ao responsável.
- Ação vencida e não concluída: alerta de atraso (frequência: ver D006-03).

### 5.4 Conclusão com evidência
- Só conclui com **ao menos uma evidência**: arquivo anexado (PDF, imagem, e-mail exportado,
  planilha) e/ou link, mais descrição.
- Evidências são arquivadas com hash e são imutáveis.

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
  1. atrasadas primeiro;
  2. depois, pelo prazo mais próximo;
  3. com prazos na mesma janela (padrão: 7 dias, parametrizável), a de **maior esforço** primeiro,
     porque precisa de mais tempo para ficar pronta.
- A primeira da lista é marcada **"Comece por aqui"**. Cada ação mostra o motivo da posição
  (ex.: "vence em 12 dias; esforço alto").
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
Quando concluir,
Então o status vira `concluida`, a evidência fica arquivada com hash e a auditoria registra.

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

**CA006-17 — Desempate por esforço** (RF07)
Dado as ações D (esforço alto, vence em 12 dias) e E (esforço baixo, vence em 10 dias), dentro da janela de 7 dias,
Quando o plano de ação for exibido,
Então D aparece antes de E, com o motivo "esforço alto; prazo na mesma janela".

## 7. Fora do escopo

- Integração com ferramentas de tarefas externas (Planner, ClickUp, Jira).
- Workflow de aprovação em múltiplos níveis.
- Envio automático de briefing ao fornecedor.

## 8. Dúvidas em aberto

- **D006-01** `[PROPOSTA — AGUARDA CONFIRMAÇÃO]` O responsável de uma ação pode ser alguém fora do time fiscal (ex.: TI, comercial)? O prompt diz que TI e diretoria **não** recebem alertas no MVP — se o responsável for de outra área, ele recebe o lembrete? — *Documento v1.0: responsáveis podem ser de fiscal, comercial, jurídico ou TI (seção 7), e o alerta alto vai ao responsável da área (RN21). Isso diverge do acordado para o MVP.* — *Ata de 27/10/2026: TI e diretoria não recebem; o plano de ação apoia a comunicação com o fornecedor externo do sistema fiscal; Paulo (formação de preço e contratos) foi citado como área envolvida.*

  **Resposta proposta:** sim, o responsável pode ser de qualquer área, mas no MVP só o time fiscal recebe notificações. Cada ação passa a ter dois campos:
  - **Área/responsável executor:** quem faz a ação (fiscal, comercial, jurídico, TI, fornecedor externo, Paulo etc.). Campo informativo: não recebe alertas nem lembretes do sistema.
  - **Acompanhante fiscal (obrigatório):** pessoa do time fiscal que recebe os lembretes, cobra o executor e registra a evidência.

  **Atenção:** isso altera a RN21 do documento v1.0 para o MVP. A notificação direta a outras áreas fica para versão futura.

- **D006-02** `[PROPOSTA — AGUARDA CONFIRMAÇÃO]` Uma aprovação basta, ou alguns casos (ex.: `requer_juridico = true`) exigem aprovação das duas administradoras? — *Desde 29/10/2026, o jurídico é tratado por ação obrigatória (§5.5); a dúvida sobre exigir duas aprovações continua.*

  **Resposta proposta:** A aplicação funciona exclusivamente com visão e funcionamento do fiscal, a analise do juridico é de decisão presencial com conversas e reuniões e não responsabilidade do sistema. Então, aprovação exclusivamente do fiscal.

- **D006-03** `[RESPONDIDA]` Ação vencida: alerta diário até concluir, ou só entra no resumo diário/semanal? — *Documento v1.0 (RN23): ação vencida é escalada ao gestor da área após 2 dias úteis. Isso diverge do acordado (só o fiscal recebe).*

  **Resposta proposta:**
  - **No dia do vencimento:** alerta individual ao acompanhante fiscal.
  - **Depois disso:** a ação aparece em destaque no resumo diário até ser concluída ou cancelada, sem alertas individuais repetidos.
  - **Após 2 dias úteis vencida:** escalada à outra administradora (Bianca ou Katiane), e não ao gestor da área.

  **Atenção:** isso adapta a RN23 do documento v1.0 ao acordado em ata: mantém a escalada, mas dentro do time fiscal.

- **D006-04** ✅ **Resolvida**: a própria spec já exige justificativa na aprovação (CA006-01, Princípio 3).

- **D006-05** `[RESPONDIDA]` Tipos e tamanho máximo de arquivo de evidência; prazo de guarda.

  **Resposta proposta:**
  - **Tipos aceitos:** PDF, PNG, JPG, DOCX, XLSX, CSV, TXT, EML e MSG (e-mails). Não aceitar executáveis, scripts nem arquivos compactados (ZIP, RAR), para evitar conteúdo que não possa ser verificado.
  - **Tamanho máximo:** 25 MB por arquivo.
  - **Integridade:** o sistema calcula e guarda o hash SHA-256 de cada arquivo no envio e passa o arquivo por antivírus antes de aceitar.
  - **Prazo de guarda:** 5 anos, alinhado à D001-09, contados da conclusão ou do cancelamento da ação. Confirmar com o fiscal se o prazo deve seguir o decadencial tributário (contado a partir do exercício seguinte), que pode ser maior.

- **D006-06** ✅ **Resolvida** (documento v1.0): IDs confirmados: RF31, RF32, RF36, RN15, RN23 e RN24.

- **D006-07** `[RESPONDIDA]` O ajuste humano pode desmarcar `requer_juridico`? Proposta dos planos 005 e 006: não; o jurídico só é acrescentado, nunca retirado.

  **Resposta proposta:** sim, seguir a proposta: o jurídico só é acrescentado, nunca retirado.

- **D006-08** `[RESPONDIDA]` Decisão de revisão é definitiva? Ação concluída ou cancelada pode ser reaberta? Pode-se concluir direto de `a_fazer`? Proposta: decisão definitiva (correção = novo diagnóstico); concluída e cancelada são finais; concluir direto de `a_fazer` é permitido.

  **Resposta proposta:** sim, seguir a proposta. Concluir direto de `a_fazer` exige a mesma evidência e justificativa de uma conclusão normal.

- **D006-09** `[RESPONDIDA]` A ação gerada pela RN19 pode ser removida ou cancelada? A spec 005 manda remover duplicidade, o que poderia apagar a ação da regra. Proposta: não pode ser removida; pode ser cancelada com justificativa.

  **Resposta proposta:** sim, seguir a proposta. Ajuste na spec 005: ao remover duplicidade, a ação da RN19 sempre é a que permanece, e as duplicadas são unidas a ela.

- **D006-10** `[PROPOSTA — AGUARDA DECISÃO TÉCNICA]` O esforço deveria ser por ação (hoje vem um valor por diagnóstico), para o desempate da ordem de início funcionar entre ações do mesmo diagnóstico? Exige mudar o schema da spec 005.

  **Resposta proposta:** sim, o esforço passa a ser por ação, com mudança no schema da spec 005. Até a mudança entrar, cada ação herda o esforço do diagnóstico, e o desempate entre ações do mesmo diagnóstico segue a ordem de criação.

- **D006-11** `[RESPONDIDA]` Um link sozinho (sem arquivo) vale como evidência? Link não tem hash de conteúdo. Proposta: vale, mas o sistema guarda uma cópia da página quando possível.

  **Resposta proposta:** sim, seguir a proposta. O sistema salva uma cópia da página (PDF ou HTML) e guarda o hash dessa cópia. Se a cópia falhar (página com login, removida ou bloqueada), a evidência é aceita com a marca "link sem cópia", visível na revisão.

- **D006-12** `[RESPONDIDA]` Prazo padrão da ação "Submeter ao jurídico". Proposta: 10 dias, editável.

  **Resposta proposta:** 10 dias úteis, editável. Se a vigência da norma vier antes do fim desse prazo, o prazo padrão passa a ser 2 dias úteis antes da vigência.

- **D006-13** `[RESPONDIDA]` Na ordem de início, uma ação que vence em 1 ou 2 dias pode ficar atrás de outra de maior esforço na mesma janela de 7 dias? Proposta: não; ações que vencem em até 2 dias vêm sempre primeiro.

  **Resposta proposta:** Utiliza-se a IA para determinar o nível de urgencia com avaliação entre esforço x tempo. Se em caso da janela que possuir mais dias exigir um tempo e espaço de mais dias exibir as duas atividades mostrando que tem a prioridade de tempo e a prioridade em relação a esforço.

  **Decisão de 30/11/2026:** a avaliação da IA é uma **recomendação**, não uma regra.
  - A ordem de início continua definida por regra (proposta original: ações que vencem em até 2 dias vêm sempre primeiro; depois, urgência e esforço da D005-03).
  - A IA acrescenta uma "Sugestão da IA" com a justificativa (esforço × tempo).
  - Quando a sugestão divergir da ordem da regra, a tela mostra as duas ações lado a lado, indicando qual tem prioridade por prazo e qual tem prioridade por esforço. A pessoa decide (Princípios 2 e 3).

- **D006-14** `[RESPONDIDA]` A ação "Submeter ao jurídico" pode ser cancelada? A spec diz que não pode ser removida, mas o status `cancelada` permitiria contornar. Proposta: cancelar exige justificativa e fica destacado.

  **Resposta:** Sim, excepcionalmente. A ação não pode ser removida nem apagada do histórico, mas pode ser cancelada com justificativa obrigatória. O cancelamento cria um novo registro de mudança na trilha da ação, com usuário, data/hora, estado anterior, estado novo (`cancelada`), justificativa e referência à decisão, sem alterar os registros anteriores. O usuário pode consultar o histórico completo na tela da ação e ver quem mudou o status e por quê.

  Não é necessária a confirmação da segunda administradora. A ação cancelada continua visível no diagnóstico como "cancelada pelo jurídico", fica destacada no histórico e entra no próximo resumo. Corrigir ou complementar o cancelamento cria uma nova mudança, nunca apaga a anterior.
