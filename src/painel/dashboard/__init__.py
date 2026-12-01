"""Feature 008 — Dashboard (`GET /`, spec 008, plano 008).

Só leitura: `consultas` lê as visões-contrato das features (coleta, classificação, relevância, diagnóstico e, quando
existir, revisão) e `servico.montar` junta os blocos num `PainelDashboard`, numa transação `REPEATABLE READ, READ
ONLY` (um retrato coerente). Não cria tabela nem registra consumidor.
"""
