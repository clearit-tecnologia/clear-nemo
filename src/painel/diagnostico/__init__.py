"""Feature 005 — pré-diagnóstico da IA (spec 005, plano 005).

Importar `painel.diagnostico.servico` registra a tarefa `diagnostico.gerar` (fila `ia`). Este pacote não importa
o serviço sozinho: a web lê só `consulta` e os testes unitários usam as regras puras.
"""
