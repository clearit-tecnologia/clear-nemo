# Plano 010 — Acesso, auditoria e exportação

Status: **rascunho** · Spec: 010 (CHECKPOINT 1) · Constituição: v1.1 · Base: plano 001 · Data: 29/10/2026

> Além da feature 010, este plano fixa a **base da aplicação web** que as features 003, 006, 007 e 008 reutilizam: framework, layout, tema, acessibilidade, sessão, SSO, autorização, auditoria por requisição, o padrão "correção = nova versão" e a exportação. Ele reaproveita a base do plano 001 (Python 3.12, PostgreSQL 16, psycopg 3 + SQL explícito, migrações numeradas, `nucleo.*`, `vigia`, Compose). Só há duas mudanças na base, ambas justificadas: colunas novas em `nucleo.auditoria` e o serviço `web` adiantado para a semana da 003 (ADR-01, ADR-11 e ADR-12).

## 1. Resumo

- **Web renderizada no servidor:** *(superado em 15/12/2026: a interface oficial é o React; ver ADR-01 e a atualização de 15/12/2026 no fim)* FastAPI + Jinja2, sem SPA e sem etapa de build de JavaScript. O JS é mínimo e progressivo: alternância de tema e streaming do chatbot. A web é um processo `web` novo da mesma imagem, servido por uvicorn.
- **SSO por OIDC (fluxo de código + PKCE)** com Authlib, igual para o Entra ID e para um **provedor de teste falso**, que só existe em dev e no CI. Não há login local. Produção recusa subir com o provedor de teste. O perfil vem de app roles **ou** de grupos, escolhido por configuração (D010-01 segue em aberto).
- **Sessão guardada no PostgreSQL:** o cookie só carrega um identificador opaco. A sessão expira por inatividade e por tempo máximo, o logout a revoga e o CSRF usa token por sessão mais conferência de `Origin`. Os tokens do Entra ID não são guardados depois do login.
- **Autorização no servidor** por permissão declarada em cada rota, a partir da matriz da §5.2 da spec. Um teste falha se alguma rota não declarar permissão. Negação = 403 em pt-BR + auditoria + evento `seguranca.acesso_negado`.
- **`nucleo.auditoria` ganha colunas anuláveis:** `ator_id`, `perfil`, `ip`, `sessao_id` e `item_id`. O que a 001 já grava continua valendo. A tela de consulta tem filtros, e a auditoria continua imutável pelos gatilhos da 001.
- **Padrão versionado único para as próximas features:** tabela `*_versao` imutável, visão `*_vigente`, controle de concorrência otimista e componente de histórico.
- **Verificação de integridade no `vigia`:** passada diária, limitada a um tempo por ciclo, que recalcula o SHA-256 de todo `nucleo.arquivo` e publica eventos `seguranca.integridade_*`.
- **Exportação CSV:** UTF-8 com BOM e `;`, configurável (D010-05). Usa a mesma consulta da tela com o contexto de acesso, escapa fórmulas e registra cada exportação na auditoria.

## 2. Contexto técnico

**Reusa do plano 001, sem mudança:** Python 3.12, PostgreSQL 16 + pgvector, psycopg 3 + SQL explícito, migrações SQL numeradas (`nucleo.migracao`), papel `painel_app`, `nucleo.tornar_imutavel()`, `nucleo.evento` (outbox, categoria `seguranca`), `nucleo.evento_consumo`, `nucleo.arquivo` e `painel.nucleo.arquivos` (`salvar`/`abrir`/`verificar`), `nucleo.tempo` (relógio injetável, São Paulo), `nucleo.logs` (JSON, filtro de segredos), `nucleo.config` (pydantic-settings, `SecretStr`), processo `vigia`, Compose, uv e o padrão de testes (banco clonado de template, servidor HTTP falso em stdlib).

**Acrescenta:**

| Item | Escolha |
| --- | --- |
| Web | FastAPI (rotas `def` síncronas, no pool de threads, coerente com o psycopg síncrono) + Jinja2 (autoescape) + uvicorn |
| Interface | HTML renderizado no servidor; CSS próprio com variáveis (tema claro/escuro); JS sem framework e com melhoria progressiva |
| Autenticação | OIDC, fluxo de código com PKCE, `state` e `nonce`; Authlib (descoberta, JWKS, validação do `id_token`) |
| Sessão | Tabela `acesso.sessao`; cookie `__Host-painel_sessao` (Secure, HttpOnly, SameSite=Lax) |
| Exportação | `csv` da stdlib, gerado em memória até um limite |
| Acessibilidade (CI) | Playwright + axe-core (só dev/CI) |
| TLS | uvicorn com certificado, ou proxy corporativo existente (D010-11) |

**Layout (acréscimos ao layout do plano 001):**

```
src/painel/
  web/          app (fábrica FastAPI), cabecalhos de segurança, erros pt-BR, filtros Jinja (datas São Paulo),
                templates/base.html + componentes (tabela, filtros, paginação, histórico, mensagens),
                estatico/{painel.css, tema.js, fluxo.js}
  acesso/       oidc, perfis (roles|groups), sessao, csrf, autorizacao (Permissao, exige), usuarias,
                rotas (/entrar, /auth/retorno, /sair, /auditoria)
  exportacao/   registro de conjuntos exportáveis, escritor CSV, rota /exportar/<conjunto>
  integridade/  verificador chamado pelo vigia
  cli.py        + painel web executar | integridade verificar
tests/apoio/oidc_falso.py   # provedor OIDC falso (stdlib + authlib.jose); fora da imagem de produção
migracoes/NNNN_acesso.sql, NNNN_integridade.sql   # número global atribuído no commit
```

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | A 010 não cria nem classifica item. A exportação de itens leva `papel` em coluna própria, igual à tela. |
| P2 A IA interpreta, não calcula | A 010 não usa IA. O padrão versionado guarda `origem` (`ia`/`humano`/`regra`), e o ajuste humano continua sujeito ao schema da feature. |
| P3 Humano no circuito | Toda decisão humana passa por `auditoria.registrar` com justificativa, quando a feature exige, na mesma transação da mudança. Não há rota que altere dado sem perfil `administradora`. |
| P4 Privacidade | Só o time fiscal tem perfil; sem perfil, a entrada é negada. Leitura não vê tabelas de referência individualizadas (suposição da D010-04). Os segredos do Entra ID ficam só em env ou cofre (`SecretStr`), o filtro de log os mascara e os tokens não são persistidos. A auditoria de upload guarda hash e contagens, nunca as linhas com CNPJ. A exportação não é guardada no servidor. IP e e-mail são dados pessoais mínimos, com finalidade de segurança e retenção dada pela D010-06 (RNF10). |
| P5 Falhar alto | Configuração inválida, provedor de teste em produção ou emissor fora de `login.microsoftonline.com` impedem o processo de subir. Token inválido, `state` reutilizado ou excesso de grupos geram evento `seguranca.login_recusado`. Hash divergente ou arquivo ausente geram evento de segurança. Falha da própria verificação gera evento operacional. Não existe `except: pass`. |
| P6 CPU primeiro | A web é leve. A verificação de hash tem orçamento por ciclo do `vigia`. O streaming fica disponível para a 007. |
| P7 Rastreabilidade | A auditoria guarda usuária, data (UTC), antes, depois, IP e sessão, e não pode ser alterada (gatilhos + REVOKE). O padrão "correção = nova versão" vale para todas as features, e a integridade dos originais é verificável. |
| P8 Simplicidade | Sem SPA, sem Node no build, sem Redis, sem chave de assinatura de cookie, sem fila nova, sem proxy reverso obrigatório. Quatro dependências de execução, justificadas na §9. |
| P9 pt-BR | Telas, erros, rotas, CSV (cabeçalhos e datas `dd/mm/aaaa hh:mm`), eventos e commits em pt-BR. `<html lang="pt-BR">`. Filtros Jinja convertem UTC para America/Sao_Paulo via `nucleo.tempo`. |
| P10 Cada informação a quem age | Perfis só para o time fiscal. Eventos `seguranca.*` têm esquema fechado (tipo, conta, origem, motivo, horário), sem dado fiscal, e a 009 os encaminha só à equipe ClearAI. SOC e TI interna não aparecem em lugar nenhum (decisão de 29/10/2026). |

