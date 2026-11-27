# Tarefas 001 — Coleta de fontes

Status: **em implementação (25/11/2026)** · Spec: 001 (CHECKPOINT 1) · Plano: `plan.md` (rascunho) · Constituição: v1.1 ·
Data: 29/10/2026

**Pré-requisito:** nenhuma tarefa começa antes da aprovação da spec 001 e do plano 001
(constituição, regras de processo 1 e 2).

Regras para todas as tarefas:
- **Um commit por tarefa**, em pt-BR, com o ID da tarefa (ex.: `T07: normalização e hash versionado`).
- Teste antes ou junto com o código. A tarefa só está pronta com os testes listados passando.
- Nenhum teste acessa portal real nem tenant real; use o servidor HTTP falso e as fixtures.
- Se a implementação contradisser a spec ou o plano: parar, atualizar o documento e avisar.
- `[P]` = pode ser feita em paralelo com outras tarefas marcadas `[P]` da mesma fase, depois que as
  dependências estiverem prontas.

## Fase 1 — Base do projeto (destrava 002 e 003)

### T00 — Repositório e esqueleto
- **Status:** ✅ feita (25/11/2026)
- **Objetivo:** criar a base que todas as features usam.
- **Entregas:** `git init`; `pyproject.toml` com `uv` e lockfile; ruff; pytest; layout `src/painel/`
  (`nucleo/`, `coleta/`, `cli.py`) e `tests/{unidade,integracao,fixtures}/`; `Dockerfile`;
  `compose.yaml` (`db` com `pgvector/pgvector:pg16`, `migrar`, `coletor`, `vigia`);
  `compose.teste.yaml`; `.env.exemplo` sem valores.
- **Pronto quando:** `uv run pytest` roda (vazio) e `docker compose -f compose.teste.yaml up db` sobe.
- **Depende de:** —
- **Bloqueio:** Docker disponível na VM (suposição do plano §13); não bloqueia o desenvolvimento local.

### T01 — Configuração, tempo e logs
- **Status:** ✅ feita
- **Objetivo:** `nucleo.config`, `nucleo.tempo`, `nucleo.logs`.
- **Entregas:** pydantic-settings com prefixo `PAINEL_` (processo não sobe se faltar variável
  obrigatória); `SecretStr` para segredos; relógio injetável; formato `dd/mm/aaaa hh:mm`; logs JSON em stdout com filtro que mascara segredos.
- **Testes:** unidade — variável ausente impede a subida; conversão de fuso; um segredo falso nunca
  aparece na saída do log.
- **CA:** parte de CA001-14 e CA001-18.
- **Depende de:** T00.

### T02 — Migrações e schema `nucleo`
- **Status:** ✅ feita
- **Objetivo:** executor de migrações e `migracoes/0001_nucleo.sql`.
- **Entregas:** papéis `painel_migracao` e `painel_app`; função `nucleo.tornar_imutavel(regclass)`;
  tabelas `migracao`, `arquivo`, `evento`, `evento_consumo`, `auditoria`, `batimento`; extensão
  `vector`; comando `painel db migrar`.
- **Testes:** integração — UPDATE, DELETE e TRUNCATE recusados em toda tabela imutável, inclusive
  pelo dono; teste que percorre o catálogo do PostgreSQL e falha se faltar gatilho ou revogação;
  executor recusa migração já aplicada com hash diferente.
- **Depende de:** T00.

### T03 — Armazenamento de originais `[P]`
- **Status:** ✅ feita
- **Objetivo:** `nucleo.arquivos`, endereçado por conteúdo.
- **Entregas:** `salvar`, `abrir`, `verificar`; caminho `sha256/ab/cd/<hash>`; gravação em arquivo
  temporário, `fsync`, `rename` atômico, `chmod 0444`; registro em `nucleo.arquivo`; mesmo conteúdo
  gravado uma única vez.
- **Testes:** unidade e integração — hash recalculado confere; segundo `salvar` do mesmo conteúdo
  não duplica; arquivo gravado fica somente leitura.
- **CA:** parte de CA001-06.
- **Depende de:** T02.

