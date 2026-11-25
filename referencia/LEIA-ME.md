# Referência

`coletor.py` é o protótipo enviado pelo time como **referência** (revisado em 16/10/2026).
Não é código de produção: a lógica será aproveitada e reorganizada conforme `specs/plan.md`.

Pontos do protótipo que **divergem** da constituição e não devem ser herdados:

- `impacto_12m_brl` e "impacto calculado pela calculadora" no parecer → viola o Princípio 2 (IA não calcula) e o escopo do MVP (sem R$).
- `PERFIL_CLEARIT` embutido no código e desatualizado ("regime normal (confirmar)") → o perfil passa a ser o arquivo versionado da feature 003.
- Chamada direta à API da Anthropic como único caminho → o MVP usa interface única com adaptador local (padrão) e externo (opcional).
- SQLite → PostgreSQL 16 + pgvector.
- `coletar_dou` registra apenas `warning` quando o ZIP vem indisponível e o login não é verificado → viola o Princípio 5 (falhar alto).
- `alertar_teams` só registra log em caso de falha de envio.
- Falta arquivamento do PDF/XML original com hash e deduplicação entre fontes.