## 4. Arquitetura

```mermaid
flowchart LR
  U["Navegador (desktop/celular)"] -- "HTTPS" --> WEB
  subgraph VM["VM on-prem (Nutanix) - Docker Compose"]
    subgraph WEB["processo web (uvicorn + FastAPI)"]
      MW["Cabeçalhos de segurança, sessão, CSRF"] --> AUT["Autorização: exige(Permissao)"]
      AUT --> ROT["Rotas das features 003, 006, 007, 008 e 010"]
      ROT --> AUD["auditoria.registrar (mesma transação)"]
      ROT --> EXP["Exportação CSV"]
      OIDC["Cliente OIDC (Authlib)"]
    end
    subgraph VIG["processo vigia (plano 001)"]
      V24["Regra das 24 h + batimentos"]
      INT["Verificação de integridade (orçamento por tique)"]
    end
    DB[("PostgreSQL: nucleo, acesso, integridade, schemas das features")]
    ARQ[["Arquivos imutáveis sha256/..."]]
    WEB --> DB
    ROT -- "uploads e evidências" --> ARQ
    INT --> ARQ
    INT --> DB
  end
  OIDC -- "descoberta, JWKS, token" --> ENTRA["Microsoft Entra ID (MFA por acesso condicional)"]
  U -- "login" --> ENTRA
  DB -- "eventos seguranca.*" --> F009["009 Alertas: equipe ClearAI"]
```

**Fluxo de login:**
1. Uma requisição sem sessão vai para `GET /entrar?destino=/caminho`. O painel grava `acesso.login_pendente` (`state`, `nonce`, verificador PKCE e hash de um cookie de navegador `__Host-painel_login`) e redireciona ao `authorize`.
2. `GET /auth/retorno`: consome o `state` uma única vez (`DELETE … RETURNING`) e confere o cookie de navegador. Troca o código por tokens (cliente confidencial) e valida o `id_token`: assinatura por JWKS, `iss` do tenant, `aud`, `exp`/`nbf`, `nonce` e `tid`.
3. Deriva o perfil (`roles` ou `groups`) e registra `acesso.usuaria_perfil` se ele mudou. Cria `acesso.sessao`, audita `login` e redireciona a `destino`, que só pode ser caminho relativo.
4. Sem perfil ou com falha de validação: 403 "Acesso não autorizado", auditoria `login_recusado` + evento `seguranca.login_recusado`, sem criar sessão.

**Fluxo de requisição autenticada:** o cookie identifica a sessão. O painel confere inatividade e tempo máximo, atualiza `ultimo_uso_em` no máximo uma vez por minuto e monta o `ContextoAcesso`. Métodos que alteram dados exigem CSRF. Depois vem `exige(Permissao)`, a rota executa e os dados e a auditoria são gravados numa única transação.

## 5. Modelo de dados

### 5.1 Extensão de `nucleo.auditoria`

```sql
ALTER TABLE nucleo.auditoria
  ADD COLUMN ator_id   text NULL,  -- oid do Entra ID (estável); NULL para sistema/CLI
  ADD COLUMN perfil    text NULL CHECK (perfil IN ('administradora','leitura')),
  ADD COLUMN ip        inet NULL,
  ADD COLUMN sessao_id uuid NULL,  -- acesso.sessao.id (nunca o token)
  ADD COLUMN item_id   uuid NULL;  -- item normativo relacionado (RF39: histórico de um item)
CREATE INDEX auditoria_em       ON nucleo.auditoria (ocorrido_em DESC);
CREATE INDEX auditoria_ator     ON nucleo.auditoria (ator, ocorrido_em DESC);
CREATE INDEX auditoria_entidade ON nucleo.auditoria (entidade, entidade_id, ocorrido_em DESC);
CREATE INDEX auditoria_item     ON nucleo.auditoria (item_id, ocorrido_em DESC) WHERE item_id IS NOT NULL;
```

- `ADD COLUMN` é DDL e não dispara os gatilhos de linha. As linhas da 001 ficam com NULL, e o INSERT da 001 continua válido.
- Convenções, validadas por enum pydantic em `nucleo.auditoria`, não por CHECK:
  - `ator` = e-mail em minúsculas (`preferred_username`).
  - `origem` = `web`, `cli` ou `vigia`.
  - `entidade` = `<schema>.<tabela>`.
  - `operacao` ∈ `criar`, `nova_versao`, `alterar`, `upload`, `exportar`, `login`, `logout`, `login_recusado`, `acesso_negado`, `perfil_alterado`.

### 5.2 Schema `acesso`

| Tabela | I | Conteúdo / chaves |
| --- | --- | --- |
| `sessao` | não (exceção declarada) | `id` uuid PK, `token_sha256` bytea UNIQUE, `csrf_token`, `ator_id`, `email`, `nome`, `perfil`, `criada_em`, `ultimo_uso_em`, `expira_em` (tempo máximo), `encerrada_em` NULL, `motivo_encerramento` (`logout`/`inatividade`/`expirada`/`perfil_alterado`), `ip_inicial` inet, `user_agent`. Só mudam `ultimo_uso_em`, `encerrada_em` e `motivo`. O `vigia` apaga sessões encerradas há mais de 30 dias; o histórico fica na auditoria. |
| `login_pendente` | não (exceção) | `estado_sha256` PK, `navegador_sha256`, `nonce`, `verificador_pkce`, `destino`, `criado_em`. Consumido uma vez; expira em 10 min. |
| `usuaria_perfil` | sim | `id`, `ator_id`, `email`, `nome`, `perfil` (NULL = sem perfil), `observado_em`, `sessao_id`. Inserida só quando perfil, e-mail ou nome mudam em relação à última linha. |

Visão `acesso.usuaria_vigente`: última linha por `ator_id`. A 006 a usa para listar responsáveis, e as telas, para exibir nomes.

### 5.3 Schema `integridade`

