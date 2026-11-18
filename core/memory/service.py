"""
core/memory/service.py — Servicio de memoria para ERIS.

Orquesta la extracción, almacenamiento y consulta de memorias,
proporcionando una interfaz unificada para el sistema de memoria.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class MemoryQuery:
    """Una consulta de memoria."""

    texto: str
    tipo: str | None = None
    limite: int = 10
    umbral_confianza: float = 0.0


class MemoryService:
    """Servicio de memoria que coordina extracción y almacenamiento."""

    def __init__(self, almacen: Any) -> None:
        self.almacen = almacen

    def almacenar_memoria(self, contenido: str, tipo: str = "general", metadatos: dict[str, Any] | None = None) -> str:
        """Almacena una nueva memoria."""
        from core.memory.extractor import MemoryExtractor

        extractor = MemoryExtractor()
        memorias = extractor.extraer(contenido, metadatos)

        ids_almacenados: list[str] = []
        for mem in memorias:
            self.almacen.agregar(
                memoria_id=mem.memoria_id,
                contenido=mem.contenido,
                tipo=mem.tipo,
                confianza=mem.confianza,
                entidades=mem.entidades,
                metadatos=mem.metadatos,
            )
            ids_almacenados.append(mem.memoria_id)

        return ids_almacenados[0] if ids_almacenados else ""

    def consultar_memoria(self, consulta: MemoryQuery) -> list[dict[str, Any]]:
        """Consulta memorias almacenadas según los criterios de la consulta."""
        resultados = self.almacen.buscar(
            texto=consulta.texto,
            tipo=consulta.tipo,
            umbral_confianza=consulta.umbral_confianza,
            limite=consulta.limite,
        )
        return [
            {
                "memoria_id": r["memoria_id"],
                "contenido": r["contenido"],
                "tipo": r["tipo"],
                "confianza": r["confianza"],
                "metadatos": r["metadatos"],
            }
            for r in resultados
        ]

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas del servicio de memoria."""
        return self.almacen.obtener_estadisticas()


__all__ = ["MemoryService", "MemoryQuery"]