### T04 — Eventos (outbox) e auditoria `[P]`
- **Status:** ✅ feita
- **Objetivo:** `nucleo.eventos` e `nucleo.auditoria`.
- **Entregas:** `publicar(evento)` na mesma transação dos dados; esquemas pydantic versionados em
  `painel/nucleo/eventos/esquemas.py` (todos os tipos do plano §6); categoria obrigatória
  (`conteudo`, `operacional`, `seguranca`); `registrar_auditoria(...)`; comando `painel eventos listar`.
- **Testes:** integração — evento publicado só existe se a transação confirmar; payload operacional
  com campo fora do esquema é recusado; consumo por `evento_consumo` não perde evento confirmado fora
  de ordem.
- **Depende de:** T02.

### T05 — Schema `coleta`
- **Status:** ✅ feita
- **Objetivo:** `migracoes/0002_coleta.sql`.
- **Entregas:** tabelas, índices de deduplicação e visões do plano §5 (`fonte_vigente`,
  `fonte_saude`, `ultima_atualizacao`, `item_pendente_ato_oficial`, `metrica_coletor`);
  `tornar_imutavel` nas tabelas marcadas "I".
- **Testes:** integração — índices únicos impedem item oficial duplicado pela mesma chave; fonte
  complementar não consegue gerar item oficial; teste de imutabilidade de T02 cobre as tabelas novas.
- **Depende de:** T02.

### T06 — Catálogo de fontes
- **Status:** ✅ feita
- **Objetivo:** `coleta.catalogo` e `painel fontes sincronizar|listar`.
- **Entregas:** modelo do `config/fontes.yaml` (plano §7.2) validado por pydantic, com os parâmetros
  validados pelo esquema de cada tipo de coletor; nova `fonte_versao` só para o que mudou; auditoria
  antes/depois com justificativa obrigatória; fonte removida do arquivo vira versão inativa;
  `dominios_proibidos` (`in.gov.br`); regra "ativa exige `validada_em`"; erro aborta tudo.
- **Testes:** integração — sincronização sem justificativa é recusada; URL de domínio proibido é
  recusada; mudança de frequência gera nova versão e auditoria.
- **CA:** parte de CA001-19.
- **Depende de:** T04, T05.

## Fase 2 — Núcleo da coleta

### T07 — Normalização e hash `[P]`
- **Status:** ✅ feita
- **Objetivo:** `coleta.normalizacao` com `VERSAO_NORMALIZACAO`.
- **Entregas:** NFC; remoção de `<script>`, `<style>` e comentários; espaços colapsados e
  minúsculas; remoção de horários; ruídos configurados por fonte; nova linha de base quando a versão
  da normalização ou os ruídos mudam.
- **Testes:** unidade — duas páginas que diferem só em "Acesso em 29/10/2026 10:31" têm o mesmo hash.
- **CA:** CA001-03.
- **Depende de:** T00.

### T08 — Cliente HTTP educado e servidor falso
- **Status:** ✅ feita
- **Objetivo:** `coleta.http` e a fixture de servidor HTTP falso usada por todos os testes.
- **Entregas:** user-agent `PainelTributarioClearIT/<versão> (+<contato>)`; robots.txt com protego
  e cache de 24 h por host (4xx = liberado; 5xx ou rede = falha `robots_indisponivel`); reserva de
  vez por domínio no banco (plano ADR-09); timeout; 1 tentativa + 3 novas (2 s, 4 s, 8 s) só em
  rede, timeout, 5xx e 429; limite de tamanho por resposta. Servidor falso que registra horário,
  caminho e cabeçalhos e troca a resposta entre chamadas.
- **Testes:** integração — CA001-08 (0 requisições ao caminho proibido; falha e eventos
  `coleta.falha` + `seguranca.acesso_bloqueado`); CA001-09 (marca `lento`: intervalo ≥ 2,0 s entre
  quaisquer duas requisições ao mesmo domínio, com execução manual paralela); CA001-10 (user-agent
  em todas as requisições); 4xx não é repetido.
- **CA:** CA001-08, CA001-09, CA001-10.
- **Depende de:** T05.