| Tabela | I | Conteúdo / chaves |
| --- | --- | --- |
| `verificacao` | sim | `id`, `iniciada_em`, `concluida_em`, `arquivos`, `bytes`, `divergentes`, `ausentes`, `permissao_incorreta`, `orfaos`, `resultado` (`concluida`/`falha`), `detalhe`. Gravada no fim de cada passada. |
| `achado` | sim | `id`, `verificacao_inicio` timestamptz, `sha256` text, `tipo` (`divergente`/`ausente`/`permissao`/`orfao`/`restabelecido`), `hash_encontrado` NULL, `detectado_em`. Um achado está "aberto" enquanto a última linha do mesmo `sha256` não for `restabelecido`. |
| `progresso` | não (exceção, 1 linha) | `iniciada_em`, `cursor_sha256`, `contadores` jsonb. Permite que a passada continue entre tiques do `vigia`. |

### 5.4 Padrão "correção = nova versão" (contrato para 002, 003, 004, 005 e 006)

| Elemento | Regra |
| --- | --- |
| Entidade estável | `<x>` (I): `id`, `criado_em` (e chave natural, quando houver) |
| Versões | `<x>_versao` (I): `id`, `<x>_id`, `numero` UNIQUE com `<x>_id`, `versao_anterior_id` NULL, `origem` (`ia`/`humano`/`regra`/`sistema`), `autor`, `justificativa`, `criado_em`, campos de negócio |
| Vigente | Visão `<x>_vigente` = maior `numero` por entidade |
| Concorrência | O formulário envia `numero_base`; o INSERT usa `numero_base + 1`. Conflito no UNIQUE → "Outra pessoa salvou uma versão mais nova; recarregue" (sem sobrescrever) |
| Imutabilidade | `SELECT nucleo.tornar_imutavel('<schema>.<x>_versao')` na migração; o teste de catálogo da 001 cobre a tabela |
| Auditoria | Mesma transação: `operacao='nova_versao'`, `antes` = versão anterior, `depois` = nova, `item_id` quando houver item normativo |
| Estado mutável | Só como **exceção declarada no plano da feature** (como `batimento` e `sessao`), com auditoria de antes e depois na mesma transação. Para o status das ações (006), recomenda-se registrar cada mudança como uma nova linha imutável de histórico de status, mas a decisão final é do plano 006 |

## 6. Contratos com outras features

Interfaces (contrato, não código de produção):

```python
class Perfil(StrEnum): ADMINISTRADORA = "administradora"; LEITURA = "leitura"
class Permissao(StrEnum): VER, EDITAR_PERFIL, ALTERAR_MAPA, UPLOAD_REFERENCIA, REVISAR_DIAGNOSTICO,
    GERIR_ACOES, RECLASSIFICAR, CADASTRAR_NORMA, VER_REFERENCIA_INDIVIDUAL, EXPORTAR,
    VER_AUDITORIA, EXPORTAR_AUDITORIA, USAR_CHATBOT
@dataclass(frozen=True)
class ContextoAcesso: ator: str; ator_id: str; nome: str; perfil: Perfil; sessao_id: UUID; ip: str | None
    def pode(self, p: Permissao) -> bool
def exige(p: Permissao) -> ContextoAcesso            # dependência FastAPI; 403 + auditoria + evento
def registrar(cur, ator: ContextoAcesso | AtorSistema, entidade, entidade_id, operacao,
              antes=None, depois=None, justificativa=None, item_id=None) -> None
class Exportavel(Protocol):
    codigo: str; titulo: str; permissao: Permissao; colunas: list[Coluna]
    def linhas(self, cur, ctx: ContextoAcesso, filtros: BaseModel) -> Iterable[dict]  # mesma consulta da tela
def receber_upload(arquivo, tipos: set[str], max_mb: int) -> RegistroArquivo       # grava em nucleo.arquivo
```

Matriz `Permissao` → perfil (`acesso/autorizacao.py`, fonte única):

| Permissão | administradora | leitura |
| --- | --- | --- |
| `VER` | sim | sim |
| `EDITAR_PERFIL`, `ALTERAR_MAPA`, `UPLOAD_REFERENCIA`, `REVISAR_DIAGNOSTICO`, `GERIR_ACOES`, `RECLASSIFICAR`, `CADASTRAR_NORMA` | sim | não |
| `VER_REFERENCIA_INDIVIDUAL` | sim | **não** (suposição da D010-04) |
| `EXPORTAR` | sim | sim (só o que vê) |
| `VER_AUDITORIA`, `EXPORTAR_AUDITORIA` | sim | não |
| `USAR_CHATBOT` | sim | sim (suposição da D007-01) |

| Feature | Recebe desta base |
| --- | --- |
| **003** (fase A, a partir de 05/11) | Layout, `exige(EDITAR_PERFIL / ALTERAR_MAPA / UPLOAD_REFERENCIA)`, CSRF nos formulários, `receber_upload` (hash em `nucleo.arquivo`), `registrar` com `operacao='upload'` e `depois={tabela, sha256, aceitas, rejeitadas}` (sem linhas), padrão versionado para Perfil e Mapa (§5.4), componente de histórico. Registra `Exportavel` para Mapa e tabelas de referência (estas com `VER_REFERENCIA_INDIVIDUAL`). |
| **006** | `exige(REVISAR_DIAGNOSTICO / GERIR_ACOES)`; evidências por `receber_upload` (entram na verificação de integridade, CA010-08); `acesso.usuaria_vigente` para responsáveis; padrão versionado para diagnóstico ajustado; `Exportavel` para diagnósticos e ações. |
| **007** | Rota `POST /chat/perguntas` (CSRF) e `GET /chat/perguntas/<id>/fluxo` com `text/event-stream` (função utilitária `resposta_em_fluxo`), `exige(USAR_CHATBOT)`, `estatico/fluxo.js` com aviso de espera e `aria-live`. Auditoria de perguntas conforme D007-03. |
| **008** | `base.html` com marcos ARIA, link "Pular para o conteúdo", cabeçalho (nome, perfil, Sair, alternar tema), bloco "Atualizado em dd/mm/aaaa hh:mm (horário de São Paulo)" e aviso de fonte com falha, lidos de `coleta.ultima_atualizacao` em **toda** tela (DSH-07); `ctx.pode()` nos templates para esconder botões (CA008-12, sem substituir a checagem no servidor); tokens de cor que atendem a WCAG 2.1 AA nos dois temas; tabela responsiva (≥ 360 px); componente de histórico (CA010-07); verificação axe no CI; `Exportavel` para itens. |
| **009** | Eventos `seguranca.*` (tabela abaixo) com esquema pydantic fechado, categoria `seguranca` → só equipe ClearAI. `chave_agrupamento` permite um alerta para várias tentativas (CA009-13). |
| **002, 004, 005** | Padrão versionado (§5.4) para classificação, avaliação de relevância e diagnóstico, com `item_id` na auditoria (RF39) e componente de histórico. |

Eventos novos (esquemas em `painel/nucleo/eventos/esquemas.py`, `versao_esquema = 1`):

