# Tarefas 010 — Acesso, auditoria e exportação

Status: **rascunho** · Spec: 010 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026 ·
demo 01/12: implementado em modo demonstração (ver adendo do plano)

**Pré-requisito:** nenhuma tarefa começa antes da aprovação da spec 010 e do plano 010. A fase A
depende das tarefas T00 a T04 do plano 001 (repositório, configuração, migrações, arquivos, eventos
e auditoria).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID (ex.: `T02: sessão e CSRF`). Prefixo da feature no
  ID quando houver ambiguidade no histórico (ex.: `010-T02`).
- Teste antes ou junto com o código; a tarefa só está pronta com os testes listados passando.
- Nenhum teste usa o tenant real do Entra ID: use o provedor OIDC falso (`tests/apoio/oidc_falso.py`).
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.
- `[P]` = pode ser feita em paralelo com outras `[P]` da mesma fase, com as dependências prontas.

## Fase A — Base web (30/10 a 05/11, libera as telas da 003)

Nenhuma tela vai para produção antes da T07 (Entra ID real). Na fase A, a 003 é aceita em dev e
homologação com o provedor de teste.

### T00 — Migração `acesso` e extensão da auditoria
- **Entregas:** `NNNN_acesso.sql` com as colunas anuláveis `ator_id`, `perfil`, `ip`, `sessao_id` e
  `item_id` em `nucleo.auditoria` e seus índices; schema `acesso` com `sessao`, `login_pendente`,
  `usuaria_perfil` (imutável) e a visão `usuaria_vigente`.
- **Testes:** integração — o INSERT de auditoria da 001 continua válido; UPDATE, DELETE e TRUNCATE em
  `nucleo.auditoria` recusados como `painel_app` e como dono; teste de catálogo da 001 cobre
  `usuaria_perfil`.
- **CA:** parte de CA010-05.
- **Depende de:** T02 do plano 001.

### T01 — Aplicação web e layout de base
- **Entregas:** fábrica FastAPI, `painel web executar`, serviço `web` no Compose, `GET /saude`;
  `base.html` com marcos ARIA, "Pular para o conteúdo", cabeçalho (nome, perfil, Sair, alternar tema)
  e bloco "Atualizado em dd/mm/aaaa hh:mm (horário de São Paulo)" com aviso de fonte com falha; tema
  claro/escuro por cookie e `prefers-color-scheme`; CSS com tokens de cor AA; filtros Jinja de data
  em São Paulo; páginas 403, 404 e 500 em pt-BR; cabeçalhos de segurança (CSP, HSTS,
  `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors 'none'`).
- **Testes:** integração — `lang="pt-BR"`; datas em São Paulo; cabeçalhos presentes; `/saude` sem
  sessão e sem dados.
- **Depende de:** T00 (plano 001: T01).

### T02 — Sessão e CSRF `[P]`
- **Entregas:** cookie `__Host-painel_sessao` (Secure, HttpOnly, SameSite=Lax) com token opaco e só o
  hash no banco; expiração por inatividade (30 min) e por tempo máximo (8 h), configuráveis;
  `POST /sair` revoga a sessão; CSRF por token da sessão + conferência de `Origin`/`Referer`;
  nenhum efeito colateral por GET.
- **Testes:** integração com relógio falso — expiração pelos dois critérios; o mesmo cookie depois do
  logout leva ao login; POST sem CSRF → 403 com motivo `csrf`.
- **Depende de:** T00, T01.

### T03 — Cliente OIDC e provedor de teste `[P]`
- **Entregas:** Authlib com fluxo de código + PKCE + `state` + `nonce`, cliente confidencial e
  validação completa do `id_token`; `tests/apoio/oidc_falso.py` emitindo tokens no formato v2.0 do
  Entra ID; perfil `oidc-teste` no Compose de dev; mapeamento de perfil por `roles` **ou** `groups`
  (`PAINEL_PERFIL_FONTE`); recusa de `_claim_names` (excesso de grupos); trava que impede subir em
  produção com o provedor de teste; descarte dos tokens após o login.
- **Testes:** integração — CA010-01 com o provedor falso, parametrizado para `roles` e `groups`;
  casos negativos (`iss`, `aud`, `tid` ou `nonce` errados, token expirado, `alg=none`, `kid`
  desconhecido, `state` reutilizado, cookie de navegador ausente, `destino` absoluto); CA010-02
  (sem papel → 403 em pt-BR, nenhuma sessão criada).
- **CA:** CA010-01, CA010-02 (com provedor falso).
- **Depende de:** T02.

