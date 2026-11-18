"""
core/security/signing — Firma Ed25519 para ERIS.

Modelo: OpenJarvis security/signing.py. Proporciona firmas digitales
Ed25519 para verificar la integridad de manifiestos de agentes, skills y
otros artefactos del supply chain.

Requiere el paquete 'cryptography'.

Uso típico:
    from core.security.signing import generate_keypair, sign_b64, verify_b64, save_keypair, load_public_key

    keypair = generate_keypair()
    signature = sign_b64(b"contenido del manifiesto", keypair.private_key)
    valido = verify_b64(b"contenido del manifiesto", signature, keypair.public_key)
"""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class KeyPair:
    """Par de claves Ed25519."""

    private_key: bytes
    public_key: bytes


def generate_keypair() -> KeyPair:
    """
    Genera un nuevo par de claves Ed25519.

    Requiere el paquete 'cryptography'.
    """
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,
        )

        private_key = Ed25519PrivateKey.generate()
        private_bytes = private_key.private_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PrivateFormat.Raw,
            encryption_algorithm=serialization.NoEncryption(),
        )
        public_bytes = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        return KeyPair(private_key=private_bytes, public_key=public_bytes)
    except ImportError as exc:
        raise ImportError(
            "La firma Ed25519 requiere el paquete 'cryptography'. "
            "Instalar con: pip install cryptography"
        ) from exc


def sign(data: bytes, private_key: bytes) -> bytes:
    """
    Firma *data* con una clave privada Ed25519.

    Devuelve la firma raw de 64 bytes.
    """
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,
        )

        key = Ed25519PrivateKey.from_private_bytes(private_key)
        return key.sign(data)
    except ImportError as exc:
        raise ImportError(
            "La firma Ed25519 requiere el paquete 'cryptography'."
        ) from exc


def verify(data: bytes, signature: bytes, public_key: bytes) -> bool:
    """
    Verifica una firma Ed25519 *signature* sobre *data* con la clave pública.

    Devuelve True si es válida, False si no.
    """
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PublicKey,
        )

        key = Ed25519PublicKey.from_public_bytes(public_key)
        try:
            key.verify(signature, data)
            return True
        except InvalidSignature:
            return False
    except ImportError as exc:
        raise ImportError(
            "La firma Ed25519 requiere el paquete 'cryptography'."
        ) from exc


def sign_b64(data: bytes, private_key: bytes) -> str:
    """Firma y devuelve la firma codificada en base64."""
    raw = sign(data, private_key)
    return base64.b64encode(raw).decode("ascii")


def verify_b64(data: bytes, signature_b64: str, public_key: bytes) -> bool:
    """Verifica una firma codificada en base64."""
    try:
        raw = base64.b64decode(signature_b64)
    except Exception as exc:
        logger.warning("Verificación de firma falló: %s", exc)
        return False
    return verify(data, raw, public_key)


def load_public_key(path: str) -> bytes:
    """Carga una clave pública Ed25519 raw de 32 bytes desde un archivo."""
    raw = Path(path).read_bytes()
    # Si está codificado en base64 (común), decodificar
    if len(raw) > 32:
        try:
            raw = base64.b64decode(raw.strip())
        except Exception as exc:
            logger.warning(
                "Fallo al decodificar clave pública en base64 desde %s: %s", path, exc
            )
    return raw


def save_keypair(
    keypair: KeyPair, private_path: str, public_path: str
) -> None:
    """Guarda el par de claves en archivos (codificado en base64)."""
    Path(private_path).write_text(
        base64.b64encode(keypair.private_key).decode()
    )
    Path(public_path).write_text(
        base64.b64encode(keypair.public_key).decode()
    )


__all__ = [
    "KeyPair",
    "generate_keypair",
    "load_public_key",
    "save_keypair",
    "sign",
    "sign_b64",
    "verify",
    "verify_b64",
]