| Evento (`tipo`) | Categoria | Payload | `chave_agrupamento` |
| --- | --- | --- | --- |
| `seguranca.login_recusado` | seguranca | `conta` (e-mail ou "desconhecida"), `origem` (IP), `motivo` (`sem_perfil`/`token_invalido`/`estado_invalido`/`erro_provedor`/`excesso_grupos`/`tenant_invalido`), `ocorrido_em` | `login:<conta>` |
| `seguranca.acesso_negado` | seguranca | `conta`, `perfil`, `origem`, `metodo`, `rota` (modelo da rota, sem parâmetros), `permissao`, `motivo` (`perfil`/`csrf`), `ocorrido_em` | `negado:<conta>` |
| `seguranca.permissao_alterada` | seguranca | `conta`, `perfil_anterior`, `perfil_novo` (NULL = removido), `ocorrido_em` | `perfil:<conta>` |
| `seguranca.integridade_divergente` / `seguranca.integridade_ausente` / `seguranca.integridade_permissao` | seguranca | `sha256`, `hash_encontrado` (só divergente), `tipo_mime`, `criado_em` do arquivo, `ocorrido_em` | `integridade:<sha256>` |
| `seguranca.integridade_restabelecida` | seguranca | `sha256`, `aberto_desde`, `ocorrido_em` | `integridade:<sha256>` |
| `integridade.verificacao_falhou` | operacional | `motivo`, `ocorrido_em` | `integridade:verificacao` |
| `integridade.arquivo_orfao` | operacional | `quantidade`, `exemplos` (até 5 hashes) | `integridade:orfaos` |

Requisições **sem sessão** não geram auditoria nem evento: vão para o login, e o log registra só o nível INFO. Isso evita encher uma tabela imutável com ruído anônimo.

## 7. Configuração

### 7.1 Variáveis de ambiente (prefixo `PAINEL_`)

| Variável | Uso | Ausente ou inválida |
| --- | --- | --- |
| `PAINEL_WEB_URL_PUBLICA` | Base do `redirect_uri` (`<url>/auth/retorno`); `https://` fora de dev | não sobe |
| `PAINEL_WEB_PORTA`, `PAINEL_WEB_TLS_CERT`, `PAINEL_WEB_TLS_CHAVE` | uvicorn; TLS direto quando não há proxy (D010-11) | sem certificado fora de dev → não sobe, salvo se `PAINEL_WEB_PROXIES_CONFIAVEIS` estiver definido |
| `PAINEL_WEB_PROXIES_CONFIAVEIS` | IPs dos proxies dos quais se aceita `X-Forwarded-For` | IP do socket |
| `PAINEL_AUTH_PROVEDOR` | `entra` ou `teste` | `teste` com `PAINEL_AMBIENTE` ≠ `dev` → não sobe |
| `PAINEL_ENTRA_TENANT_ID`, `PAINEL_ENTRA_CLIENT_ID` | Emissor `https://login.microsoftonline.com/<tenant>/v2.0` | não sobe |
| `PAINEL_ENTRA_CLIENT_SECRET` (`SecretStr`) **ou** `PAINEL_ENTRA_CERTIFICADO` | Autenticação do cliente (cofre ou env; D010-10) | não sobe |
| `PAINEL_PERFIL_FONTE` | `roles` ou `groups` (D010-01) | não sobe |
| `PAINEL_PERFIL_ADMINISTRADORA`, `PAINEL_PERFIL_LEITURA` | Valor do app role (ex.: `Painel.Administradora`) ou id do grupo | administradora ausente → não sobe; leitura pode ficar vazia |
| `PAINEL_SESSAO_INATIVIDADE_MIN` / `PAINEL_SESSAO_MAXIMA_H` | Padrão 30 min / 8 h (suposição da D010-03) | padrão |
| `PAINEL_LOGOUT_ENTRA` | `true` redireciona ao `end_session_endpoint` depois de encerrar a sessão local (D010-12) | `false` |
| `PAINEL_EXIGIR_MFA_CLAIM` | Defesa adicional: exige `mfa` em `amr` se o tenant emitir o claim | `false` |
| `PAINEL_CSV_SEPARADOR`, `PAINEL_CSV_BOM` | `;` e `true` (D010-05) | padrão |
| `PAINEL_EXPORTACAO_MAX_LINHAS` | Padrão 50 000 (D010-14) | padrão |
| `PAINEL_INTEGRIDADE_HORA`, `PAINEL_INTEGRIDADE_ORCAMENTO_S` | Início da passada diária (03:00 de São Paulo) e segundos por tique do `vigia` (60) | padrão |

O `.env.exemplo` lista as variáveis sem valores. O teste de segredos da 001 (CA001-14) passa a incluir o segredo do cliente e os tokens do provedor falso.

### 7.2 Registro no Entra ID (runbook, T13)

- Aplicativo de locatário único, plataforma Web, `redirect_uri` = `<url>/auth/retorno`, escopos `openid profile email`, sem permissões do Graph.
- **Se D010-01 = app roles:** definir `Painel.Administradora` e `Painel.Leitura` e atribuir pessoas ou grupos no aplicativo empresarial. O claim usado é `roles`.
- **Se D010-01 = grupos:** "Group claims → Grupos atribuídos ao aplicativo" (emite só esses grupos e evita o excesso de grupos). O claim usado é `groups`, com ids. Se vier `_claim_names` (excesso), o login é recusado com `excesso_grupos`.
- "Atribuição obrigatória": D010-08. Para o CA010-02 valer como escrito, ela precisa ser **Não**.
- MFA: política de acesso condicional do tenant, voltada a este aplicativo (RNF06, D010-03).
- Segredo ou certificado com validade registrada e lembrete de rotação (risco na §12).

### 7.3 Compose

Serviço `web`: mesma imagem, `command: painel web executar`, `depends_on: migrar`, `restart: unless-stopped`, healthcheck `GET /saude` (sem sessão e sem dados). Em dev, o perfil `dev` acrescenta o serviço `oidc-teste` (`python -m tests.apoio.oidc_falso`, a partir do código-fonte montado; o `Dockerfile` de produção não copia `tests/`).

## 8. Decisões técnicas (ADRs curtos)

**ADR-01 Base web: FastAPI + Jinja2, renderização no servidor.** *(Revisto em 15/12/2026 pelo Kaike: a interface oficial passa a ser o React sobre a API `/api`. Ver "Atualização de 15/12/2026" no fim deste plano. O texto abaixo fica como histórico.)*
- Contexto: as telas de 003, 006, 007 e 008 são formulários, tabelas, filtros e um chat com streaming; a equipe é pequena e o projeto é só Python.
- Decisão: FastAPI com rotas síncronas e Jinja2. JS próprio mínimo (tema, streaming), sem etapa de build e com melhoria progressiva: formulários funcionam sem JS.
- Alternativas: SPA React/Vite + API (Node no build, API e CSRF em duplicidade, estado no cliente, P8); Django (ORM e migrações conflitam com o ADR-02 do plano 001); Flask (viável, mas sem a injeção de dependências usada por `exige()` e sem a integração com pydantic e OpenAPI, útil para o RNF25 no futuro); htmx (adiado, mas pode entrar como arquivo único incorporado ao repositório se a 008 mostrar necessidade).
- Consequência: acessibilidade e tema resolvidos no HTML e CSS; uvicorn com uma réplica basta; sessão no banco permite subir réplicas depois.

