"""
core/workspace_changes.py — Gestión de cambios en el workspace para ERIS.

Modelo: Gentleman-Programming/gentle-shell (Gentle Changes).

Permite ver los cambios pendientes en el workspace de Eris, similar a
`git status` pero integrado con el sistema de archivos y memoria de Eris.
Muestra archivos modificados, nuevos, eliminados y sin rastrear.

Uso típico:
    from core.workspace_changes import WorkspaceChangeTracker
    tracker = WorkspaceChangeTracker()
    changes = tracker.get_changes()
    for change in changes:
        print(f"{change.status}: {change.path}")
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class WorkspaceChange:
    """Un cambio detectado en el workspace."""

    path: str
    status: str  # "added", "modified", "deleted", "untracked"
    size: Optional[int] = None
    modified_at: Optional[float] = None
    hash: Optional[str] = None  # Hash del contenido para detectar cambios reales


class WorkspaceChangeTracker:
    """
    Rastrea cambios en el workspace de ERIS.

    Monitorea archivos modificados, nuevos y eliminados comparando con
    un estado base (hashes almacenados). Similar a `git status` pero
    integrado con el sistema de archivos de Eris.

    Parámetros:
        root_dir: Directorio raíz del workspace (por defecto, el directorio actual)
        ignore_patterns: Patrones de archivos a ignorar (por defecto: .git, .venv, __pycache__, etc.)
    """

    def __init__(
        self,
        root_dir: Optional[str] = None,
        ignore_patterns: Optional[List[str]] = None,
    ) -> None:
        self.root_dir = Path(root_dir) if root_dir else Path.cwd()
        self.ignore_patterns = ignore_patterns or [
            ".venv",
            "__pycache__",
            ".git",
            "*.egg-info",
            "*.dist-info",
            "*.pyc",
            "*.pyo",
            ".DS_Store",
            "memory/*.json",
            "data/*.json",
            "config/api_keys.json",
        ]
        self._snapshot: Dict[str, str] = {}  # path -> hash

    def _should_ignore(self, path: Path) -> bool:
        """Verifica si un archivo debe ser ignorado."""
        path_str = str(path)
        for pattern in self.ignore_patterns:
            if pattern in path_str:
                return True
        return False

    def _compute_hash(self, path: Path) -> Optional[str]:
        """Calcula el hash SHA-256 de un archivo."""
        try:
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(8192), b""):
                    h.update(chunk)
            return h.hexdigest()
        except Exception:
            return None

    def scan(self) -> List[WorkspaceChange]:
        """Escanea el workspace y detecta cambios.

        Compara el estado actual de los archivos con el estado guardado
        previamente y devuelve una lista de cambios detectados.

        Devuelve:
            Lista de WorkspaceChange con los cambios detectados.
        """
        changes: List[WorkspaceChange] = []
        current_files: Dict[str, str] = {}

        # Escanear archivos actuales
        for root, dirs, files in os.walk(self.root_dir):
            # Filtrar directorios ignorados
            dirs[:] = [
                d
                for d in dirs
                if not any(pattern in str(Path(root) / d) for pattern in self.ignore_patterns)
            ]

            for filename in files:
                file_path = Path(root) / filename
                if self._should_ignore(file_path):
                    continue

                rel_path = str(file_path.relative_to(self.root_dir))
                current_hash = self._compute_hash(file_path)

                if rel_path in self._snapshot:
                    # Archivo existente - verificar si cambió
                    old_hash = self._snapshot[rel_path]
                    if current_hash != old_hash:
                        changes.append(
                            WorkspaceChange(
                                path=rel_path,
                                status="modified",
                                size=file_path.stat().st_size,
                                modified_at=file_path.stat().st_mtime,
                                hash=current_hash,
                            )
                        )
                else:
                    # Archivo nuevo
                    changes.append(
                        WorkspaceChange(
                            path=rel_path,
                            status="added",
                            size=file_path.stat().st_size,
                            modified_at=file_path.stat().st_mtime,
                            hash=current_hash,
                        )
                    )
                current_files[rel_path] = current_hash

        # Detectar archivos eliminados
        for path in self._snapshot:
            if path not in current_files:
                changes.append(
                    WorkspaceChange(
                        path=path,
                        status="deleted",
                        size=None,
                        modified_at=None,
                        hash=None,
                    )
                )

        # Actualizar snapshot
        self._snapshot = current_files

        return changes

    def get_changes(self) -> List[WorkspaceChange]:
        """Devuelve todos los cambios detectados."""
        return self.scan()

    def get_summary(self) -> dict:
        """Devuelve un resumen de los cambios."""
        changes = self.get_changes()
        return {
            "total": len(changes),
            "added": sum(1 for c in changes if c.status == "added"),
            "modified": sum(1 for c in changes if c.status == "modified"),
            "deleted": sum(1 for c in changes if c.status == "deleted"),
            "untracked": sum(1 for c in changes if c.status == "untracked"),
        }

    def save_snapshot(self, path: Optional[str] = None) -> None:
        """Guarda el estado actual del snapshot en un archivo JSON."""
        path = Path(path) if path else self.root_dir / ".workspace_snapshot.json"
        data = {
            "snapshot": self._snapshot,
            "timestamp": time.time(),
        }
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def load_snapshot(self, path: Optional[str] = None) -> None:
        """Carga un snapshot guardado previamente."""
        path = Path(path) if path else self.root_dir / ".workspace_snapshot.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            self._snapshot = data.get("snapshot", {})

    def reset(self) -> None:
        """Reinicia el tracker, borrando el snapshot actual."""
        self._snapshot = {}


__all__ = ["WorkspaceChange", "WorkspaceChangeTracker"]
