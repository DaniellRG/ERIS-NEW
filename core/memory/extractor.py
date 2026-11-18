"""
core/memory/extractor.py — Extractor de memorias para ERIS.

Extrae información memorable de textos, conversaciones y documentos,
identificando entidades, hechos, conceptos y relaciones.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ExtractedMemory:
    """Una memoria extraída de un texto."""

    memoria_id: str
    contenido: str
    tipo: str  # "hecho", "entidad", "concepto", "relacion", "preferencia"
    confianza: float  # 0.0 a 1.0
    entidades: list[str] = field(default_factory=list)
    metadatos: dict[str, Any] = field(default_factory=dict)


class MemoryExtractor:
    """Extrae memorias de texto usando heurísticas simples."""

    def __init__(self) -> None:
        self._contador: int = 0

    def extraer(self, texto: str, contexto: dict[str, Any] | None = None) -> list[ExtractedMemory]:
        """Extrae memorias de un texto."""
        memorias: list[ExtractedMemory] = []
        contexto = contexto or {}

        # Extraer entidades (nombres propios simples)
        entidades = re.findall(r"\b[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\s[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\b", texto)
        if entidades:
            self._contador += 1
            memorias.append(
                ExtractedMemory(
                    memoria_id=f"mem_{self._contador}",
                    contenido=f"Entidades detectadas: {', '.join(entidades[:5])}",
                    tipo="entidad",
                    confianza=0.7,
                    entidades=entidades[:5],
                    metadatos={"origen": "extraccion_heuristica"},
                )
            )

        # Extraer hechos (oraciones con verbos de acción)
        oraciones = re.split(r"[.!?]+", texto)
        for oracion in oraciones:
            oracion = oracion.strip()
            if len(oracion) > 10 and any(v in oracion.lower() for v in ["es", "está", "tiene", "hace", "dice"]):
                self._contador += 1
                memorias.append(
                    ExtractedMemory(
                        memoria_id=f"mem_{self._contador}",
                        contenido=oracion,
                        tipo="hecho",
                        confianza=0.6,
                        entidades=[],
                        metadatos={"origen": "extraccion_heuristica"},
                    )
                )

        return memorias

    def extraer_de_conversacion(self, mensajes: list[dict[str, Any]]) -> list[ExtractedMemory]:
        """Extrae memorias de una lista de mensajes de conversación."""
        todas_las_memorias: list[ExtractedMemory] = []
        for mensaje in mensajes:
            contenido = mensaje.get("contenido", "")
            rol = mensaje.get("rol", "usuario")
            memorias = self.extraer(contenido, {"rol": rol})
            for mem in memorias:
                mem.metadatos["rol_origen"] = rol
            todas_las_memorias.extend(memorias)
        return todas_las_memorias


__all__ = ["MemoryExtractor", "ExtractedMemory"]