**ADR-02 OIDC genérico com Authlib e provedor de teste falso.**
- Decisão: fluxo de código + PKCE + `state` + `nonce`, cliente confidencial e validação completa do `id_token`. O mesmo código atende o Entra ID e o provedor falso. Depois do login, `access_token`, `refresh_token` e `id_token` são descartados, porque não há chamada ao Graph.
- Alternativas: MSAL (específico da Microsoft, não atende o provedor de teste com o mesmo código); validação manual com PyJWT (criptografia escrita à mão); botão "entrar como" só em dev (não exercita o fluxo real no CI).
- Consequência: CI sem tenant; uma configuração errada em produção impede o processo de subir.

**ADR-03 Perfil por app roles ou grupos, escolhido por configuração.**
- Decisão: `PAINEL_PERFIL_FONTE` define o claim, e os valores mapeiam para os perfis. Sem perfil: recusado. Com os dois perfis: vale `administradora` e o log registra aviso (suposição).
- Consequência: a D010-01 vira só configuração; nenhuma migração.

**ADR-04 Sessão no servidor (PostgreSQL), cookie opaco.**
- Decisão: token aleatório de 256 bits; só o hash fica no banco. Cookie `__Host-`, Secure, HttpOnly, SameSite=Lax. Expiração por inatividade e por tempo máximo, e logout que revoga a sessão de fato.
- Alternativas: cookie assinado (exige chave secreta e não permite revogar); Redis (peça nova, P8).
- Consequência: uma escrita a cada minuto por usuária ativa, irrelevante neste volume. Mudança de papel no Entra ID só é vista no próximo login, no máximo depois de `PAINEL_SESSAO_MAXIMA_H`.

**ADR-05 CSRF: token sincronizador + `Origin`.**
- Decisão: POST, PUT, PATCH e DELETE exigem token (campo oculto ou cabeçalho `X-CSRF-Token`) igual ao da sessão, e `Origin` ou `Referer` igual a `PAINEL_WEB_URL_PUBLICA`. Nenhum efeito colateral por GET; a exportação também é POST, para que outro site não gere registros falsos de auditoria.
- Consequência: CSRF inválido → 403 e auditoria `acesso_negado` com motivo `csrf`.

**ADR-06 Autorização declarativa por rota + filtro por perfil nas consultas.**
- Decisão: cada rota declara `exige(Permissao.X)`. As consultas recebem `ContextoAcesso` e aplicam o recorte do perfil, por exemplo as colunas individualizadas. Um teste percorre `app.routes` e falha se alguma rota não tiver permissão declarada (exceções explícitas: `/saude`, `/entrar`, `/auth/retorno`, `/estatico`).
- Alternativa: checagem dentro do corpo de cada rota (fácil de esquecer).

**ADR-07 Auditoria gravada pela aplicação, na mesma transação.**
- Decisão: `registrar()` recebe o cursor da transação da mudança. Colunas novas anuláveis (§5.1). Login, logout e negações vão em transação própria.
- Alternativas: gatilho genérico com `SET LOCAL painel.ator` (não captura justificativa nem contexto da operação; também precisaria do ator vindo da aplicação); log em arquivo (não consultável).
- Consequência: coerente com o ADR-06 do plano 001; os testes de cada feature verificam a linha de auditoria.

**ADR-08 Correção = nova versão (§5.4) como padrão de todas as features.**
- Decisão: tabelas `*_versao` imutáveis, visão `*_vigente`, concorrência otimista pelo UNIQUE e componente Jinja `historico_versoes` (vigente marcada com o texto "Vigente", não só por cor).
- Alternativa: tabela mutável com histórico gerado por gatilho (inverte a garantia de P7).

**ADR-09 Integridade no `vigia`, limitada a um tempo por tique.**
- Decisão: uma passada por dia a partir de `PAINEL_INTEGRIDADE_HORA`, em ordem de `sha256`, com até `PAINEL_INTEGRIDADE_ORCAMENTO_S` por tique e cursor em `integridade.progresso`. A regra das 24 h nunca atrasa mais que o orçamento. A passada:
  - recalcula o hash;
  - confere existência e modo `0444`;
  - no fim, lista os arquivos órfãos no disco.
- Eventos: só ao **abrir** um achado e ao restabelecê-lo, sem repetir a cada passada.
- Alternativas: thread ou processo separado (peça a mais); verificar só por amostragem (não atende "originais e evidências").
- Consequência: a passada completa pode levar mais de um tique; com o volume atual, cabe na madrugada.

**ADR-10 Exportação CSV pela mesma consulta da tela.**
- Decisão: um `Exportavel` por conjunto, com a mesma função de consulta da tela, os mesmos filtros e o mesmo `ContextoAcesso`. O arquivo é gerado em memória até `PAINEL_EXPORTACAO_MAX_LINHAS`; acima disso, mensagem pedindo filtro. Formato:
  - UTF-8 com BOM, separador `;`, linhas terminadas em CRLF, aspas mínimas;
  - datas `dd/mm/aaaa hh:mm` em São Paulo;
  - cabeçalhos em pt-BR.
- Escape: células de texto que começam com `=`, `+`, `-`, `@`, TAB ou CR recebem o prefixo `'`. Números tipados não são escapados.
- Auditoria (`exportar`) gravada antes do envio da resposta, com `depois={conjunto, filtros, colunas, linhas, sha256}`.
- Alternativas: streaming sem limite (auditoria antes de saber se terminou); guardar o arquivo (duplica dados, P4).

**ADR-11 Papel de banco: manter `painel_app` no processo `web`.**
- Decisão: sem papel novo no MVP; a imutabilidade vale por gatilhos para qualquer papel.
- Alternativa: papel `painel_web` com privilégio mínimo (mais seguro, mas exige mudar `tornar_imutavel()` e conceder permissões em todas as migrações). Fica como endurecimento depois do MVP (§12).

**ADR-12 Base web adiantada em duas fases.**
- Contexto: a 003 (28/10 a 06/11) precisa de telas, autorização (CA003-02) e auditoria com usuária, mas a 010 está agendada para 16 a 20/11.
- Decisão:
  - **Fase A (T00 a T06), de 30/10 a 05/11:** web, layout, sessão, provedor de teste, autorização, auditoria e padrão versionado.
  - **Fase B (T07 a T14), de 16 a 20/11:** Entra ID real, eventos de segurança, tela de auditoria, exportação, integridade e acessibilidade.
  - A 003 é aceita em dev e homologação com o provedor de teste e só vai para produção depois do T07.
- Alternativa: a 003 entrega serviços e CLI (`--ator`, como a 001) na semana dela e as telas em 16 a 20/11, o que sobrecarrega a semana da 008.

## 9. Dependências e justificativas

