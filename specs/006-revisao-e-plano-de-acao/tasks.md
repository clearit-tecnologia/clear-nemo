# Tarefas 006 — Revisão e plano de ação

Status: **aprovado; aguardando dependências técnicas** · Spec: 006 (aprovada) · Plano: `plan.md` (aprovado) · Constituição: v1.1 ·
Data: 14/12/2026 · Prazo: até 23/12/2026 ·
demo 01/12: validação demonstrativa, não corresponde à versão final nem ao MVP

**Pré-requisito:** aprovação da spec 006 e do plano 006 atendida. As tarefas continuam bloqueadas
pelas dependências de outras specs, listadas na coluna "Depende de / bloqueio" de cada tarefa.

Gerado a partir das seções 10 e 11 do `plan.md`. Se o plano mudar, regenere este arquivo; não
edite as tarefas à mão sem atualizar o plano (constituição, regra de processo 6).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `006-T00: ...`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- Nenhum teste usa LLM real, portal real, tenant real ou canal real (Teams/e-mail): use os
  adaptadores `fixo`, os servidores falsos e o relógio injetável dos planos 001, 002 e 010.
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.

## Ordem e calendário (do plano)

Um commit por tarefa, em pt-BR, com teste junto. Nada começa antes da aprovação da spec 006 e deste plano.
Prioridade: T00 a T03 primeiro (independentes da 005), depois T04 a T07 assim que o contrato da 005 estiver fixado.
Até 23/12/2026 entram todas as tarefas, exceto T08 e T15, que ficam para a próxima entrega (D006-25).

## Tarefas

### T00 — `revisao.ordem.ordenar()` + testes de unidade e de propriedades
- **Entrega / CA:** 16, 17
- **Testes:**
  - CA006-16 (unidade + integração): `ordenar(A=+30, B=+10, C=-2)`, todas de esforço baixo → C, B, A; C com `comece_por_aqui` e motivo "atrasada há 2 dias; esforço baixo". A tela `/acoes` mostra a mesma ordem.
  - CA006-17 (unidade): A com esforço alto e vencimento em 2 dias aparece antes de B com esforço baixo e vencimento em 5 dias.
  - CA006-18 (unidade + integração): Na mesma faixa de urgência e fora da janela de 2 dias, A (esforço baixo, vence em 12 dias) aparece antes de B (esforço alto, vence em 10 dias); a sugestão de IA é exibida separadamente quando divergir da regra.
  - Propriedades: resultado independente da ordem de entrada; determinístico; atrasadas sempre antes.
- **Depende de / bloqueio:** aprovação formal da spec e do plano; sem dependência técnica.

### T01 — `NNNN_revisao.sql`: tabelas, gatilhos `exigir_aprovacao` e `validar_versao_acao`, visões, `acoes_para_lembrete`; teste de catálogo de imutabilidade
- **Entrega / CA:** base
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** migração da 005 (`diagnostico.*`); antes dela, fixture de teste
- **Numeração:** migrações da 006 na faixa 0024 a 0029 (a 0030 é da 009); passar da 0029 só depois de combinar com o Vinicius

### T02 — `config/revisao.yaml` + carregador validado
- **Entrega / CA:** base
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** D006-05, D006-12 (padrões)

### T03 — Serviço de decisão: aprovar e descartar, auditoria, evento
- **Entrega / CA:** 01, 04
- **Testes:**
  - CA006-01 (integração): POST aprovar sem justificativa → 422 em pt-BR e 0 linhas em `decisao`. Com justificativa → `aprovado`, auditoria com justificativa e evento `revisao.decidida`. Sessão `leitura` → 403 (`REVISAR_DIAGNOSTICO`).
  - CA006-04 (integração): Descartar com justificativa → `descartado`; POST de ações → 409; `historico_item` mostra o descarte.
- **Depende de / bloqueio:** T01

### T04 — Ajuste via `nova_versao_humana` + decisão `ajustado`
- **Entrega / CA:** 02, 03
- **Testes:**
  - CA006-02 (integração): Ajuste de `como_afeta` → versão `humano` com `versao_anterior_id` = versão da IA; decisão `ajustado` aponta para ela; UPDATE na versão da IA → `P0001`; o histórico mostra 2 versões e "Vigente".
  - CA006-03 (integração): Ajuste sem fundamento → 422 com a mensagem da 005; nenhuma versão nem decisão. Variações: trecho não literal; "R$" em `como_afeta`.
- **Depende de / bloqueio:** contrato da 005 §6.1; D006-07