### T04 — Autorização
- **Entregas:** `Perfil`, `Permissao`, matriz em `acesso/autorizacao.py` (fonte única),
  `ContextoAcesso`, dependência `exige(Permissao)` com 403 em pt-BR e auditoria `acesso_negado`;
  teste que percorre as rotas e falha se alguma não declarar permissão (exceções: `/saude`,
  `/entrar`, `/auth/retorno`, `/estatico`).
- **Testes:** integração — CA010-03 (sessão `leitura` + POST de upload com CSRF válido → 403, nenhuma
  carga, nenhum arquivo novo, auditoria), usando uma rota de teste com `exige(UPLOAD_REFERENCIA)`
  até a 003 existir.
- **CA:** CA010-03.
- **Depende de:** T02.
- **Bloqueio:** D010-04 e D007-01 (valores padrão assumidos na matriz; não bloqueiam).

### T05 — Auditoria por requisição e upload `[P]`
- **Entregas:** `auditoria.registrar(cur, ator, ...)` com contexto da requisição, na mesma transação
  da mudança; auditoria de `login`, `logout` e `login_recusado` (com IP e sessão);
  `receber_upload(arquivo, tipos, max_mb)` gravando em `nucleo.arquivo`.
- **Testes:** integração — mudança numa entidade de teste gera linha com `ator`, `ator_id`, `perfil`,
  `ip`, `sessao_id`, `antes`, `depois` e justificativa; upload acima do limite ou de tipo não
  permitido é recusado.
- **CA:** parte de CA010-04.
- **Depende de:** T03, T04.

### T06 — Padrão "correção = nova versão"
- **Entregas:** utilitário de nova versão com controle otimista (`numero_base + 1`; conflito →
  mensagem em pt-BR sem sobrescrever); macro Jinja `historico_versoes` (vigente marcada com o texto
  "Vigente"); documentação curta do padrão para as features 002 a 006.
- **Testes:** integração — entidade de teste com 3 versões: o histórico mostra as 3 com autor ou
  origem e data `dd/mm/aaaa hh:mm`; duas gravações concorrentes sobre a mesma base → uma recusada.
- **CA:** parte de CA010-06 e CA010-07.
- **Depende de:** T05.

## Fase B — Produção e funcionalidades da 010 (16 a 20/11)

### T07 — Entra ID real
- **Entregas:** configuração do tenant; roteiro manual de homologação (login, conta sem papel, MFA
  por acesso condicional); checagem opcional do claim `amr`.
- **Testes:** roteiro de homologação executado e registrado (sem tenant no CI).
- **CA:** CA010-01, CA010-02 (homologação).
- **Depende de:** T03.
- **Bloqueio:** **D010-01** (app roles ou grupos), D010-03 (sessão e MFA), D010-08 (atribuição
  obrigatória), D010-10 (segredo ou certificado). Registro do aplicativo depende do administrador
  do tenant: pedir na semana de 03/11.

### T08 — Eventos de segurança `[P]`
- **Entregas:** esquemas e publicação de `seguranca.login_recusado`, `seguranca.acesso_negado` e
  `seguranca.permissao_alterada` (detectada no login via `usuaria_perfil`), com `chave_agrupamento`.
- **Testes:** integração — CA010-02 publica `login_recusado` com motivo `sem_perfil` e
  `chave_agrupamento=login:<conta>`; CA010-03 publica `acesso_negado`; troca de perfil entre dois
  logins publica `permissao_alterada`; nenhum payload contém dado fiscal.
- **CA:** CA010-02, CA010-03 (eventos).
- **Depende de:** T05.

### T09 — Tela de auditoria `[P]`
- **Entregas:** consulta com filtros por usuária, entidade, ID, item normativo e período; paginação
  por chave; antes e depois em visão legível; acesso só com `VER_AUDITORIA`.
- **Testes:** integração — filtro por item retorna o histórico completo do item (RF39); `leitura`
  recebe 403; nenhuma rota faz UPDATE ou DELETE em auditoria.
- **CA:** CA010-05 (parte de rotas); RF39.
- **Depende de:** T05.

### T10 — Exportação CSV `[P]`
- **Entregas:** registro `Exportavel`, escritor CSV (UTF-8 com BOM, `;`, CRLF, datas em São Paulo,
  cabeçalhos em pt-BR), `POST /exportar/<conjunto>`, limite de linhas, escape de fórmula (`=`, `+`,
  `-`, `@`, TAB, CR) só em células de texto, auditoria `exportar` antes do envio, exportação da
  auditoria.