| Dependência | Justificativa (1 linha) | Alternativa descartada |
| --- | --- | --- |
| fastapi | Injeção de dependências para `exige()`, integração com pydantic (já usado) e OpenAPI pronta para o RNF25 | Flask, Django, Starlette pura (ADR-01) |
| uvicorn (sem extras) | Servidor ASGI com TLS e cabeçalhos de proxy, numa só peça | gunicorn + workers (peça a mais para uma VM com poucas usuárias) |
| jinja2 | Templates no servidor com autoescape | SPA React (ADR-01) |
| python-multipart | Exigida pelo FastAPI para formulários e uploads (003, 006) | — |
| authlib | OIDC genérico (descoberta, JWKS, PKCE, validação do `id_token`) para o Entra ID e para o provedor falso | msal; PyJWT com validação manual (ADR-02) |
| cryptography (transitiva) | RS256 no Authlib; chaves do provedor falso | — |
| playwright + axe-core (dev/CI) | Verificação automática WCAG 2.1 AA nos dois temas (CA008-13), no Python | pa11y ou Lighthouse CI (Node no CI) |

Sem dependência nova para: sessão (PostgreSQL), CSRF, CSV (`csv` da stdlib), formatação de datas pt-BR (`nucleo.tempo`), CSS (próprio, sem framework; identidade visual pendente na D008-03), JS (próprio), cliente HTTP de teste (o `TestClient` usa httpx, que já é dependência) e provedor OIDC falso (`http.server` da stdlib + `authlib.jose`).

## 10. Estratégia de testes

Base: a do plano 001. Acréscimos:
- `tests/apoio/oidc_falso.py`: provedor OIDC em `http.server` com descoberta, JWKS e `authorize`/`token`, emitindo `id_token` no formato v2.0 do Entra ID (`iss`, `aud`, `tid`, `oid`, `preferred_username`, `roles` ou `groups`, `nonce`). Pode ser configurado para gerar tokens defeituosos.
- Cliente de teste com cookies, CSRF real e relógio falso.
- **Nenhum teste usa o tenant real.** O teste com o tenant é um roteiro manual de homologação (T07).

| CA | Tipo | Como testar |
| --- | --- | --- |
| 01 | integração | `GET /` sem sessão → 302 para `authorize` com `code_challenge`, `state` e `nonce`; o provedor falso devolve o código; `/auth/retorno` cria sessão `administradora` e auditoria `login`. Parametrizado para `roles` e `groups`. Negativos: `iss`, `aud`, `tid` ou `nonce` errados, token expirado, `alg=none`, `kid` desconhecido, `state` reutilizado, cookie de navegador ausente, `destino` absoluto (redirecionamento aberto) → recusa e `seguranca.login_recusado`. Unidade: mapeamento de claims, inclusive `_claim_names`. |
| 02 | integração | Token válido sem papel → 403 com "Acesso não autorizado" em pt-BR; nenhuma linha em `acesso.sessao`; auditoria `login_recusado` com motivo `sem_perfil` e IP; evento `seguranca.login_recusado` com `chave_agrupamento=login:<conta>`. |
| 03 | integração | Sessão `leitura`, POST de upload com CSRF válido → 403; nenhuma carga e nenhum `nucleo.arquivo` novo; auditoria `acesso_negado` e evento. Sem CSRF → 403 motivo `csrf`. Teste de cobertura: toda rota declara permissão. Até a 003 existir, usa uma rota de teste com `exige(UPLOAD_REFERENCIA)`. |
| 04 | integração | Serviço da 003 que altera a lista de exclusão (ou entidade de teste no padrão §5.4 enquanto a 003 não existir): linha de auditoria com `ator`, `ator_id`, `perfil`, `ip`, `sessao_id`, `antes` e `depois` iguais às versões e justificativa. |
| 05 | integração | UPDATE, DELETE e TRUNCATE em `nucleo.auditoria` como `painel_app` **e** como dono → erro `P0001`. Teste de rotas: nenhuma rota faz UPDATE ou DELETE em auditoria (busca no código e no catálogo de rotas). |
| 06 | integração | Teste de catálogo da 001 estendido às tabelas da 005; UPDATE em diagnóstico como `painel_app` → recusado. Até a 005 existir, valida o padrão §5.4 numa tabela de teste. **Fechamento depende da 005** (T14). |
| 07 | integração | Item com 3 versões de classificação (tabelas da 002, ou de teste até lá): o HTML do histórico tem 3 entradas com autor ou origem e data `dd/mm/aaaa hh:mm`, e a vigente tem o texto "Vigente". |
| 08 | integração | Arquivo salvo por `nucleo.arquivos`; o teste altera os bytes (com `chmod` antes). Um ciclo do `vigia` com relógio falso → `seguranca.integridade_divergente` com hash esperado e hash encontrado. Segundo ciclo: sem evento repetido. Arquivo apagado → `integridade_ausente`. Conteúdo restaurado → `integridade_restabelecida`. Orçamento por tique respeitado (cursor avança). Teste de importação: o verificador não importa `painel.web`. |
| 09 | integração | Sessão `leitura`: `POST /exportar/auditoria` → 403 e auditoria. Exportação de itens com filtro X: os ids do CSV são iguais aos ids da tela com o mesmo filtro, e as colunas individualizadas ficam ausentes (D010-04). |
| 10 | unidade + integração | Tabela de casos do escape (`=`, `+`, `-`, `@`, TAB, CR, texto normal, número negativo tipado). Item com título `=HYPERLINK("http://x")` → célula `'=HYPERLINK(...`. O arquivo começa com BOM, usa `;` e CRLF e é relido com `csv` sem perda. |
| 11 | integração | Depois da exportação: auditoria `exportar` com usuária, `depois.conjunto`, `depois.filtros`, `linhas` e `sha256` igual ao hash do corpo recebido. |

Testes de base (sem CA):
- Sessão: expira por inatividade e por tempo máximo (relógio falso). Depois do logout, o mesmo cookie → login.
- Cookies e segurança: flags dos cookies; cabeçalhos CSP (`default-src 'self'`; scripts só próprios), HSTS, `X-Content-Type-Options`, `Referrer-Policy` e `frame-ancestors 'none'`.
- Configuração: `PAINEL_AMBIENTE=producao` com provedor `teste` não sobe.
- Interface: datas em São Paulo; `lang="pt-BR"`; Playwright + axe em `base.html`, página 403 e tela de auditoria nos dois temas, com navegação por teclado (base do CA008-13).

## 11. Ordem de implementação

