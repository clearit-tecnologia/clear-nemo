# Tarefas 003 — Perfil Fiscal, Mapa de Benefícios e tabelas de referência

Status: **implementada pela CLI (26/11/2026); telas aguardam a 010** · Spec: 003 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026

**Pré-requisito:** nenhuma tarefa começa antes da aprovação da spec 003 e do plano 003. Depende da
base do plano 001 (T02, T05), da `GuardaPrivacidade` do plano 002 (T05) e, para as telas, da fase A
do plano 010 (T01 a T06).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `003-T06: serviço de carga de CSV`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- Fixtures só com dados fictícios. Nenhum CNPJ, razão social ou município das fixtures pode aparecer
  em log, auditoria, evento ou prompt.
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.
- `[P]` = pode ser feita em paralelo com outras `[P]` da mesma fase, com as dependências prontas.

Dias úteis da semana: 30/10, 03, 04, 05 e 06/11 (02/11 é feriado de Finados).

## Fase 1 — Perfil Fiscal e base (30/10 e 03/11)

### T00 — Migração `referencia`
- **Status:** ✅ feita (migração 0010; carga como proposta + `carga_aprovacao`, adendo de 26/11)
- **Entregas:** `NNNN_referencia.sql` com as tabelas e visões do plano §5 (perfil, Mapa, sugestões,
  cargas, linhas, erros), todas imutáveis; CHECKs de justificativa e de status do Mapa.
- **Testes:** integração — teste de catálogo cobre todas as tabelas `referencia.*`; UPDATE, DELETE e
  TRUNCATE recusados, inclusive como dono.
- **Depende de:** plano 001 T02 e T05; plano 010 T00 (colunas da auditoria).

### T01 — Modelo do perfil e versão 0 `[P]`
- **Status:** ✅ feita (semente v0 em rascunho: `aprovado_pelo_fiscal: false` até D003-04/D003-10)
- **Entregas:** modelo pydantic do Perfil Fiscal (`extra="forbid"`, regras do plano §5.1);
  `config/perfil_fiscal.v0.yaml`; comando `painel referencia semear` (perfil), idempotente e que
  recusa semente alterada depois de aplicada; serviço `migrar` do Compose roda a semente.
- **Testes:** unidade — documentos inválidos geram mensagens em pt-BR com o caminho do campo
  (CA003-04); integração — CA003-01 (versão 0 criada uma única vez, auditoria `sistema`).
- **CA:** CA003-01, CA003-04 (unidade).
- **Depende de:** T00.
- **Bloqueio:** conteúdo da semente de produção depende de **D003-04** e **D003-10**; o código não
  espera.

### T02 — Edição do perfil e leitor real
- **Status:** ✅ feita (`painel perfil mostrar|exportar|editar`; edição só por administradora)
- **Entregas:** serviço `perfil.nova_versao` (justificativa obrigatória, controle otimista por
  `numero_base`, auditoria antes/depois, evento `perfil.nova_versao`); `LeitorPerfil` real; CLI
  `painel perfil mostrar|editar|exportar`; teste de contrato rodando contra o leitor real e o falso da
  spec 002.
- **Testes:** integração — CA003-03 (versão N+1, auditoria com justificativa, leitor devolve N+1;
  `numero_base` antigo é recusado), CA003-04 (edição inválida não muda a vigente), CA003-16
  (sem justificativa é recusada pelo serviço e pelo CHECK), parte de serviço de CA003-02 (contexto
  `leitura` recusado).
- **CA:** CA003-02 (serviço), CA003-03, CA003-04, CA003-16.
- **Depende de:** T01; plano 010 T05 (`registrar`). Sem ela, usa a auditoria do 001 com `--ator`.

### T03 — CNPJ numérico e alfanumérico `[P]`
- **Status:** ✅ feita
- **Entregas:** `painel.referencia.cnpj` (normalização, validação e dígitos verificadores dos dois
  formatos); extensão da `GuardaPrivacidade` do plano 002 para reconhecer o formato alfanumérico;
  gerador determinístico de CNPJs fictícios válidos para as fixtures.
