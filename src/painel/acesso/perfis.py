"""Perfis e permissões (spec 010 §5.2; plano 010 §6). A `MATRIZ` é a fonte única: rotas, templates e
serviços perguntam `pode(perfil, permissao)`, nunca comparam o perfil diretamente."""

from __future__ import annotations

from enum import StrEnum


class Perfil(StrEnum):
    ADMINISTRADORA = "administradora"
    LEITURA = "leitura"


class Permissao(StrEnum):
    VER = "ver"
    EDITAR_PERFIL = "editar_perfil"
    ALTERAR_MAPA = "alterar_mapa"
    UPLOAD_REFERENCIA = "upload_referencia"
    REVISAR_DIAGNOSTICO = "revisar_diagnostico"
    GERIR_ACOES = "gerir_acoes"
    RECLASSIFICAR = "reclassificar"
    CADASTRAR_NORMA = "cadastrar_norma"
    VER_REFERENCIA_INDIVIDUAL = "ver_referencia_individual"
    EXPORTAR = "exportar"
    VER_AUDITORIA = "ver_auditoria"
    EXPORTAR_AUDITORIA = "exportar_auditoria"
    USAR_CHATBOT = "usar_chatbot"


_SO_ADMINISTRADORA = frozenset(
    {
        Permissao.EDITAR_PERFIL,
        Permissao.ALTERAR_MAPA,
        Permissao.UPLOAD_REFERENCIA,
        Permissao.REVISAR_DIAGNOSTICO,
        Permissao.GERIR_ACOES,
        Permissao.RECLASSIFICAR,
        Permissao.CADASTRAR_NORMA,
        Permissao.VER_REFERENCIA_INDIVIDUAL,  # suposição da D010-04: leitura vê só os resumos
        Permissao.VER_AUDITORIA,
        Permissao.EXPORTAR_AUDITORIA,
    }
)

MATRIZ: dict[Perfil, frozenset[Permissao]] = {
    Perfil.ADMINISTRADORA: frozenset(Permissao),
    # USAR_CHATBOT para leitura: suposição da D007-01; EXPORTAR: só o que vê (cada exportável filtra)
    Perfil.LEITURA: frozenset(Permissao) - _SO_ADMINISTRADORA,
}


def pode(perfil: Perfil | str | None, permissao: Permissao) -> bool:
    """Falha fechada: perfil ausente ou desconhecido não pode nada."""
    if perfil is None:
        return False
    try:
        return permissao in MATRIZ[Perfil(perfil)]
    except ValueError:
        return False