Um commit por tarefa, em pt-BR, com teste junto. Nada começa antes da aprovação da spec e deste plano. As tarefas T00 a T06 dependem das T00 a T04 do plano 001.

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| **Fase A** | **30/10 a 05/11, libera a 003** | | |
| T00 | Migração `NNNN_acesso.sql`: colunas e índices de `nucleo.auditoria`, schema `acesso` (`sessao`, `login_pendente`, `usuaria_perfil` imutável, visão `usuaria_vigente`); teste de catálogo | 05 (parte) | T02 do plano 001 |
| T01 | `painel.web`: fábrica do app, `painel web executar`, serviço `web` no Compose, `/saude`, `base.html` (marcos ARIA, pular para o conteúdo, "Atualizado em", tema por cookie + `prefers-color-scheme`), CSS com tokens AA, filtros de data São Paulo, páginas de erro 403/404/500 em pt-BR, cabeçalhos de segurança | base 008 | — |
| T02 | Sessão (cookie, expiração, logout `POST /sair`) + CSRF (token + `Origin`) | base | — |
| T03 | Cliente OIDC (Authlib) + `tests/apoio/oidc_falso.py` + perfil `oidc-teste` no Compose de dev + mapeamento `roles`/`groups` + trava de produção | 01, 02 (com provedor falso) | — |
| T04 | Autorização: `Permissao`, matriz, `exige()`, `ContextoAcesso`, 403 + auditoria; teste de cobertura de rotas | 03 | D010-04, D007-01 (padrões assumidos) |
| T05 | `auditoria.registrar` com contexto da requisição; auditoria de `login`, `logout` e `login_recusado`; `receber_upload` | 04 (parte) | — |
| T06 | Padrão versionado: utilitário de nova versão com controle otimista + macro `historico_versoes` + documentação para 002 a 006 | 07 (parte) | — |
| **Fase B** | **16 a 20/11** | | |
| T07 | Entra ID real: configuração, roteiro de homologação com o tenant (login, sem papel, MFA por acesso condicional), checagem opcional do `amr` | 01, 02 (homologação) | **D010-01**, D010-03, D010-08, D010-10 |
| T08 | Eventos `seguranca.login_recusado`, `acesso_negado` e `permissao_alterada` (detectado no login via `usuaria_perfil`); esquemas e agrupamento | 02, 03 | — |
| T09 | Tela de auditoria: filtros por usuária, entidade, id, item e período; paginação por chave; antes e depois em visão legível; só `VER_AUDITORIA` | RF39 | — |
| T10 | Exportação: registro `Exportavel`, escritor CSV, `POST /exportar/<conjunto>`, auditoria, exportação de auditoria | 09, 10, 11 | D010-05, D010-14 (padrões) |
| T11 | Integridade: `painel.integridade`, chamada no laço do `vigia`, `painel integridade verificar` (manual), schema `integridade` | 08 | D010-13 (padrão diário) |
| T12 | Acessibilidade de base no CI (Playwright + axe, teclado, dois temas) | base CA008-13 | — |
| T13 | Runbook: registro no Entra ID (§7.2), rotação de segredo, TLS e proxies, leitura da auditoria | implantação | D010-07, D010-11 |
| T14 | Fechamento com as tabelas reais: CA010-06 (diagnóstico da 005), CA010-07 (classificação da 002), CA010-04 (lista de exclusão da 003), exportações de 003, 006 e 008 registradas | 04, 06, 07 | 002, 003, 005 e 006 entregues |

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| Registro do aplicativo e papéis no Entra ID dependem do administrador do tenant (D010-01, D010-08) | Produção sem login em 20/11 | Fase A com provedor de teste; pedir o registro já na semana de 03/11; ADR-03 torna a resposta só configuração |
| Fase A disputa a semana de 001, 002 e 003 | Atraso da 003 | T00 a T06 pequenas; alternativa do ADR-12 (003 só com serviços e CLI) |
| Segredo do cliente expira (no máximo 24 meses) | Ninguém entra | Validade registrada no runbook e lembrete; certificado como opção (D010-10); `login_recusado` com `erro_provedor` alerta a equipe ClearAI |
| "Atribuição obrigatória = Sim" | CA010-02 não auditável pelo painel | D010-08; se ficar "Sim", a auditoria do caso fica nos registros de entrada do Entra ID |
| Papel removido no Entra ID continua valendo até a sessão expirar | Acesso indevido por até 8 h | Tempo máximo de sessão curto; detecção no próximo login; revogação manual de sessão pela equipe ClearAI (CLI, fora do MVP se não pedida) |
| Superusuário do banco desliga gatilhos e altera a auditoria | Trilha adulterada | Fora do escopo (sem assinatura ICP-Brasil); acesso de DBA restrito à equipe ClearAI; backups (RNF16); encadeamento de hash fica para depois |
| IP errado atrás de proxy ou NAT | Auditoria imprecisa | `PAINEL_WEB_PROXIES_CONFIAVEIS`; D010-11 |
| Verificação de hash concorre com o I/O do disco | Lentidão de madrugada | Orçamento por tique e horário configurável |
| Excel converte campos ao abrir o CSV (CNPJ, datas) | Dado deformado na planilha | CNPJ como texto formatado (`00.000.000/0000-00`); datas como texto `dd/mm/aaaa hh:mm`; D010-05 |
| Auditoria cresce com login, logout e negações | Consulta lenta em 5 anos | Índices da §5.1; paginação por chave; nada de auditoria para requisições anônimas |
| Regressão de acessibilidade em telas das features | CA008-13 falha tarde | axe no CI desde a T12 em toda tela nova; componentes de base acessíveis |

## 13. Suposições e dúvidas

| ID | Situação | Suposição do plano | Se a resposta for outra |
| --- | --- | --- | --- |
| D010-01 | aberta | Sem preferência; código e configuração suportam `roles` e `groups` (recomendação técnica: app roles, porque o claim é pequeno e sem risco de excesso) | Só configuração (`PAINEL_PERFIL_FONTE` e valores) |
| D010-03 | aberta | Inatividade de 30 min e tempo máximo de 8 h; MFA pelo acesso condicional do tenant; checagem do `amr` desligada | Só configuração; se o tenant não tiver acesso condicional, MFA fica sem garantia e o tema volta à constituição (RNF06) |
| D010-04 | aberta | `leitura` **não** vê tabelas de referência individualizadas (P4, RN25) | Uma linha na matriz (`VER_REFERENCIA_INDIVIDUAL`) |
| D010-05 | aberta | UTF-8 com BOM e `;` | `PAINEL_CSV_SEPARADOR=,`, `PAINEL_CSV_BOM=false` |
| D010-06 | aberta | Sem expurgo; no mínimo 5 anos (RNF14), igual à D001-09 | Procedimento de manutenção com papel próprio (ADR-07 do plano 001) |
| D010-07 | aberta | Acesso pela rede interna ou VPN; o celular acessa via VPN | Exposição à internet exige TLS público, possivelmente WAF/F5 à frente, `PAINEL_WEB_PROXIES_CONFIAVEIS` e revisão de CSP e HSTS; o código não muda |
| D007-01 | aberta (007) | `leitura` usa o chatbot | Uma linha na matriz |
| **D010-08** | **nova** (registrada na spec) | "Atribuição obrigatória" = **Não**, para que o painel recuse e audite a conta sem papel (CA010-02) | Com "Sim", a recusa acontece no Entra ID e o CA010-02 precisa ser reescrito |
| **D010-09** | **nova** (registrada na spec) | No MVP, só Bianca e Katiane, ambas `administradora`; `leitura` existe, mas sem titular | Se alguém do time fiscal entrar como `leitura`, D010-04 e D007-01 passam a ter efeito prático |
| **D010-10** | **nova** (registrada na spec) | Segredo de cliente no cofre ou em env, rotacionado pela equipe ClearAI | Certificado (`PAINEL_ENTRA_CERTIFICADO`) já previsto |
| **D010-11** | **nova** (registrada na spec) | TLS terminado no uvicorn, sem proxy | Proxy ou balanceador corporativo: definir `PAINEL_WEB_PROXIES_CONFIAVEIS` e dispensar o certificado local |
| **D010-12** | **nova** (registrada na spec) | Logout encerra só a sessão local (texto da spec) | `PAINEL_LOGOUT_ENTRA=true` também encerra a sessão Microsoft |
| **D010-13** | **nova** (registrada na spec) | Verificação diária às 03:00 de São Paulo; arquivo órfão gera só aviso operacional | Só configuração; órfão como evento de segurança muda o esquema do evento |
| **D010-14** | **nova** (registrada na spec) | Limite de 50 000 linhas por exportação | Só configuração |
| — | suposição | Usuária com os dois papéis = `administradora` | Tratar como erro de configuração e recusar o login |
| — | suposição | "Login falho" (spec §5.3, CA009-13) = recusas vistas pelo painel (sem perfil, token ou `state` inválido, erro do provedor). Senha ou MFA errados ficam nos registros de entrada do Entra ID | Exigir senha ou MFA falhos no alerta pede a integração com os registros de entrada do Entra ID via Graph (dependência e permissão novas) |
| — | suposição | "Alteração de permissão" = mudança de perfil detectada no login seguinte | Detecção em tempo real exige o Graph (consulta periódica de atribuições); fora do MVP |
| — | resolvida (29/10/2026) | Spec ajustada: §5.4 inclui versões do Perfil Fiscal e do Mapa, cargas de CSV e evidências; §5.3 tem filtro por item (RF39) e esclarece "login recusado" e "alteração de perfil"; §5.5 inclui as tabelas de referência (só administradora) e TAB e CR na injeção de fórmula | — |
| — | resolvida (29/10/2026) | `validacao-requisitos.md` §2 recebeu nota: a tabela registra o estado original das specs, já corrigido | — |
| — | suposição | Docker/Compose na VM (igual ao plano 001) | Unidade systemd para `painel web executar` |