### T09 — Contrato de coletor, executor e persistência
- **Status:** ✅ feita
- **Objetivo:** `Coletor` (Protocol), `coleta.executor`, `coleta.persistencia`.
- **Entregas:** `ResultadoColeta` e `FalhaColeta(tipo, detalhe)`; lock consultivo por fonte;
  medição de duração; classificação de resultado (`sucesso`, `sem_mudanca`, `falha`); toda exceção
  inesperada vira `erro_interno` (sem `except: pass`); gravação transacional de captura, itens,
  ocorrências, versões e eventos; eventos `coleta.falha` e `coleta.fonte_normalizada`; mapa de
  `tipo_falha` → evento `seguranca.*` (suposição D001-17). Coletor de teste para exercitar o núcleo.
- **Testes:** integração — falha de uma fonte não interrompe as outras; conteúdo abaixo do mínimo é
  `falha/conteudo_curto`; payload de falha não contém texto da página.
- **CA:** núcleo de CA001-11 e CA001-12.
- **Depende de:** T03, T04, T07, T08.

### T10 — Coletor `html`
- **Status:** ✅ feita
- **Objetivo:** `coletores/html.py`.
- **Entregas:** seletor de conteúdo obrigatório (ausente = `seletor_ausente`); links novos como
  candidatos; anexos PDF/XML arquivados (ou o próprio HTML quando não há anexo); nova versão de
  documento quando o hash muda na mesma URL; revalidação com GET condicional ou diária.
- **Testes:** integração — CA001-01 (registro da captura), CA001-02 (`sem_mudanca`), CA001-06
  (PDF arquivado com hash), CA001-07 (versão 2 criada, versão 1 intacta, evento
  `documento_nova_versao`), CA001-11 (seletor ausente → `com_falha`), CA001-12 (conteúdo curto).
- **CA:** CA001-01, 02, 06, 07, 11, 12.
- **Depende de:** T09.

### T11 — Chave canônica e deduplicação `[P]`
- **Status:** ✅ feita
- **Objetivo:** `coleta.chaves`.
- **Entregas:** regras de chave por tipo de ato (resolução CGIBS, NT, lei complementar etc.); chave
  `sha256:<hash>` quando não há chave extraível; vínculo complementar → oficial; nunca deduplicar por
  semelhança de título.
- **Testes:** unidade — tabela de títulos reais → chave esperada, incluindo casos que **não** podem
  casar.
- **CA:** parte de CA001-04.
- **Depende de:** T05.

### T12 — Coletor `rss`
- **Status:** ✅ feita
- **Objetivo:** `coletores/rss.py`.
- **Entregas:** hash sobre a lista ordenada (título, link); só título, link e data; feed bruto não
  arquivado; feed vazio quando o histórico tinha itens = `feed_vazio`.
- **Testes:** integração — item `complementar`/`manchete`, sem arquivo salvo, aparece em
  `item_pendente_ato_oficial`.
- **CA:** CA001-05.
- **Depende de:** T09, T11.

## Fase 3 — Agendamento, vigilância e saúde

### T19 — Agendador
- **Status:** ✅ feita
- **Objetivo:** `coleta.agendador` e `painel coletor executar`.
- **Entregas:** tique de 30 s; fontes vencidas por intervalo ou janela diária (São Paulo); uma por vez,
  da mais atrasada; nova tentativa após falha em 1 h; lock global (segunda instância falha alto);
  batimento; o `coletor` confere o batimento do `vigia`.
- **Testes:** unidade — cálculo de vencimento; integração com relógio falso — CA001-01 (nada às
  5h59, coleta às 6h) e CA001-19 (frequência alterada de 6 h para 2 h vale no tique seguinte).
- **CA:** CA001-01, CA001-19.
- **Depende de:** T06, T09.

### T20 — Vigia `[P]`
- **Status:** ✅ feita (limite da suposição D001-16)
- **Objetivo:** `coleta.vigia` e `painel vigia executar`, em processo separado.
- **Entregas:** laço de 5 min; limite por fonte (suposição D001-16: maior entre 24 h e a
  frequência, mais 1 h); evento `coleta.sem_sucesso_24h` uma vez por episódio; batimento do
  `coletor` com mais de 10 min → `coleta.processo_parado`.
