"""Resumo do dia (`GET /api/resumo-do-dia`): saudação e até 7 frases sobre o que mudou desde a última visita.

Tudo por código, sem IA: `frases` (módulo puro, como `relevancia/razoes.py`) monta e ordena as frases; `servico`
lê as visões das features (relevância, coleta, diagnóstico, revisão, alertas) e define a janela.
"""
