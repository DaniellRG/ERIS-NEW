"""
core/connectors/base.py — Clase base para conectores de datos RAG.

Define la interfaz común que todos los conectores de datos deben implementar:
  * fetch() -> obtiene datos de la fuente externa
  * sync() -> sincroniza datos incrementalemente
  * authenticate() -> autentica con la fuente
  * is_authenticated() -> verifica estado de autenticación
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional


@dataclass(slots=True)
class ConnectorResult:
    """Resultado de una operación de conector."""

    success: bool
    data: Any = None
    error: Optional[str] = None
    items_processed: int = 0
    items_added: int = 0
    items_updated: int = 0
    items_skipped: int = 0
    metadata: dict = field(default_factory=dict)


@dataclass(slots=True)
class Document:
    """Documento unificado de cualquier fuente de datos."""

    doc_id: str
    source: str  # nombre del conector (notion, obsidian, dropbox, etc.)
    title: str
    content: str
    url: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    metadata: dict = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)


class DataConnector:
    """
    Clase base para conectores de datos RAG.

    Subclases deben implementar:
        - authenticate() -> bool
        - fetch(limit, since) -> list[Document]
        - sync() -> ConnectorResult
    """

    def __init__(
        self,
        name: str,
        config: dict | None = None,
    ) -> None:
        self.name = name
        self.config = config or {}
        self._authenticated = False
        self._last_sync: Optional[datetime] = None

    def authenticate(self) -> bool:
        """Autentica con la fuente de datos. Devuelve True si tuvo éxito."""
        raise NotImplementedError

    def fetch(
        self,
        limit: int = 50,
        since: Optional[datetime] = None,
    ) -> list[Document]:
        """Obtiene documentos de la fuente de datos."""
        raise NotImplementedError

    def sync(self) -> ConnectorResult:
        """Sincroniza datos incrementalemente desde la última sincronización."""
        raise NotImplementedError

    def is_authenticated(self) -> bool:
        """Devuelve True si el conector está autenticado."""
        return self._authenticated

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r})"


__all__ = ["DataConnector", "ConnectorResult", "Document"]