- **Testes:** integração — CA001-22 com o `coletor` **não iniciado**; segunda execução não duplica
  o evento; teste de importação garante que `coleta.vigia` não importa `coleta.coletores`.
- **CA:** CA001-22.
- **Depende de:** T04, T05.
- **Bloqueio:** D001-16 (só o valor do limite; o mecanismo não muda).

### T21 — Saúde e métricas `[P]`
- **Status:** ✅ feita
- **Objetivo:** visões de saúde e métricas prontas para a 008, e `painel fontes saude`.
- **Entregas:** `fonte_saude` (estado `ok`, `com_falha`, `nunca_coletada`, `inativa`),
  `ultima_atualizacao`, `metrica_coletor` (janelas de 24 h e 7 dias).
- **Testes:** integração — CA001-18 (cada linha de log é JSON com fonte, URL, duração, resultado e
  itens novos; a métrica reflete sucesso e falha).
- **CA:** CA001-18.
- **Depende de:** T09.

## Fase 4 — Coletores específicos

### T13 — Coletor `inlabs` `[P]`
- **Status:** ✅ feita (D001-07 e D001-15 com valor padrão)
- **Objetivo:** `coletores/inlabs.py`.
- **Entregas:** login verificado explicitamente e nunca repetido quando recusado; data da edição em
  America/Sao_Paulo; seções configuráveis (padrão `DO1`); pré-filtro por termos (suposição D001-15);
  ZIP ausente em dia útil depois do prazo = `zip_ausente`; ZIP inválido = `zip_invalido`; limites de
  tamanho e de número de arquivos; XML lido sem resolver entidades nem acessar a rede; todo acesso
  pelo cliente educado.
- **Testes:** integração com INLABS falso — CA001-04 (resolução vinda do CGIBS e do DOU vira 1 item
  com 2 ocorrências), CA001-13 (matérias viram itens com XML arquivado), CA001-14 (sem credencial →
  `credencial_ausente`; login recusado → `credencial_recusada`; eventos `seguranca.*`; a senha falsa
  não aparece em log, `captura.detalhe` nem payload).
- **CA:** CA001-04, CA001-13, CA001-14.
- **Depende de:** T09, T11.
- **Bloqueio:** D001-07 e D001-15 (parâmetros com valor padrão; não impedem a implementação).

### T14 — Coletor `planalto_capitulos` `[P]`
- **Status:** ✅ feita
- **Objetivo:** `coletores/planalto_capitulos.py`.
- **Entregas:** segmentação por capítulo, hash por capítulo, item `alteracao_capitulo` com textos
  anterior e novo arquivados; capítulo da ZFM/ALC com trilha `zona_franca`.
- **Testes:** integração — CA001-15 (só o capítulo alterado gera item, com a trilha certa).
- **CA:** CA001-15.
- **Depende de:** T09.

### T15 — Coletor `api_legislativo`: Câmara `[P]`
- **Status:** ✅ feita (D001-13 com lista padrão; commit junto com T16)
- **Objetivo:** `coletores/api_legislativo.py` (parte Câmara).
- **Entregas:** busca por LC 214/2025, LC 227/2026, "IBS", "CBS" e "reforma tributária" em ementa e
  indexação (palavra inteira, sem diferenciar acento nem caixa); um item por proposição; eventos de
  tramitação com marca de relevância pela lista configurável (D001-13).
- **Testes:** integração e unidade — CA001-23 (PLP que cita a LC 214), CA001-24 (aprovação em
  plenário relevante; designação de relator não; nenhum item novo), CA001-28 ("CBS" casa, "CBSX"
  não; "reforma tributária" com e sem acento).
- **CA:** CA001-23, CA001-24, CA001-28.
- **Depende de:** T09, T11.
- **Bloqueio:** D001-13 (só a lista de andamentos; há valor padrão).

