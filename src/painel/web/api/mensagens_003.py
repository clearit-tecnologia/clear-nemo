"""Mensagens de sucesso da API do Perfil Fiscal e do Mapa de Benefícios (003), no `mensagem` das respostas de escrita.

Mesmos textos de `painel.web.render.MENSAGENS` (telas Jinja), copiados para a API não depender do `render`, que sai
junto com as telas.
"""

from __future__ import annotations

NOVA_VERSAO = "Nova versão registrada; a anterior continua no histórico."
STATUS_ALTERADO = "Status do benefício alterado; a revisão do Mapa foi atualizada."
SUGESTAO_ACEITA = "Sugestão aceita; o status do benefício foi alterado."
SUGESTAO_RECUSADA = "Sugestão recusada; o status do benefício não mudou."
