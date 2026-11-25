# Runbook — Coleta de fontes (feature 001)

Público: equipe ClearAI (desenvolvimento, segurança e infraestrutura do painel).
Horários exibidos no fuso de São Paulo; o banco guarda tudo em UTC.

## 1. Pré-requisitos

- VM com Docker e Docker Compose (suposição do plano §13; sem Docker, ver §7).
- Saída para a internet para os domínios do catálogo, ou proxy configurado (D001-11, **em aberto**).
- Arquivo `.env` criado a partir de `.env.exemplo`, com:
  - `PAINEL_AMBIENTE` (`dev`, `homologacao` ou `producao`);
  - `PAINEL_BANCO_URL` (usuário `painel_app`) e `PAINEL_BANCO_URL_MIGRACAO` (administrador);
  - `PAINEL_ARQUIVOS_DIR` e `PAINEL_CONTATO_UA` (contato do user-agent: o endereço definido na D001-10 da
    spec 001; fica só no `.env`, nunca no repositório);
  - `INLABS_EMAIL` e `INLABS_SENHA` (preferir cofre; nunca em código, log ou commit).
- Sem `PAINEL_CONTATO_UA` ou qualquer variável obrigatória, o processo **não sobe** (de propósito).

## 2. Subir

```bash
docker compose build
docker compose up -d db
docker compose run --rm migrar            # aplica migracoes/ (idempotente)
# senha do usuário da aplicação (uma vez, como administrador do banco):
#   ALTER ROLE painel_app PASSWORD '<senha do cofre>';
docker compose up -d coletor vigia
```

`coletor` e `vigia` reiniciam sozinhos (`restart: unless-stopped`) e o healthcheck usa o batimento
gravado no banco (`painel saude batimento coletor|vigia`).

## 3. Catálogo de fontes

O catálogo é `config/fontes.yaml`, revisado por PR. Para aplicar:

```bash
docker compose run --rm coletor fontes sincronizar --ator "<seu nome>" --justificativa "<motivo>"
docker compose run --rm coletor fontes listar
```

- Só o que mudou ganha nova versão; tudo fica na auditoria (antes, depois, autor e justificativa).
- Fonte removida do arquivo vira versão inativa; nada é apagado.
- Qualquer erro no arquivo aborta a sincronização inteira.

### Ativar uma fonte

1. Validar URL e seletores contra o portal real (D001-02).
2. Rodar a coleta manual da fonte (ainda inativa) e conferir o resultado:
   `docker compose run --rm coletor coletar <codigo>`.
3. No YAML: `ativa: true` e `validada_em: aaaa-mm-dd`.
4. Sincronizar com justificativa. O agendador passa a coletar no tique seguinte (30 s).

## 4. Ler saúde e eventos

```bash
docker compose run --rm coletor fontes saude          # estado por fonte e "Atualizado em"
docker compose run --rm coletor eventos listar --categoria operacional
docker compose run --rm coletor eventos listar --categoria seguranca
docker compose logs -f coletor vigia                  # logs JSON
```

- `com_falha`: a última coleta falhou **ou** a fonte passou do limite sem sucesso
  (max(24 h, frequência) + 1 h, suposição D001-16).
- Até a feature 009 entrar, os alertas ficam como eventos no banco (nada se perde) e no log ERROR.
- Saúde do coletor (D001-16): toda fonte é tentada pelo menos a cada 6 h; alarme de TI só com 24 h sem
  tentativa bem-sucedida (`coleta.sem_sucesso_24h`). Falha isolada fica registrada (`coleta.falha`).
- Silêncio da fonte (D001-16): `coleta.fonte_em_silencio` é aviso ao responsável, não alarme de TI.
- Bloqueio (D001-17): robots.txt que proíbe, 401, 403, 451, redirecionamento para login, página de
  desafio/captcha, robots.txt fora do ar há mais de 24 h, 429 em 3 execuções seguidas. Gera
  `seguranca.acesso_bloqueado` e **suspende a fonte**. Nunca contornar. Depois de analisar (ou de obter
  acesso oficial do órgão): `painel fontes retomar <codigo> --ator ... --justificativa ...`.
- Refazer a linha de base de uma fonte (ex.: depois de mudança de layout):
  `painel fontes refazer-linha-de-base <codigo> --ator ... --justificativa ...`.
- Reaplicar a lista de termos do DOU a um período passado (sem acessar o INLABS; entra como linha de base):
  `painel inlabs refiltrar --desde aaaa-mm-dd --ate aaaa-mm-dd --ator ... --justificativa ...`.

## 5. Tipos de falha

| `tipo_falha` | O que fazer |
| --- | --- |
| `rede`, `timeout`, `http` | Ver se o portal está fora; o agendador tenta de novo em 1 h |
| `acesso_negado`, `login_exigido`, `bloqueio_desafio`, `robots` | Bloqueio: fonte suspensa; **não contornar**; pedir acesso oficial ao órgão e retomar |
| `robots_indisponivel` | robots.txt fora do ar: usa a última cópia válida; sem cópia, não coleta; após 24 h vira bloqueio |
| `limite_taxa` | HTTP 429: o coletor respeita o `Retry-After`; na 3ª execução seguida vira bloqueio |
| `lista_reduzida` | A página "funciona", mas listou muito menos itens que o habitual: layout mudou ou passou a usar JavaScript |
| `seletor_ausente`, `conteudo_curto`, `feed_vazio`, `formato_invalido` | Layout ou formato mudou: ajustar parâmetros no YAML |
| `credencial_ausente`, `credencial_recusada` | Conferir as credenciais do INLABS no cofre; o login recusado **não** é repetido |
| `zip_ausente`, `zip_invalido` | Edição do DOU não saiu ou veio corrompida; conferir no INLABS |
| `tamanho_excedido` | Arquivo acima do limite (`tamanho_max_mb`) |
| `erro_interno` | Defeito no coletor: ver o log com a exceção |

## 6. Backup (RNF16)

Fazem parte do backup: o banco (`pg_dump` ou snapshot do volume `banco`) **e** o volume `originais`
(PDF/XML/HTML arquivados, endereçados por SHA-256). Um sem o outro não basta.

## 7. Desenvolvimento sem Docker

```bash
uv sync
scripts/pg-local.sh iniciar          # PostgreSQL 16 + pgvector só por socket Unix (dados em ~/.cache/painel-tributario/pg, 0700)
uv run pytest                        # inclui o teste lento de ritmo (~20 s); -m "not lento" para pular
```

### Repositório compartilhado

O repositório fica em `/srv/projeto/painel-tributario` (grupo `projeto`). Na primeira vez, cada pessoa roda:

```bash
git config --global --add safe.directory /srv/projeto/painel-tributario   # a pasta é de root:projeto
```

Duas pessoas usando o PostgreSQL local na mesma VM precisam de portas diferentes: `PAINEL_PG_PORTA=54330 scripts/pg-local.sh iniciar`
(os testes leem `PAINEL_PG_PORTA`). O banco local só aceita conexão pelo socket Unix, dentro do diretório
de dados de cada pessoa: nenhum outro usuário da VM consegue entrar.