### T16 — Coletor `api_legislativo`: Senado, correspondência e sanção
- **Status:** ✅ feita
- **Objetivo:** completar `api_legislativo`.
- **Entregas:** Senado; ocorrência no mesmo item quando a API informa a correspondência entre as
  casas; sanção com norma gerada → `chave_referida` → vínculo quando a lei for coletada; resposta
  sem campos obrigatórios = `formato_invalido`.
- **Testes:** integração — CA001-25 (vínculo com motivo `sancao`; item sai de
  `item_pendente_ato_oficial`), CA001-26 (matéria do Senado vira ocorrência do item da Câmara),
  CA001-27 (falha, evento e `com_falha`).
- **CA:** CA001-25, CA001-26, CA001-27.
- **Depende de:** T13 (para o teste de sanção com a lei vinda do DOU), T15.

### T17 — Coletor `tabela` (SVRS) `[P]`
- **Status:** ✅ feita (validação de colunas só para CSV até a D001-12)
- **Objetivo:** `coletores/tabela.py`.
- **Entregas:** download, hash, `documento_versao`, evento `coleta.tabela_nova_versao`; validação de
  colunas obrigatórias e de mínimo de linhas por formato.
- **Testes:** integração — CA001-20 (H1 → H2: versão 2, versão 1 preservada, evento), CA001-21
  (arquivo sem as colunas → `formato_invalido` e `com_falha`).
- **CA:** CA001-20, CA001-21.
- **Depende de:** T09.
- **Bloqueio:** D001-12 (só a validação por formato; download e versionamento seguem). Se for XLSX,
  entra a dependência `openpyxl` (plano §9).

### T18 — Coletor `calculadora_versao`
- **Status:** ✅ feita como T29 (commit 913a910): extrator `atom_releases` das releases do GitHub (D001-04)
- **Objetivo:** `coletores/calculadora_versao.py`.
- **Entregas:** leitura só da versão da base, por extrator configurável; nenhuma chamada de cálculo.
- **Testes:** integração — CA001-16 (X → Y gera o item; o servidor recebeu só a URL de versão),
  CA001-17 (X → X é `sem_mudanca`, nenhum item).
- **CA:** CA001-16, CA001-17.
- **Depende de:** T09.
- **Bloqueio:** **D001-04** (como a versão é exposta). Tarefa bloqueada até a resposta.

## Fase 5 — Catálogo inicial e implantação

### T22 — Catálogo inicial e fixtures reais
- **Status:** 🟡 parcial: `config/fontes.yaml` com 18 fontes inativas; Suframa, Sefaz-AM, SVRS e Calculadora fora até D001-03/04/12; fixtures reais e ativação dependem da D001-02
- **Objetivo:** `config/fontes.yaml` com todas as fontes da spec §6.1, todas `ativa: false`.
- **Entregas:** URLs e parâmetros iniciais; fixtures reais higienizadas em `tests/fixtures/` quando
  for possível acessar os portais; ativação fonte a fonte depois da validação (`validada_em`).
- **Depende de:** T06 e os coletores de cada tipo.
- **Bloqueio:** **D001-02** (validação de URLs e seletores), D001-03 (URLs da Suframa e da Sefaz-AM).

### T23 — Implantação
- **Status:** 🟡 parcial: `docs/runbook-coleta.md` e Compose prontos; produção depende de D001-10 e D001-11
- **Objetivo:** Compose de produção e runbook curto.
- **Entregas:** `compose.yaml` com `restart: unless-stopped` e healthcheck pelo batimento; volume de
  originais incluído no backup (RNF16); runbook em pt-BR (subir, migrar, sincronizar o catálogo,
  ativar uma fonte, ler eventos e saúde).
- **Depende de:** T19, T20, T21, T22.
- **Bloqueio:** D001-10 (contato do user-agent), D001-11 (proxy e saída para a internet).

Desvios registrados no plano, §14 (N1 a N11).

## Ordem sugerida na semana de 28/10 a 06/11