- **Testes:** unidade — tabela de casos (DV certo e errado, com e sem máscara, alfanumérico, todos os
  dígitos iguais), incluindo exemplos oficiais da Receita; a guarda barra os dois formatos.
- **CA:** parte de CA003-09.
- **Depende de:** plano 002 T05.

### T04 — Fixtures fictícias `[P]`
- **Status:** ✅ feita
- **Entregas:** os CSVs do plano §7 (válidos, com pendências, em Windows-1252 com `;`, cabeçalho
  errado, DV errado, regime fora do domínio), gerados pelo gerador da T03.
- **Depende de:** T03.

### T05 — Leitor do contrato CSV
- **Status:** ✅ feita
- **Entregas:** detecção de codificação (UTF-8 estrito com ou sem BOM, senão Windows-1252) e de
  separador (`;` ou `,` pelo cabeçalho do contrato); cabeçalho exato; validação por linha (CNPJ,
  enumerados com vazio aceito, UF, percentual com vírgula ou ponto, duplicidade, número de colunas);
  limites de tamanho e de linhas; erros por linha sem repetir o CNPJ.
- **Testes:** unidade — CA003-09, CA003-10 e CA003-11 no nível do leitor; detecção nos quatro
  formatos.
- **CA:** CA003-09, 10, 11 (unidade).
- **Depende de:** T03.
- **Bloqueio:** D003-02 e D003-03 (suposições do plano; não bloqueiam).

### T06 — Serviço de carga
- **Status:** ✅ feita, com a T06b do adendo (`painel referencia carregar|cargas|decidir`)
- **Entregas:** original em `nucleo.arquivo`; carga, linhas aceitas e erros numa transação;
  auditoria `upload` só com tabela, hash e contagens; evento `referencia.carga_recebida` / `referencia.carga_decidida`; aviso de
  queda grande de registros; CLI `painel referencia carregar|cargas`.
- **Testes:** integração — CA003-08 (20 linhas, hash, autor e data; auditoria sem CNPJ), CA003-09
  (linha rejeitada com número, coluna e motivo), CA003-10 (carga inteira rejeitada, vigente
  inalterada), CA003-11 (regime fora do domínio com valores permitidos), CA003-15 (arquivo "real"
  sintético em `;` e Windows-1252 substitui as fixtures sem mudança de configuração).
- **CA:** CA003-08, 09, 10, 11, 15.
- **Depende de:** T00, T05; plano 010 T05 (`receber_upload`), ou leitura direta do arquivo pela CLI.
- **Bloqueio:** D003-01 (substituir é a suposição; mesclar muda só a visão).

## Fase 2 — Referências, resumo e Mapa (04 e 05/11)

### T07 — Porta `FonteReferencia` e pendências
- **Status:** ✅ feita (`FonteReferencia` com tabelas e API fictícia; `painel referencia pendencias`)
- **Entregas:** porta `FonteReferencia` com as implementações `tabelas` e `api_ficticia` (servidor
  HTTP falso); configuração `PAINEL_REFERENCIA_FONTE` (`api_ficticia` não sobe em produção);
  pendências calculadas em código sobre a porta; CLI `painel referencia pendencias`.
- **Testes:** integração — CA003-12 (5 pendências; somem com a carga corrigida), CA003-14 (resumo e
  pendências iguais com as duas implementações; teste de importação garante que resumo, pendências e
  telas não importam o CSV direto).
- **CA:** CA003-12, CA003-14.
- **Depende de:** T06.

### T08 — Resumo agregado `[P]`
- **Status:** ✅ feita (k = 3 por configuração; D003-09 ainda aberta)
- **Entregas:** `ResumoReferencia` tipado (só enums, inteiros e percentuais), `como_texto()`
  determinístico, supressão de contagens pequenas, CLI `painel referencia resumo`.
- **Testes:** integração — CA003-13 (nenhum CNPJ, com ou sem máscara, nenhuma razão social e nenhum
  município das fixtures no texto nem no JSON; contagem pequena vira "menos de 3"; a
  `GuardaPrivacidade` aceita o texto; o modelo não tem campo de texto livre).
