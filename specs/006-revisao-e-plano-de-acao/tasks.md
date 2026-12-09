# Tarefas 006 — Revisão e plano de ação

Status: **rascunho** · Spec: 006 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026 · Semana prevista na spec: 16/11 a 20/11 ·
demo 01/12: implementado em modo demonstração (ver adendo do plano)

**Pré-requisito:** nenhuma tarefa começa antes da aprovação da spec 006 e do plano 006. As
dependências de outros planos estão na coluna "Depende de / bloqueio" de cada tarefa.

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

## Tarefas

### T00 — `revisao.ordem.ordenar()` + testes de unidade e de propriedades
- **Entrega / CA:** 16, 17
- **Testes:**
  - CA006-16 (unidade + integração): `ordenar(A=+30, B=+10, C=-2)`, todas de esforço baixo → C, B, A; C com `comece_por_aqui` e motivo "atrasada há 2 dias; esforço baixo". A tela `/acoes` mostra a mesma ordem.
  - CA006-17 (unidade): A com esforço baixo e vencimento em 2 dias aparece antes de B com esforço alto e vencimento em 5 dias.
  - CA006-18 (unidade): Na mesma faixa de urgência e fora da janela de 2 dias, menor esforço aparece primeiro; a sugestão de IA é exibida separadamente quando divergir da regra.
  - Propriedades: resultado independente da ordem de entrada; determinístico; atrasadas sempre antes.
- **Depende de / bloqueio:** — (pode começar já)

### T01 — `NNNN_revisao.sql`: tabelas, gatilhos `exigir_aprovacao` e `validar_versao_acao`, visões, `acoes_para_lembrete`; teste de catálogo de imutabilidade
- **Entrega / CA:** base
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** migração da 005 (`diagnostico.*`); antes dela, fixture de teste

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

### T05 — Geração de ações: pré-preenchimento, RN16 obrigatória, RN19 protegida, responsável formal e participantes
- **Entrega / CA:** 05, 06, 07, 13
- **Testes:**
  - CA006-05 (integração): Diagnóstico aguardando → POST de ações → 409. INSERT direto em `revisao.acao` → `P0002` (gatilho).
  - CA006-06 (integração): Versão aprovada com 3 itens em `o_que_fazer` → GET mostra 3 linhas com prazo = `prazo_sugerido_data` e esforço/justificativa definidos por ação; edição + POST → 3 ações nº 1 com os respectivos esforços.
  - CA006-07 (integração): POST sem um responsável formal único → 422. Participantes relacionados podem ser múltiplos e não criam responsabilidades formais adicionais.
  - CA006-13 (integração): `requer_juridico=true` → a linha RN16 aparece sem o botão remover; POST sem ela ou com o texto alterado → 422; cancelamento excepcional posterior é permitido com justificativa e fica na trilha imutável.
- **Depende de / bloqueio:** T03; D006-01, D006-09, D006-10

### T06 — Versões da ação: status, prazo, responsável, esforço e cancelamento auditado
- **Entrega / CA:** 12
- **Testes:**
  - CA006-12 (integração): Reprogramar com justificativa → versão `motivo=prazo`; auditoria com `antes.prazo`, `depois.prazo`, ator e data. Sem justificativa → 422 e CHECK no banco.
  - D006-14 (integração): Cancelamento excepcional da ação RN16 exige justificativa e grava uma nova mudança com autora, data/hora, estados anterior/novo e referência à decisão; registros anteriores permanecem consultáveis.
- **Depende de / bloqueio:** T05; D006-08

### T07 — Evidências (`receber_upload`, link), acordo conjunto das administradoras e conclusão; visão `juridico_pendente`
- **Entrega / CA:** 10, 11, 14, 22
- **Testes:**
  - CA006-10 (integração): Concluir sem evidência → 422. INSERT direto de versão `concluida` → `P0002`.
  - CA006-11/22 (integração): Upload de PDF + descrição; sem os registros de concordância de Katiane e Bianca, concluir é recusado. Com os dois registros, conclui; o `sha256` em `nucleo.arquivo` confere com os bytes; UPDATE em `evidencia` → `P0001`; auditoria registra upload e acordo.
  - CA006-14 (integração): Ação RN16 com evidência só de link → concluir recusado (`exige_anexo`). Com PDF e acordo das duas administradoras → `concluida`; `juridico_pendente` vazia; a tela do diagnóstico deixa de mostrar "aguardando jurídico".
- **Depende de / bloqueio:** T06; D006-05, D006-11

### T08 — Pedido de novo diagnóstico (`a_avaliar`) e substituição priorizada
- **Entrega / CA:** base §5.5, 20
- **Testes:** CA006-20: novo diagnóstico substitui o anterior, recebe prioridade e alerta o Fiscal; ações abertas do anterior ficam sinalizadas para reavaliação, sem alteração automática.
- **Depende de / bloqueio:** `solicitar_novo` da 005