### T05 — Geração de ações: pré-preenchimento, inclusão de ação nova, RN16 obrigatória, RN19 protegida e alocação a Bianca/Katiane
- **Entrega / CA:** 05, 06, 07, 13
- **Testes:**
  - CA006-05 (integração): Diagnóstico aguardando → POST de ações → 409. INSERT direto em `revisao.acao` → `P0002` (gatilho).
  - CA006-06 (integração): Versão aprovada com 3 itens em `o_que_fazer` → GET mostra 3 linhas com prazo = `prazo_sugerido_data`, Bianca como responsável sugerida e esforço/justificativa definidos por ação; edição + POST → 3 ações nº 1 com os respectivos esforços. Uma 4ª linha incluída pela administradora (origem `humano`) é criada com as mesmas regras (§5.2, D006-25).
  - CA006-07 (integração): POST sem responsável ou com pessoa que não seja Bianca/Katiane → 422; cada ação é atribuída a exatamente uma administradora.
  - CA006-13 (integração): `requer_juridico=true` → a linha RN16 aparece sem o botão remover; POST sem ela ou com o texto alterado → 422; cancelamento excepcional posterior é permitido com justificativa e fica na trilha imutável.
- **Depende de / bloqueio:** T03; D006-01, D006-09, D006-10

### T06 — Versões da ação: status, prazo, responsável, esforço e cancelamento auditado
- **Entrega / CA:** 12
- **Testes:**
  - CA006-12 (integração): Reprogramar com justificativa → versão `motivo=prazo`; auditoria com `antes.prazo`, `depois.prazo`, ator e data. Sem justificativa → 422 e CHECK no banco.
  - D006-14 (integração): Cancelamento excepcional da ação RN16 exige justificativa e grava uma nova mudança com autora, data/hora, estados anterior/novo e referência à decisão; registros anteriores permanecem consultáveis.
- **Depende de / bloqueio:** T05; D006-08

### T07 — Evidências PDF/DOCX (`receber_upload`), antivírus fail-closed e conclusão
- **Entrega / CA:** 10, 11, 14, 22, 24
- **Testes:**
  - CA006-10 (integração): Concluir sem evidência → 422. INSERT direto de versão `concluida` → `P0002`.
  - CA006-11/22 (integração): Upload de PDF/DOCX + descrição; uma administradora conclui sem registro de concordância da outra (D006-21); o `sha256` em `nucleo.arquivo` confere com os bytes; antivirus limpo obrigatório; atualização de evidência recusada; auditoria registra upload e conclusão.
  - CA006-14 (integração): Ação RN16 sem PDF/DOCX verificado → concluir recusado. Com arquivo limpo → `concluida`; `juridico_pendente` vazia.
  - CA006-24 (integração): PNG, link ou extensão falsa → recusa; antivírus indisponível ou resultado inconclusivo → upload bloqueado e nenhuma evidência criada.
- **Depende de / bloqueio:** T06; D006-05; antivírus local e offline instalado na VM pela TI (D006-24); contrato de upload da 010

### T08 — Pedido de novo diagnóstico (`a_avaliar`) e substituição priorizada
- **Entrega / CA:** base §5.5. Próxima entrega (D006-25). A substituição (CA006-20) passou para a T09, que entra até 23/12/2026.
- **Testes:** pedido de novo diagnóstico para `a_avaliar` com justificativa, idempotente pela chave do trabalho.
- **Depende de / bloqueio:** `solicitar_novo` da 005

### T09 — Telas React e API de revisão: fila priorizada, alocação da análise, alerta de substituição, histórico, aprovar, ajustar e descartar
- **Entrega / CA:** 01–04, 15, 19–21
- **Testes:**
  - CA006-01 (integração): POST aprovar sem justificativa → 422 em pt-BR e 0 linhas em `decisao`. Com justificativa → `aprovado`, auditoria com justificativa e evento `revisao.decidida`. Sessão `leitura` → 403 (`REVISAR_DIAGNOSTICO`).
  - CA006-02 (integração): Ajuste de `como_afeta` → versão `humano` com `versao_anterior_id` = versão da IA; decisão `ajustado` aponta para ela; UPDATE na versão da IA → `P0001`; o histórico mostra 2 versões e "Vigente".
  - CA006-03 (integração): Ajuste sem fundamento → 422 com a mensagem da 005; nenhuma versão nem decisão. Variações: trecho não literal; "R$" em `como_afeta`.
  - CA006-04 (integração): Descartar com justificativa → `descartado`; POST de ações → 409; `historico_item` mostra o descarte.
  - CA006-15 (integração + a11y): Fila com `baixa_confianca`, `a_avaliar` (com pendências) e contorno de licitação → o HTML contém cada texto e ícone com `aria-label`; axe sem violações A/AA nos dois temas.
  - CA006-19 (integração): Alocação do responsável pela análise registra e exibe quem alocou, para quem e quando.
  - CA006-20 (integração): Diagnóstico novo com `substitui_diagnostico_id` apontando para um aprovado do mesmo item → aparece primeiro na fila, mostra a marca "substitui diagnóstico anterior" e as ações abertas do anterior ficam sinalizadas para reavaliação, sem alteração. A 006 não grava aviso próprio: o aviso ao Fiscal é da 009, T18 (D006-30). Com `substitui_diagnostico_id` nulo, ou apontando para um anterior não aprovado/ajustado → sem prioridade nem marca (D006-28).
  - CA006-21 (integração): Alocação, troca ou encerramento da pessoa responsável pela análise preserva autora, pessoa anterior/nova e data/hora.