- **CA:** CA003-13.
- **Depende de:** T07.
- **Bloqueio:** D003-08 e D003-09 (suposições; não bloqueiam).

### T09 — Mapa de Benefícios `[P]`
- **Status:** ✅ feita (semente com os 4 benefícios ZF; cadastro por administradora; `painel mapa listar|status`)
- **Entregas:** semente `config/mapa_beneficios.v0.yaml`; serviço de mudança de status (evidência de
  item oficial com trecho conferido no texto extraído, justificativa, substituto existente ou novo na
  mesma transação, sem ciclo, volta a `em_duvida` só com justificativa); visão `mapa_revisao`;
  eventos `mapa.*`; CLI `painel mapa listar|status`.
- **Testes:** integração — CA003-05 (4 benefícios `em_duvida`, revisão 4), CA003-06 (sem evidência,
  com item complementar ou com trecho inexistente → recusa; com evidência oficial → versão 2 e
  auditoria), CA003-17 (substituto obrigatório; substituto novo criado na mesma transação;
  autossubstituição e ciclo recusados).
- **CA:** CA003-05, CA003-06, CA003-17.
- **Depende de:** T00; plano 002 T08 (texto extraído) para a conferência do trecho.
- **Bloqueio:** D003-05 e D003-06 (só a semente); D003-11 (sem a extração, aceita com marca
  `sem_extracao`).

### T10 — Sugestões da IA
- **Status:** ✅ feita (`painel mapa decidir`)
- **Entregas:** `registrar_sugestao` (interface usada pela spec 005), `decidir` (aceitar abre a
  mudança de status já preenchida, ainda com evidência e justificativa; recusar exige
  justificativa), visão de sugestões pendentes, CLI `painel mapa sugestoes|decidir`.
- **Testes:** integração — CA003-07 (sugestão não muda o status; aparece pendente; código inexistente
  → erro; recusa tira da lista sem mudar o status).
- **CA:** CA003-07.
- **Depende de:** T09.

## Fase 3 — Telas e fechamento (05 e 06/11)

**Ponto de decisão em 04/11:** se as tarefas T01 a T06 do plano 010 não estiverem prontas, as T11 a
T13 vão para 16 a 20/11 e a 003 é aceita pela CLI nesta semana (plano, ADR-32).

### T11 — Telas do Perfil
- **Status:** ✅ 20/12/2026: Perfil, Mapa, Referências e Auditoria migrados para React; Jinja2 removido do servidor (ADR-100); antes, ⏸ bloqueada pela fase A da 010 e entregue pela CLI (ADR-32)
- **Entregas:** visão do perfil, edição por seção (empresa, operações, temas, exclusões, trilha
  Zona Franca), histórico com diff antes/depois; tudo com `exige`, CSRF e `numero_base`.
- **Testes:** integração — CA003-02 na web (sessão `leitura` → 403, nenhuma versão nova, auditoria),
  CA003-03, CA003-04 e CA003-16 pela tela.
- **CA:** CA003-02, 03, 04, 16 (web).
- **Depende de:** T02; plano 010 T01 a T06.

### T12 — Telas do Mapa `[P]`
- **Status:** ✅ 20/12/2026: Perfil, Mapa, Referências e Auditoria migrados para React; Jinja2 removido do servidor (ADR-100); antes, ⏸ bloqueada pela fase A da 010 e entregue pela CLI (ADR-32)
- **Entregas:** lista, histórico por benefício, mudança de status com busca de item oficial como
  evidência, cadastro de substituto, fila de sugestões.
- **Testes:** integração — CA003-05, 06, 07 e 17 pela tela.
- **CA:** CA003-05, 06, 07, 17 (web).
- **Depende de:** T10; plano 010 T01 a T06.

### T13 — Telas das referências `[P]`
- **Status:** ✅ 20/12/2026: Perfil, Mapa, Referências e Auditoria migrados para React; Jinja2 removido do servidor (ADR-100); antes, ⏸ bloqueada pela fase A da 010 e entregue pela CLI (ADR-32)
- **Entregas:** upload, histórico e relatório das cargas, vigentes, pendências, resumo agregado e
  data da carga vigente; registro dos `Exportavel` (cargas com `VER`; clientes, fornecedores e
  pendências com `VER_REFERENCIA_INDIVIDUAL`).