- **Testes:** unidade e integração — CA010-09 (`leitura` não exporta auditoria; os ids do CSV são os
  mesmos da tela com o mesmo filtro; colunas individualizadas ausentes), CA010-10 (tabela de casos de
  escape; título `=HYPERLINK(...)` vira `'=HYPERLINK(...`; BOM, `;` e CRLF; releitura sem perda),
  CA010-11 (auditoria com conjunto, filtros, linhas e `sha256` igual ao do corpo recebido).
- **CA:** CA010-09, CA010-10, CA010-11.
- **Depende de:** T04, T05.
- **Bloqueio:** D010-05 e D010-14 (valores padrão; não bloqueiam).

### T11 — Verificação de integridade `[P]`
- **Entregas:** `painel.integridade` chamado pelo laço do `vigia` com orçamento de tempo por tique e
  cursor; passada diária; schema `integridade` (`verificacao`, `achado`, `progresso`); eventos
  `seguranca.integridade_*` só ao abrir e ao restabelecer um achado; aviso operacional para
  arquivos órfãos; `painel integridade verificar` (manual).
- **Testes:** integração com relógio falso — CA010-08 (bytes alterados → `integridade_divergente`
  com hash esperado e encontrado; segundo ciclo sem repetir; arquivo apagado → `integridade_ausente`;
  conteúdo restaurado → `integridade_restabelecida`; cursor avança respeitando o orçamento); o
  verificador não importa `painel.web`.
- **CA:** CA010-08.
- **Depende de:** T00; plano 001: T03 e T20.
- **Bloqueio:** D010-13 (horário padrão; não bloqueia).

### T12 — Acessibilidade de base no CI `[P]`
- **Entregas:** Playwright + axe-core no CI; verificação de `base.html`, página 403 e tela de
  auditoria nos dois temas e por teclado.
- **Testes:** nenhuma violação de nível A ou AA; foco visível em todos os controles.
- **CA:** base do CA008-13.
- **Depende de:** T01, T09.

### T13 — Runbook de implantação
- **Entregas:** registro do aplicativo no Entra ID (plano §7.2), rotação do segredo ou certificado
  com lembrete de validade, TLS e proxies confiáveis, leitura da auditoria.
- **Depende de:** T07.
- **Bloqueio:** D010-07 (rede interna ou internet), D010-11 (onde termina o TLS).

### T14 — Fechamento com as tabelas reais
- **Entregas:** CA010-04 com a lista de exclusão da 003, CA010-06 com o diagnóstico da 005, CA010-07
  com a classificação da 002; exportações de 003, 006 e 008 registradas como `Exportavel`.
- **Testes:** os testes de CA010-04, 06 e 07 passam a usar as tabelas das features, não as de teste.
- **CA:** CA010-04, CA010-06, CA010-07.
- **Depende de:** entregas das features 002, 003, 005 e 006.

## Ordem sugerida

1. **Fase A:** T00 → T01 → T02 → T03 e T04 → T05 → T06.
2. **Fase B:** T07 (assim que o tenant estiver configurado) e, em paralelo, T08, T09, T10 e T11;
   depois T12 e T13.
3. **T14** ao fim, quando 002, 003, 005 e 006 estiverem entregues.

Se faltar gente na semana de 28/10 a 06/11, a alternativa do plano (ADR-12) é a 003 entregar só
serviços e CLI, e as telas entrarem com a fase B.

## Cobertura dos critérios de aceite

| CA | Tarefas | CA | Tarefas |
| --- | --- | --- | --- |
| CA010-01 | T03, T07 | CA010-07 | T06, T14 |
| CA010-02 | T03, T07, T08 | CA010-08 | T11 |
| CA010-03 | T04, T08 | CA010-09 | T10 |
| CA010-04 | T05, T14 | CA010-10 | T10 |
| CA010-05 | T00, T09 | CA010-11 | T10 |
| CA010-06 | T06, T14 | | |

## Tarefas bloqueadas por dúvidas

| Tarefa | Dúvida | Efeito |
| --- | --- | --- |
| T07 | D010-01, D010-03, D010-08, D010-10 | Login real em produção |
| T13 | D010-07, D010-11 | Implantação em produção |
| T14 | Entregas de 002, 003, 005 e 006 | Fechamento dos CA010-04, 06 e 07 |
| T04 | D010-04, D007-01 | Padrões assumidos; não bloqueia |
| T10 | D010-05, D010-14 | Padrões assumidos; não bloqueia |
| T11 | D010-13 | Padrão assumido; não bloqueia |
