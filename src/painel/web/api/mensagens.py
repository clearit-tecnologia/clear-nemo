"""Mensagens de sucesso da API, no `mensagem` das respostas de escrita (a SPA mostra o texto como veio).

Os códigos são os mesmos do antigo `?msg=<codigo>` das telas Jinja2, que saíram do servidor em 20/12/2026 (ADR-100).
"""

from __future__ import annotations

MENSAGENS: dict[str, str] = {
    # 003: Perfil Fiscal e Mapa de Benefícios
    "nova_versao": "Nova versão registrada; a anterior continua no histórico.",
    "status_alterado": "Status do benefício alterado; a revisão do Mapa foi atualizada.",
    "sugestao_aceita": "Sugestão aceita; o status do benefício foi alterado.",
    "sugestao_recusada": "Sugestão recusada; o status do benefício não mudou.",
    # 004: filtro de relevância
    "reclassificado": "Relevância reclassificada; a avaliação anterior continua no histórico.",
    "descarte_confirmado": "Descarte confirmado; não volta a ser sinalizado para esta data.",
    # 006: revisão e plano de ação
    "diagnostico_aprovado": "Diagnóstico aprovado. Agora gere o plano de ação.",
    "diagnostico_ajustado": "Ajuste salvo como nova versão; a versão da IA continua no histórico.",
    "diagnostico_descartado": "Diagnóstico descartado; ele continua no histórico do item.",
    "acoes_criadas": "Plano de ação criado.",
    "acao_iniciada": "Ação em andamento.",
    "acao_concluida": "Ação concluída.",
    "acao_cancelada": "Ação cancelada; o motivo fica no histórico.",
    "evidencia_anexada": "Evidência anexada.",
    # 009: alertas
    "alerta_nao_lido": "Alerta marcado como não lido.",
    "alertas_lidos": "Alertas marcados como lidos.",
}

# Atalhos da 003 (Perfil e Mapa).
NOVA_VERSAO = MENSAGENS["nova_versao"]
STATUS_ALTERADO = MENSAGENS["status_alterado"]
SUGESTAO_ACEITA = MENSAGENS["sugestao_aceita"]
SUGESTAO_RECUSADA = MENSAGENS["sugestao_recusada"]
