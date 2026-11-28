"""
core/connectors/sync_engine.py — Motor de sincronización para RAG.

Coordina la sincronización incremental de múltiples conectores, manteniendo
un registro de la última sincronización y detectando cambios.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from core.connectors.base import DataConnector, ConnectorResult


class SyncEngine:
    """
    Motor de sincronización incremental para conectores RAG.

    Ejecuta sincronización de conectores en intervalos programados,
    manteniendo el estado de cada sincronización.
    """

    def __init__(self) -> None:
        self._connectors: dict[str, DataConnector] = {}
        self._sync_history: dict[str, dict] = {}
        self._running = False

    def register_connector(self, connector: DataConnector) -> None:
        """Registra un conector para sincronización."""
        self._connectors[connector.name] = connector

    def unregister_connector(self, name: str) -> bool:
        """Desregistra un conector."""
        if name in self._connectors:
            del self._connectors[name]
            self._sync_history.pop(name, None)
            return True
        return False

    def sync_connector(self, name: str) -> ConnectorResult:
        """Sincroniza un conector específico."""
        connector = self._connectors.get(name)
        if connector is None:
            return ConnectorResult(
                success=False,
                error=f"Conector no registrado: {name}",
            )
        result = connector.sync()
        self._sync_history[name] = {
            "last_sync": datetime.utcnow().isoformat(),
            "success": result.success,
            "items_processed": result.items_processed,
            "items_added": result.items_added,
            "error": result.error,
        }
        return result

    def sync_all(self) -> dict[str, ConnectorResult]:
        """Sincroniza todos los conectores registrados."""
        results: dict[str, ConnectorResult] = {}
        for name in self._connectors:
            results[name] = self.sync_connector(name)
        return results

    def get_sync_status(self, name: str) -> Optional[dict]:
        """Devuelve el estado de sincronización de un conector."""
        return self._sync_history.get(name)

    def get_all_sync_status(self) -> dict[str, dict]:
        """Devuelve el estado de sincronización de todos los conectores."""
        return dict(self._sync_history)

    def list_connectors(self) -> list[str]:
        return list(self._connectors.keys())


__all__ = ["SyncEngine"]