- **Interface:** só a API `/api` (`src/painel/web/api/revisao.py`) e as telas React (`Revisao`, `RevisaoDetalhe`, `FormAjustarRevisao`); as telas Jinja2 da 006 não recebem correções e saem do menu (D006-31).
- **Depende de / bloqueio:** T03, T04; base web da 010 (fase A); campo `substitui_diagnostico_id` em `diagnostico.vigente`/`situacao` e no `diagnostico.gerado` (D006-29). A T02 da 008 e a T18 da 009 esperam esta tarefa.

### T10 — Telas React e API de ações: gerar, alocar administradora, plano com ordem de regra e sugestão de IA
- **Entrega / CA:** 06, 07, 12–14, 16, 18, 21, 23
- **Testes:**
  - CA006-06 (integração): Versão aprovada com 3 itens em `o_que_fazer` → GET mostra 3 linhas com prazo = `prazo_sugerido_data`, Bianca como responsável sugerida e esforço/justificativa definidos por ação; edição + POST → 3 ações nº 1 com os respectivos esforços.
  - CA006-07/21 (integração): Cada ação exige exatamente uma administradora responsável; só Bianca ou Katiane são aceitas; troca registra a responsável anterior, nova, autora e data/hora.
  - CA006-12 (integração): Reprogramar com justificativa → versão `motivo=prazo`; auditoria com `antes.prazo`, `depois.prazo`, ator e data. Sem justificativa → 422 e CHECK no banco.
  - CA006-13 (integração): `requer_juridico=true` → a linha RN16 aparece sem o botão remover; POST sem ela ou com o texto alterado → 422; cancelamento excepcional posterior é permitido com justificativa e fica na trilha imutável.
  - CA006-14 (integração): Ação RN16 com evidência só de link → concluir recusado (`exige_anexo`). Com PDF → `concluida`; `juridico_pendente` vazia; a tela do diagnóstico deixa de mostrar "aguardando jurídico".
  - CA006-16 (unidade + integração): `ordenar(A=+30, B=+10, C=-2)`, todas de esforço baixo → C, B, A; C com `comece_por_aqui` e motivo "atrasada há 2 dias; esforço baixo". A tela `/acoes` mostra a mesma ordem.
  - CA006-17/18 (unidade): vencimento em até 2 dias supera esforço; dentro da mesma faixa posterior, menor esforço aparece primeiro e a sugestão da IA permanece separada.
  - CA006-18 (integração): sugestão IA usa apenas IDs de ações abertas existentes, traz motivo por ação e aparece separada; resposta inválida/indisponível não altera `ordenar()`.
- **Interface:** só a API `/api` (`src/painel/web/api/acoes.py`) e as telas React (`GerarAcoes`, `Acoes`, `AcaoDetalhe`, `FormEvidencia`); nenhuma correção nos templates Jinja2 (D006-31).
- **Depende de / bloqueio:** T05–T07, T14

### T11 — `Exportavel` de diagnósticos e ações
- **Entrega / CA:** exportação (010)
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T10 da 010

### T12 — Integração com a 009: lembrete D-3 e escalonamento na caixa de entrada
- **Entrega / CA:** 08, 09, 23. Inclui `revisao.consultas.acoes_para_escalonamento(con, hoje)` em Python (plano §5), chamada pelo `escalonamento.py` da 009.
- **Testes:**
  - `acoes_para_escalonamento` (unidade + integração): uma linha por destinatária (Bianca e Katiane) com ação, prazo, descrição, item, dias úteis de atraso, destinatária, responsável atual (id e nome) e chave `escalonamento:<acao_id>:<prazo>:<destinataria>`; ação concluída ou cancelada não entra.
  - Sem aviso duplicado: o `lembretes.py` da 009 deixa de escalar ação atrasada e de mandar "vence hoje" (D006-26); só o `escalonamento.py` avisa o atraso.
  - CA006-08 (integração (006 + 009)): Ação `em_andamento` com prazo em 27/11/2026; relógio em 24/11 → `acoes_para_lembrete` a devolve; o despachante (009) entrega 1 lembrete; nova execução em 24/11, 25/11 e 27/11 (dia do vencimento) → nenhum novo aviso (D006-26); ação com prazo em 01/12/2026 (D-3 no sábado) → lembrete em 27/11; envio registrado em `alertas.entrega`. Fecha na T17 da 009.
  - CA006-09 (integração): Ação concluída em 22/11, prazo em 27/11; relógio em 24/11 → a função não a devolve; 0 alertas.
  - CA006-23 (integração): prazo em 07/12/2026; relógio em 14/12 → nenhum aviso; relógio em 15/12 (6º dia útil) → Bianca e Katiane recebem um aviso na caixa de entrada indicando a responsável, uma vez por ação, prazo e destinatária. Sem responsável ativo, o aviso traz o texto "Alguém precisa pegar essa atividade". Falha de entrega fica pendente e é reprocessada sem duplicar; e-mail não é enviado no MVP.
