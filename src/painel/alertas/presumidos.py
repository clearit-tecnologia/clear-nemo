"""Valores presumidos da 009 (aguardando validação). Marcados no código como `PRESUMIDO(<id>)` e exibidos com o
selo na tela de alertas."""

from __future__ import annotations

from painel.web import presumidos

M365_TEAMS = "m365-teams"
M365_EMAIL = "m365-email"
M365_CLEARAI = "m365-clearai"
C4_HORARIO_CLEARAI = "c4-horario-clearai"

DESCRICOES: dict[str, str] = {
    M365_TEAMS: (
        "Teams (Workflows ou bot) aguarda o administrador do M365: na demonstração os alertas ficam só no painel."
    ),
    M365_EMAIL: (
        "E-mail pelo Microsoft Graph aguarda o administrador do M365: na demonstração o e-mail vira arquivo .eml."
    ),
    M365_CLEARAI: (
        "Destinos da equipe ClearAI (e-mail e canal do Teams, D009-07) aguardam definição; alertas dela só em arquivo."
    ),
    C4_HORARIO_CLEARAI: (
        "Alertas operacionais da equipe ClearAI fora de 8h–20h em dia útil saem às 8h do próximo dia útil; "
        "segurança sai sempre na hora (C4)."
    ),
}

IDS_TELA = (M365_TEAMS, M365_EMAIL, M365_CLEARAI, C4_HORARIO_CLEARAI)


def registrar() -> None:
    """Idempotente: registra os presumidos da 009 no registro da web."""
    for id_, descricao in DESCRICOES.items():
        presumidos.registrar(id_, descricao)