### T09 — Telas de revisão: fila priorizada, responsável pela análise, alerta de substituição, histórico, aprovar, ajustar e descartar
- **Entrega / CA:** 01–04, 15, 19–21
- **Testes:**
  - CA006-01 (integração): POST aprovar sem justificativa → 422 em pt-BR e 0 linhas em `decisao`. Com justificativa → `aprovado`, auditoria com justificativa e evento `revisao.decidida`. Sessão `leitura` → 403 (`REVISAR_DIAGNOSTICO`).
  - CA006-02 (integração): Ajuste de `como_afeta` → versão `humano` com `versao_anterior_id` = versão da IA; decisão `ajustado` aponta para ela; UPDATE na versão da IA → `P0001`; o histórico mostra 2 versões e "Vigente".
  - CA006-03 (integração): Ajuste sem fundamento → 422 com a mensagem da 005; nenhuma versão nem decisão. Variações: trecho não literal; "R$" em `como_afeta`.
  - CA006-04 (integração): Descartar com justificativa → `descartado`; POST de ações → 409; `historico_item` mostra o descarte.
  - CA006-15 (integração + a11y): Fila com `baixa_confianca`, `a_avaliar` (com pendências) e contorno de licitação → o HTML contém cada texto e ícone com `aria-label`; axe sem violações A/AA nos dois temas.
  - CA006-19 (integração): Alocação do responsável pela análise registra e exibe quem alocou, para quem e quando.
  - CA006-20 (integração): Substituição alerta o Fiscal e sinaliza ações abertas para reavaliação, sem alterá-las.
  - CA006-21 (integração): Inclusão, edição, alocação e encerramento de pessoas internas preservam histórico com autora e data/hora; fornecedor externo é recusado.
- **Depende de / bloqueio:** T03, T04; base web da 010 (fase A)

### T10 — Telas de ações: gerar ações, plano com ordem sugerida, histórico e escalonamento auditado
- **Entrega / CA:** 06, 07, 12–14, 16, D006-03
- **Testes:**
  - CA006-06 (integração): Versão aprovada com 3 itens em `o_que_fazer` → GET mostra 3 linhas com prazo = `prazo_sugerido_data` e esforço/justificativa definidos por ação; edição + POST → 3 ações nº 1 com os respectivos esforços.
  - CA006-07 (integração): POST sem o responsável formal único → 422. Unidade: campos de participantes relacionados não criam nem substituem o responsável formal definido pela RN23.
  - CA006-12 (integração): Reprogramar com justificativa → versão `motivo=prazo`; auditoria com `antes.prazo`, `depois.prazo`, ator e data. Sem justificativa → 422 e CHECK no banco.
  - CA006-13 (integração): `requer_juridico=true` → a linha RN16 aparece sem o botão remover; POST sem ela ou com o texto alterado → 422; cancelamento excepcional posterior é permitido com justificativa e fica na trilha imutável.
  - CA006-14 (integração): Ação RN16 com evidência só de link → concluir recusado (`exige_anexo`). Com PDF e acordo das duas administradoras → `concluida`; `juridico_pendente` vazia; a tela do diagnóstico deixa de mostrar "aguardando jurídico".
  - CA006-16 (unidade + integração): `ordenar(A=+30, B=+10, C=-2)`, todas de esforço baixo → C, B, A; C com `comece_por_aqui` e motivo "atrasada há 2 dias; esforço baixo". A tela `/acoes` mostra a mesma ordem.
  - CA006-17/18 (unidade): vencimento em até 2 dias supera esforço; dentro da mesma faixa posterior, menor esforço aparece primeiro e a sugestão da IA permanece separada.
  - D006-03 (integração): após acordo entre Katiane e Bianca fora do sistema, uma administradora pode registrar a anotação informativa, identificando ambas e a justificativa; não exige segunda confirmação, não altera status nem RN23 e não dispara escalonamento ao gestor no MVP. Alerta de atraso, sozinho, não registra acordo nem escalonamento.
- **Depende de / bloqueio:** T05–T07

### T11 — `Exportavel` de diagnósticos e ações
- **Entrega / CA:** exportação (010)
- **Testes:** testes de base do plano §10 ligados a esta entrega.
- **Depende de / bloqueio:** T10 da 010

### T12 — Integração do lembrete com a 009 (teste ponta a ponta com canais falsos)
- **Entrega / CA:** 08, 09
- **Testes:**
  - CA006-08 (integração (006 + 009)): Ação `em_andamento` com prazo em 20/11/2026; relógio em 17/11 → `acoes_para_lembrete` a devolve; o despachante (009) entrega 1 lembrete; nova execução em 17/11 e 18/11 → nenhum novo; envio registrado em `alertas.entrega`. Fecha na T11 da 009.
  - CA006-09 (integração): Ação concluída em 15/11; relógio em 17/11 → a função não a devolve; 0 alertas.
- **Depende de / bloqueio:** T11 da 009

### T13 — Acessibilidade (axe, teclado, dois temas) das telas novas
- **Entrega / CA:** 15
- **Testes:**
  - CA006-15 (integração + a11y): Fila com `baixa_confianca`, `a_avaliar` (com pendências) e contorno de licitação → o HTML contém cada texto e ícone com `aria-label`; axe sem violações A/AA nos dois temas.
- **Depende de / bloqueio:** T12 da 010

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
| CA006-20 | T08, T09 |
| CA006-21 | T09 |
| CA006-22 | T07 |

## Tarefas com dependência ou bloqueio

| Tarefa | Depende de / bloqueio |
| --- | --- |
| T00 | — (pode começar já) |
| T01 | migração da 005 (`diagnostico.*`); antes dela, fixture de teste |
| T02 | D006-05, D006-12 (padrões) |
| T03 | T01 |
| T04 | contrato da 005 §6.1; D006-07 |
| T05 | T03; D006-01, D006-09, D006-10 |
| T06 | T05; D006-08 |
| T07 | T06; D006-05, D006-11 |
| T08 | `solicitar_novo` da 005 |
| T09 | T03, T04; base web da 010 (fase A) |
| T10 | T05–T07 |
| T11 | T10 da 010 |
| T12 | T11 da 009 |
| T13 | T12 da 010 |