- **Depende de / bloqueio:** T17 da 009 (pronta em 16/12/2026); retirada do escalonamento e do "vence hoje" do `lembretes.py` (Vinicius)

### T13 — Acessibilidade (axe, teclado, dois temas) das telas React da 006
- **Entrega / CA:** 15
- **Testes:**
  - CA006-15 (integração + a11y): Fila com `baixa_confianca`, `a_avaliar` (com pendências) e contorno de licitação → o HTML contém cada texto e ícone com `aria-label`; axe sem violações A/AA nos dois temas.
- **Depende de / bloqueio:** T12 da 010

### T14 — Sugestão de ordem por IA
- **Entrega / CA:** 18
- **Testes:** sugestão retorna somente IDs de ações abertas presentes na entrada, com uma justificativa por posição; saída inválida ou serviço indisponível não impede a ordem determinística e mostra aviso de indisponibilidade da sugestão.
- **Depende de / bloqueio:** serviço local de IA (002); T05

### T15 — Recomendação assistida do prazo de guarda *(próxima entrega, D006-25)*
- **Entrega / CA:** 25
- **Testes:** recomendação de prazo superior a 5 anos inclui justificativa e fontes verificáveis; sem fontes válidas, não há recomendação; nenhuma alteração da guarda ocorre sem decisão explícita das administradoras.
- **Depende de / bloqueio:** serviço local de IA (002); T07

### T16 — Nova semente da demo
- **Entrega / CA:** base (D006-27)
- **Testes:** apagar as ações da demo e recriá-las com as regras aprovadas: cada ação com uma única responsável (Bianca ou Katiane), evidências só PDF/DOCX verificadas pelo antivírus, sem links nem outras áreas; a semente roda de novo sem duplicar.
- **Depende de / bloqueio:** T05–T07

## Cobertura dos critérios de aceite

| CA | Tarefas |
| --- | --- |
| CA006-01 | T03, T09 |
| CA006-02 | T04, T09 |
| CA006-03 | T04, T09 |
| CA006-04 | T03, T09 |
| CA006-05 | T05 |
| CA006-06 | T05, T10 |
| CA006-07 | T05, T10 |
| CA006-08 | T12 |
| CA006-09 | T12 |
| CA006-10 | T07 |
| CA006-11 | T07 |
| CA006-12 | T06, T10 |
| CA006-13 | T05, T10 |
| CA006-14 | T07, T10 |
| CA006-15 | T09, T13 |
| CA006-16 | T00, T10 |
| CA006-17 | T00, T10 |
| CA006-18 | T00, T10 |
| CA006-19 | T09 |
| CA006-20 | T09 |
| CA006-21 | T09 |
| CA006-22 | T07 |
| CA006-23 | T12 |
| CA006-24 | T07 |
| CA006-25 | T15 (próxima entrega) |

## Tarefas com dependência ou bloqueio

| Tarefa | Depende de / bloqueio |
| --- | --- |
| T00 | aprovação formal da spec e do plano; sem dependência técnica |
| T01 | migração da 005 (`diagnostico.*`); antes dela, fixture de teste |
| T02 | D006-05, D006-12 (padrões) |
| T03 | T01 |
| T04 | contrato da 005 §6.1; D006-07 |
| T05 | T03; D006-01, D006-09, D006-10 |
| T06 | T05; D006-08 |
| T07 | T06; D006-05; antivírus local e offline na VM (D006-24) |
| T08 | `solicitar_novo` da 005 (próxima entrega, D006-25) |
| T09 | T03, T04; base web da 010 (fase A); campo `substitui_diagnostico_id` (D006-29) |
| T10 | T05–T07 |
| T11 | T10 da 010 |
| T12 | T17 da 009 (pronta); ajuste do `lembretes.py` (Vinicius) |
| T13 | T12 da 010 |
| T14 | T05 do 002; T05 |
| T15 | T05 do 002; T07 (próxima entrega, D006-25) |
| T16 | T05–T07 (D006-27) |