## Adendo (01/12/2026) — demo e respostas de 30/11

> **Exceção de processo.** O código da demo foi escrito antes da aprovação formal da spec e deste plano, como
> exceção autorizada pelo usuário em 30/11/2026, para a demo de 01/12/2026 (código até o commit `e3710b5`).
> As seções acima não foram reescritas: este adendo registra o que mudou com as respostas de 30/11, as
> contradições encontradas e o que ficou fora da demo. O plano deve ser revisado antes das tarefas definitivas.
>
> **Presumidos.** O que depende do fiscal, do ADM do M365 ou da TI segue com valor presumido: `PRESUMIDO(<id>)` no
> código e na configuração e, na tela, o selo "Presumido · aguardando validação fiscal". Esses itens estão no
> checklist do time com o status "Aguardando validação fiscal".
>
> **Ambiente da demo.** Banco separado `painel_demo`, só dados fictícios (`painel demo semear`, etapas 003 a 009),
> `PAINEL_AMBIENTE=demo`, login de teste e IA pelo adaptador `fixo`. Roteiro: `docs/demo-roteiro.md`.

### Fase A para a demo

| Tema | Decisão da demo | Efeito no plano |
|---|---|---|
| Login | **Login genérico só em dev/demo**: provedor `teste` (contas em `PAINEL_LOGIN_TESTE_CONTAS`, hash scrypt da biblioteca padrão), aceito só com `PAINEL_AMBIENTE` `dev` ou `demo`; em produção o processo não sobe | Exceção à spec §5.1 ("sem login local em produção"), só fora de produção |
| OIDC | **Para depois**: Microsoft Entra ID atrás da mesma interface de provedor | T03 e T07 depois da demo |
| Ambiente | Novo valor `demo` em `Ambiente` | — |
| Sessão | **Sessão no banco** (PostgreSQL, ADR-04), cookie opaco `painel_sessao`, HttpOnly, SameSite=Lax; prefixo `__Host-` + Secure só com https; 30 min sem uso, 8 h no máximo (D010-03) | Migração `0014_acesso.sql` |
| Auditoria de acesso | Login, logout e recusa com justificativa fixa do sistema (P3 não é afrouxado) | — |
| Banco na web | Conexão com autocommit (os serviços da 003 exigem conexão parada); rotas `def`; sem pool | — |
| Padrão de módulos | `painel/web/rotas/<area>.py` + `templates/<area>/`, chamando serviços de `painel/<feature>/` | Diverge do plano 008 (`painel/dashboard/rotas`); registrado no adendo da 008 |
| Banco da demo | `painel_demo`, separado, só dados fictícios | — |

### Na demo

- Base web FastAPI + Jinja2, papéis `administradora` e `leitura` (matriz única em `painel/acesso/perfis.py`), CSRF,
  CSP, auditoria de acesso, layout e componentes das telas das specs 003 a 009.
- Faixa "Ambiente de demonstração" em todas as páginas.

### Fora da demo

- **Tela de auditoria** (`/auditoria` aparece no menu da administradora como "em construção") e **exportação**
  (CSV e auditoria).
- OIDC, eventos `seguranca.*`, integridade no vigia (T11), Playwright e axe (T12), TLS e proxy (D010-11), runbook,
  CSV em formato técnico, papel `painel_web` no banco, serviço web no Compose.

### Presumidos desta feature

Nenhum valor presumido próprio da fase A. As contas de teste não são de pessoas: as senhas ficam fora do
repositório (`env/web.env` com hash e arquivo privado do usuário).

## Atualização de 15/12/2026 — React como interface oficial (ADR-01 revisto)

> Decisão do Kaike, dono desta spec, em 15/12/2026: "a prioridade é React agora". Registrada a pedido dele pelo
> responsável pelas specs 008 e 009, que já a aplicaram no ADR-100 do plano 008. As demais seções deste plano não
> foram reescritas.

**ADR-01 (revisto) Interface: React sobre a API, base no servidor.**
- Decisão: a interface oficial é o React (Vite, em `web/`), servido em `/app` e consumindo a API `/api` (JSON,
  OpenAPI versionado, RNF25). Já existe no código desde 07/12/2026 (`api.criar_roteador()` e `rotas_app_react`).
- O que continua no servidor: sessão, SSO, autorização (`exige()`), auditoria, erros em pt-BR e todas as regras de
  negócio. O React não decide permissão, ordem, janela nem contagem.
- Telas Jinja2: param de receber funcionalidade nova e saem conforme o React cobre cada feature (na 008, T12 do
  plano 008).
- Consequência para a P8 (simplicidade): o build passa a usar Node (Vite). É uma exceção ao que a §3 deste plano
  dizia ("sem SPA, sem Node no build"), justificada pela decisão de produto.

**A revisar na próxima revisão deste plano (dono: Kaike):** §1 e §3 (P8); §9 (dependências de front: React, Vite,
Node no build); §10 e T12 (Playwright e axe rodando sobre o React); serviço web no Compose servindo o build do
React; proteção contra CSRF nas rotas da API que alteram dados.
