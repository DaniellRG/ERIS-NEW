"""
core/connectors/chunker.py — Chunker de documentos para RAG.

Divide documentos en fragmentos (chunks) de tamaño adecuado para
indexación y búsqueda semántica.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class Chunk:
    """Un fragmento de documento."""

    chunk_id: str
    document_id: str
    content: str
    chunk_index: int
    start_char: int
    end_char: int
    metadata: dict = field(default_factory=dict)


class Chunker:
    """
    Divide documentos en chunks usando diferentes estrategias.

    Estrategias:
        - fixed: fragmentos de tamaño fijo con solapamiento
        - paragraph: fragmentos por párrafos
        - sentence: fragmentos por oraciones
    """

    def __init__(
        self,
        strategy: str = "paragraph",
        chunk_size: int = 500,
        chunk_overlap: int = 50,
    ) -> None:
        self.strategy = strategy
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk_document(
        self,
        document_id: str,
        content: str,
        metadata: Optional[dict] = None,
    ) -> list[Chunk]:
        """Divide un documento en chunks."""
        if self.strategy == "fixed":
            return self._chunk_fixed(document_id, content, metadata or {})
        if self.strategy == "sentence":
            return self._chunk_sentence(document_id, content, metadata or {})
        return self._chunk_paragraph(document_id, content, metadata or {})

    def _chunk_fixed(
        self,
        document_id: str,
        content: str,
        metadata: dict,
    ) -> list[Chunk]:
        """Divide en fragmentos de tamaño fijo con solapamiento."""
        chunks: list[Chunk] = []
        start = 0
        index = 0
        while start < len(content):
            end = min(start + self.chunk_size, len(content))
            chunk_text = content[start:end]
            chunks.append(
                Chunk(
                    chunk_id=f"{document_id}:chunk_{index}",
                    document_id=document_id,
                    content=chunk_text,
                    chunk_index=index,
                    start_char=start,
                    end_char=end,
                    metadata=dict(metadata),
                )
            )
            index += 1
            if end >= len(content):
                break
            start = max(0, end - self.chunk_overlap)
        return chunks

    def _chunk_paragraph(
        self,
        document_id: str,
        content: str,
        metadata: dict,
    ) -> list[Chunk]:
        """Divide en fragmentos por párrafos."""
        paragraphs = re.split(r"\n\s*\n", content)
        chunks: list[Chunk] = []
        index = 0
        current_pos = 0
        for para in paragraphs:
            para = para.strip()
            if not para:
                current_pos += len(para) + 2
                continue
            chunks.append(
                Chunk(
                    chunk_id=f"{document_id}:chunk_{index}",
                    document_id=document_id,
                    content=para,
                    chunk_index=index,
                    start_char=current_pos,
                    end_char=current_pos + len(para),
                    metadata=dict(metadata),
                )
            )
            index += 1
            current_pos += len(para) + 2
        return chunks

    def _chunk_sentence(
        self,
        document_id: str,
        content: str,
        metadata: dict,
    ) -> list[Chunk]:
        """Divide en fragmentos por oraciones."""
        sentences = re.split(r"(?<=[.!?])\s+", content)
        chunks: list[Chunk] = []
        index = 0
        current_pos = 0
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                current_pos += len(sentence) + 1
                continue
            chunks.append(
                Chunk(
                    chunk_id=f"{document_id}:chunk_{index}",
                    document_id=document_id,
                    content=sentence,
                    chunk_index=index,
                    start_char=current_pos,
                    end_char=current_pos + len(sentence),
                    metadata=dict(metadata),
                )
            )
            index += 1
            current_pos += len(sentence) + 1
        return chunks


__all__ = ["Chunk", "Chunker"]