1. T00 → T01 → T02 → T03, T04 e T05 → T06 (base: destrava as specs 002 e 003, que correm em paralelo).
2. T07, T08, T11 → T09 → T10, T12.
3. T19, T20, T21.
4. T13, T14, T15, T17 → T16; T18 quando a D001-04 for respondida.
5. T22 e T23 conforme as dúvidas D001-02, 03, 10 e 11 forem respondidas.

T13 a T18 podem escorregar sem bloquear as specs 002 e 003.

## Cobertura dos critérios de aceite

| CA | Tarefas | CA | Tarefas |
| --- | --- | --- | --- |
| CA001-01 | T10, T19 | CA001-15 | T14 |
| CA001-02 | T10 | CA001-16 | T18 |
| CA001-03 | T07 | CA001-17 | T18 |
| CA001-04 | T11, T13 | CA001-18 | T01, T21 |
| CA001-05 | T12 | CA001-19 | T06, T19 |
| CA001-06 | T03, T10 | CA001-20 | T17 |
| CA001-07 | T10 | CA001-21 | T17 |
| CA001-08 | T08 | CA001-22 | T20 |
| CA001-09 | T08 | CA001-23 | T15 |
| CA001-10 | T08 | CA001-24 | T15 |
| CA001-11 | T09, T10 | CA001-25 | T16 |
| CA001-12 | T09, T10 | CA001-26 | T16 |
| CA001-13 | T13 | CA001-27 | T16 |
| CA001-14 | T01, T13 | CA001-28 | T15 |

## Tarefas bloqueadas por dúvidas

| Tarefa | Dúvida | Efeito |
| --- | --- | --- |
| T18 | D001-04 | Bloqueada por inteiro |
| T22 | D001-02, D001-03 | Fontes não podem ser ativadas |
| T23 | D001-10, D001-11 | Implantação em produção |
| T17 | D001-12 | Só a validação por formato |
| T20 | D001-16 | Só o valor do limite |
| T13 | D001-07, D001-15 | Parâmetros com padrão; não bloqueia |
| T15 | D001-13 | Lista com padrão; não bloqueia |

## Fase 6 — Ajustes pelas respostas de 25/11/2026 (plano §15)

### T24 — Bloqueio x falha e suspensão (D001-17)
- **Entregas:** classificação nova de respostas (401, 403, 451, login, desafio, 429 com `Retry-After`); cópia do robots.txt no banco; suspensão automática e `painel fontes retomar`; evento de bloqueio com status e trecho.
- **Testes:** 403 → evento + suspensa + agendador não executa; 429 em 3 execuções seguidas → bloqueio; robots 5xx com cópia válida → coleta segue; sem cópia → falha; após 24 h → bloqueio; 5xx → sem evento de segurança; captcha com 200 → bloqueio.

### T25 — Saúde do coletor: 24 h fixas e tentativa a cada 6 h (D001-16)
- **Testes:** fonte mensal tentada a cada 6 h; 25 h sem sucesso → `sem_sucesso_24h`; fonte diária não gera alarme falso.

### T26 — Silêncio da fonte e quebra silenciosa (D001-16)
- **Testes:** fonte diária sem item novo há 31 h (dias úteis) → `fonte_em_silencio` uma vez; fim de semana não conta; suspensão manual; lista vazia/reduzida → falha `lista_reduzida`.

### T27 — DOU: todas as seções, filtro em duas etapas, ZIP arquivado, refiltrar (D001-07, D001-15)
- **Testes:** matéria da DO3 sem termo forte não vira item; com termo forte vira; ZIP arquivado e `inlabs_edicao` com contagens; `refiltrar` cria itens de linha de base.

### T28 — Linha de base: resumo, alteração e refazer (D001-14)
- **Testes:** `linha_de_base_concluida` uma vez; nova versão de anexo de item da linha de base sai com `linha_de_base = false`; `refazer-linha-de-base` não gera alerta.

### T29 — (era T18) Coletor `calculadora_versao` por releases do GitHub (D001-04)

### T30 — Sincronização respeita edições da interface (D001-05)

### T31 — Catálogo: Suframa, Sefaz-AM, Calculadora, seções do DOU, contato do UA (D001-03, D001-10)

### T32 — Validação nas fontes reais (D001-02)