- **Testes:** integração — CA003-08 a CA003-12 pela tela; `leitura` não vê linhas nem pendências.
- **CA:** CA003-08 a 12 (web).
- **Depende de:** T07, T08; plano 010 T01 a T06.
- **Bloqueio:** D003-14 (padrão assumido; não bloqueia).

### T14 — Fechamento com a spec 002
- **Status:** ✅ feita (a 002 usa o `LeitorPerfil` real; runbook em `docs/runbook-referencia.md`)
- **Entregas:** a 002 passa a usar o `LeitorPerfil` real; runbook curto (semear, trocar fixtures
  pelos arquivos reais, ler pendências).
- **Testes:** teste de contrato do `LeitorPerfil` passa na suíte da 002 com a implementação real.
- **Depende de:** T02; plano 002 T12.

## Ordem sugerida

| Dia | Tarefas |
| --- | --- |
| 30/10 | T00, T01 e T03 em paralelo |
| 03/11 | T02, T04, T05 e T06 |
| 04/11 | T07, T08 e T09 (ponto de decisão sobre as telas) |
| 05/11 | T10 e T11 |
| 06/11 | T12, T13 e T14 |

## Cobertura dos critérios de aceite

| CA | Tarefas | CA | Tarefas |
| --- | --- | --- | --- |
| CA003-01 | T01 | CA003-10 | T05, T06, T13 |
| CA003-02 | T02, T11 | CA003-11 | T05, T06, T13 |
| CA003-03 | T02, T11 | CA003-12 | T07, T13 |
| CA003-04 | T01, T02, T11 | CA003-13 | T08 |
| CA003-05 | T09, T12 | CA003-14 | T07 |
| CA003-06 | T09, T12 | CA003-15 | T04, T06 |
| CA003-07 | T10, T12 | CA003-16 | T02, T11 |
| CA003-08 | T06, T13 | CA003-17 | T09, T12 |
| CA003-09 | T03, T05, T06, T13 | | |

## Tarefas bloqueadas por dúvidas

| Tarefa | Dúvida | Efeito |
| --- | --- | --- |
| T01 | D003-04, D003-10 | Conteúdo da semente de produção |
| T09 | D003-05, D003-06, D003-11 | Semente do Mapa; conferência do trecho |
| T11 a T13 | Fase A do plano 010 | Telas; sem ela, entrega pela CLI |
| T06 | D003-01 | Suposição "substituir"; mesclar muda só a visão |
| T05 | D003-02, D003-03 | Suposições; não bloqueiam |
| T08 | D003-08, D003-09 | Suposições; não bloqueiam |
| T13 | D003-14 | Padrão assumido; não bloqueia |

## Ajustes de 26/11/2026 (adendo do plano)
- **T06** passa a gravar a carga como **proposta** (`aguardando_aprovacao`) com a comparação com a vigente; nova
  **T06b — Aprovação da carga**: administradora aprova com justificativa, opção "remover os ausentes" e
  confirmação obrigatória quando a queda passa de 50% (D003-01, D003-15). Vigente = mesclagem das aprovadas.
- **T09** ganha cadastro de benefício por administradora (D003-06).
- Telas (T11 a T13) continuam dependentes da 010; a 003 é aceita pela CLI (ADR-32).

## Ajustes de 20/12/2026
- 20/12/2026: Perfil, Mapa, Referências e Auditoria migrados para React; Jinja2 removido do servidor (ADR-100). Telas em `/app/perfil`, `/app/mapa`, `/app/referencias`; `/perfil`, `/mapa`, `/referencias/...`
  e `/auditoria` só redirecionam (303). Testes de regra pela API (`tests/integracao/web/test_api_*.py`); os de
  `test_perfil.py`, `test_mapa.py` e `test_referencias.py` viraram testes de redirecionamento.
- PRESUMIDO(fis-d003-justificativa-10): justificativa com mínimo de 10 caracteres na API da 003 (CLI inalterada).
