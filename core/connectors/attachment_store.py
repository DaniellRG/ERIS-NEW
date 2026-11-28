"""
core/connectors/attachment_store.py — Almacenamiento de adjuntos para RAG.

Almacena y gestiona archivos adjuntos (PDF, imágenes, documentos) extraídos
de conectores, listos para ser indexados en el sistema RAG.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


@dataclass(slots=True)
class Attachment:
    """Un adjunto almacenado."""

    attachment_id: str
    source: str
    file_path: str
    original_name: str
    mime_type: str
    size_bytes: int
    content_hash: str
    created_at: float
    metadata: dict = field(default_factory=dict)


class AttachmentStore:
    """
    Almacén de adjuntos para el pipeline RAG.

    Guarda archivos en un directorio local y mantiene un índice de metadatos.
    """

    def __init__(self, storage_path: str = "data/attachments") -> None:
        self.storage_path = Path(storage_path)
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self._attachments: dict[str, Attachment] = {}
        self._index_path = self.storage_path / "index.json"
        self._load_index()

    def _load_index(self) -> None:
        if self._index_path.exists():
            try:
                data = json.loads(self._index_path.read_text(encoding="utf-8"))
                for aid, att_data in data.items():
                    self._attachments[aid] = Attachment(**att_data)
            except Exception:
                pass

    def _save_index(self) -> None:
        data = {aid: {
            "attachment_id": a.attachment_id,
            "source": a.source,
            "file_path": a.file_path,
            "original_name": a.original_name,
            "mime_type": a.mime_type,
            "size_bytes": a.size_bytes,
            "content_hash": a.content_hash,
            "created_at": a.created_at,
            "metadata": a.metadata,
        } for aid, a in self._attachments.items()}
        self._index_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def _compute_hash(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def store(
        self,
        source: str,
        file_data: bytes,
        original_name: str,
        mime_type: str,
        metadata: Optional[dict] = None,
    ) -> Attachment:
        """Almacena un archivo adjunto y devuelve su Attachment."""
        content_hash = self._compute_hash(file_data)
        attachment_id = f"{source}:{content_hash[:16]}"

        if attachment_id in self._attachments:
            return self._attachments[attachment_id]

        # Guardar archivo en subdirectorio por hash
        subdir = self.storage_path / content_hash[:2]
        subdir.mkdir(parents=True, exist_ok=True)
        file_path = subdir / f"{attachment_id}"
        file_path.write_bytes(file_data)

        import time
        attachment = Attachment(
            attachment_id=attachment_id,
            source=source,
            file_path=str(file_path),
            original_name=original_name,
            mime_type=mime_type,
            size_bytes=len(file_data),
            content_hash=content_hash,
            created_at=time.time(),
            metadata=metadata or {},
        )
        self._attachments[attachment_id] = attachment
        self._save_index()
        return attachment

    def get(self, attachment_id: str) -> Optional[Attachment]:
        """Devuelve un adjunto por su ID."""
        return self._attachments.get(attachment_id)

    def get_file_data(self, attachment_id: str) -> Optional[bytes]:
        """Devuelve los bytes del archivo adjunto."""
        att = self.get(attachment_id)
        if att is None:
            return None
        try:
            return Path(att.file_path).read_bytes()
        except Exception:
            return None

    def list_attachments(self, source: Optional[str] = None) -> list[Attachment]:
        """Lista adjuntos, opcionalmente filtrados por fuente."""
        if source:
            return [a for a in self._attachments.values() if a.source == source]
        return list(self._attachments.values())

    def count(self) -> int:
        return len(self._attachments)


__all__ = ["Attachment", "AttachmentStore"]
