"""
core/memory/store.py — Almacén de memorias para ERIS.

Almacena memorias extraídas y permite consultas por texto, tipo y confianza.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class StoredMemory:
    """Una memoria almacenada."""

    memoria_id: str
    contenido: str
    tipo: str
    confianza: float
    entidades: list[str] = field(default_factory=list)
    metadatos: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=__import__("time").time)


class MemoryStore:
    """Almacén de memorias en memoria."""

    def __init__(self) -> None:
        self._memorias: dict[str, StoredMemory] = {}
        self._por_tipo: dict[str, list[str]] = {}
        self._por_entidad: dict[str, list[str]] = {}

    def agregar(
        self,
        memoria_id: str,
        contenido: str,
        tipo: str,
        confianza: float,
        entidades: list[str] | None = None,
        metadatos: dict[str, Any] | None = None,
    ) -> None:
        """Agrega una memoria al almacén."""
        memoria = StoredMemory(
            memoria_id=memoria_id,
            contenido=contenido,
            tipo=tipo,
            confianza=confianza,
            entidades=entidades or [],
            metadatos=metadatos or {},
        )
        self._memorias[memoria_id] = memoria
        self._por_tipo.setdefault(tipo, []).append(memoria_id)
        for entidad in entidades or []:
            self._por_entidad.setdefault(entidad, []).append(memoria_id)

    def buscar(
        self,
        texto: str | None = None,
        tipo: str | None = None,
        umbral_confianza: float = 0.0,
        limite: int = 10,
    ) -> list[dict[str, Any]]:
        """Busca memorias según criterios."""
        resultados: list[dict[str, Any]] = []

        for memoria in self._memorias.values():
            # Filtrar por tipo
            if tipo and memoria.tipo != tipo:
                continue
            # Filtrar por confianza
            if memoria.confianza < umbral_confianza:
                continue
            # Filtrar por texto (búsqueda simple de palabras clave)
            if texto:
                palabras_texto = set(texto.lower().split())
                palabras_contenido = set(memoria.contenido.lower().split())
                if not palabras_texto.intersection(palabras_contenido):
                    continue

            resultados.append({
                "memoria_id": memoria.memoria_id,
                "contenido": memoria.contenido,
                "tipo": memoria.tipo,
                "confianza": memoria.confianza,
                "entidades": memoria.entidades,
                "metadatos": memoria.metadatos,
                "timestamp": memoria.timestamp,
            })

            if len(resultados) >= limite:
                break

        return resultados

    def obtener(self, memoria_id: str) -> StoredMemory | None:
        """Devuelve una memoria por su ID."""
        return self._memorias.get(memoria_id)

    def obtener_por_tipo(self, tipo: str) -> list[StoredMemory]:
        """Devuelve todas las memorias de un tipo."""
        ids = self._por_tipo.get(tipo, [])
        return [self._memorias[i] for i in ids]

    def obtener_por_entidad(self, entidad: str) -> list[StoredMemory]:
        """Devuelve todas las memorias que mencionan una entidad."""
        ids = self._por_entidad.get(entidad, [])
        return [self._memorias[i] for i in ids]

    def contar(self) -> int:
        """Devuelve la cantidad total de memorias."""
        return len(self._memorias)

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas del almacén de memorias."""
        por_tipo: dict[str, int] = {}
        for memoria in self._memorias.values():
            por_tipo[memoria.tipo] = por_tipo.get(memoria.tipo, 0) + 1

        confianza_promedio = (
            sum(m.confianza for m in self._memorias.values()) / len(self._memorias)
            if self._memorias else 0.0
        )

        return {
            "total_memorias": len(self._memorias),
            "por_tipo": por_tipo,
            "confianza_promedio": confianza_promedio,
            "entidades_unicas": len(self._por_entidad),
        }

    def limpiar(self) -> None:
        """Limpia todas las memorias del almacén."""
        self._memorias.clear()
        self._por_tipo.clear()
        self._por_entidad.clear()


__all__ = ["MemoryStore", "StoredMemory"]
