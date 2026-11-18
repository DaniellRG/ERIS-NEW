"""
core/analytics/identity.py — Gestión de identidad de usuario (anonimizada).

Proporciona identidades anónimas para usuarios, permitiendo rastrear
actividad sin revelar información personal identificable (PII).
"""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass, field
from typing import Optional


@dataclass(slots=True)
class AnonymousIdentity:
    """Identidad anónima de un usuario."""

    identity_id: str
    created_at: float
    last_seen: float
    session_count: int = 0
    metadata: dict = field(default_factory=dict)


class IdentityManager:
    """
    Gestiona identidades anónimas de usuarios.

    Genera IDs anónimos a partir de información del usuario (como dirección
    IP o ID de dispositivo) sin almacenar la información original.
    """

    def __init__(self, salt: Optional[str] = None) -> None:
        self.salt = salt or secrets.token_hex(16)
        self._identities: dict[str, AnonymousIdentity] = {}
        self._identifier_to_identity: dict[str, str] = {}

    def get_or_create_identity(
        self,
        user_identifier: str,
        metadata: Optional[dict] = None,
    ) -> AnonymousIdentity:
        """
        Devuelve la identidad anónima para un identificador de usuario,
        o crea una nueva si no existe.

        El user_identifier puede ser una IP, ID de dispositivo, etc.
        Se hashea con salt para no almacenar el identificador original.
        """
        hashed = self._hash_identifier(user_identifier)

        if hashed in self._identifier_to_identity:
            identity_id = self._identifier_to_identity[hashed]
            identity = self._identities[identity_id]
            identity.last_seen = time.time()
            identity.session_count += 1
            return identity

        identity_id = f"anon_{secrets.token_hex(8)}"
        identity = AnonymousIdentity(
            identity_id=identity_id,
            created_at=time.time(),
            last_seen=time.time(),
            metadata=metadata or {},
        )
        self._identities[identity_id] = identity
        self._identifier_to_identity[hashed] = identity_id
        return identity

    def get_identity(self, identity_id: str) -> Optional[AnonymousIdentity]:
        """Devuelve una identidad por su ID."""
        return self._identities.get(identity_id)

    def _hash_identifier(self, identifier: str) -> str:
        """Hashea un identificador con salt para anonimizarlo."""
        return hashlib.sha256((self.salt + identifier).encode("utf-8")).hexdigest()

    def get_stats(self) -> dict:
        """Devuelve estadísticas del gestor de identidades."""
        return {
            "total_identities": len(self._identities),
            "salt_length": len(self.salt),
        }


__all__ = ["AnonymousIdentity", "IdentityManager"]
