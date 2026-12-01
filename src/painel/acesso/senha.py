"""Hash de senha do provedor de teste (dev e demo): scrypt da stdlib, sem dependência nova.

Formato: `scrypt$16384$8$1$<salt_b64>$<hash_b64>` (base64 padrão). A senha nunca é gravada nem registrada.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets

N, R, P, DKLEN, SALT_BYTES = 2**14, 8, 1, 32, 16
_PREFIXO = "scrypt"
# Usado quando a conta não existe: o tempo de resposta fica igual ao da conta existente (sem enumeração).
_HASH_FICTICIO = "$".join(
    (
        _PREFIXO,
        str(N),
        str(R),
        str(P),
        base64.b64encode(bytes(SALT_BYTES)).decode(),
        base64.b64encode(bytes(DKLEN)).decode(),
    )
)


class HashInvalido(ValueError):
    """Hash fora do formato. A mensagem nunca repete o hash."""


def _derivar(senha: str, salt: bytes, n: int, r: int, p: int, dklen: int) -> bytes:
    return hashlib.scrypt(senha.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=dklen, maxmem=64 * 1024 * 1024)


def gerar(senha: str) -> str:
    if not senha:
        raise ValueError("Senha vazia")
    salt = secrets.token_bytes(SALT_BYTES)
    derivado = _derivar(senha, salt, N, R, P, DKLEN)
    return "$".join(
        (_PREFIXO, str(N), str(R), str(P), base64.b64encode(salt).decode(), base64.b64encode(derivado).decode())
    )


def validar_formato(hash_: str) -> tuple[int, int, int, bytes, bytes]:
    partes = hash_.split("$")
    if len(partes) != 6 or partes[0] != _PREFIXO:
        raise HashInvalido("Hash de senha fora do formato scrypt$N$r$p$salt$hash")
    try:
        n, r, p = int(partes[1]), int(partes[2]), int(partes[3])
        salt = base64.b64decode(partes[4], validate=True)
        derivado = base64.b64decode(partes[5], validate=True)
    except (ValueError, binascii.Error):
        raise HashInvalido("Hash de senha fora do formato scrypt$N$r$p$salt$hash") from None
    # Parâmetros fixos: um hash adulterado não escolhe custo maior (negação de serviço) nem menor.
    if (n, r, p, len(salt), len(derivado)) != (N, R, P, SALT_BYTES, DKLEN):
        raise HashInvalido(f"Hash de senha com parâmetros diferentes de N={N}, r={R}, p={P}")
    return n, r, p, salt, derivado


def conferir(senha: str, hash_: str | None) -> bool:
    """Compara em tempo constante. `hash_` None (conta inexistente) roda o scrypt contra um hash fictício."""
    alvo = hash_ if hash_ is not None else _HASH_FICTICIO
    n, r, p, salt, esperado = validar_formato(alvo)
    obtido = _derivar(senha, salt, n, r, p, len(esperado))
    return hmac.compare_digest(obtido, esperado) and hash_ is not None
