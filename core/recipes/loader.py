"""
core/recipes/loader.py — Cargador de recetas para ERIS.

Carga recetas desde archivos JSON y YAML, y las registra en el
compositor de recetas.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.recipes.composer import Recipe, RecipeStep, RecipeComposer


class RecipeLoader:
    """Cargador de recetas desde archivos."""

    def __init__(self, compositor: RecipeComposer) -> None:
        self.compositor = compositor

    def cargar_desde_archivo(self, ruta_archivo: str) -> str | None:
        """Carga una receta desde un archivo JSON."""
        ruta = Path(ruta_archivo)
        if not ruta.exists():
            return None

        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            return self._cargar_desde_datos(datos)
        except Exception:
            return None

    def cargar_desde_directorio(self, directorio: str) -> list[str]:
        """Carga todas las recetas desde un directorio."""
        ruta_dir = Path(directorio)
        if not ruta_dir.exists():
            return []

        recetas_cargadas: list[str] = []
        for archivo in ruta_dir.glob("*.json"):
            receta_id = self.cargar_desde_archivo(str(archivo))
            if receta_id:
                recetas_cargadas.append(receta_id)
        return recetas_cargadas

    def _cargar_desde_datos(self, datos: dict[str, Any]) -> str | None:
        """Carga una receta desde un diccionario de datos."""
        try:
            receta_id = datos.get("receta_id", "")
            nombre = datos.get("nombre", "")
            descripcion = datos.get("descripcion", "")

            pasos: list[RecipeStep] = []
            for paso_datos in datos.get("pasos", []):
                paso = RecipeStep(
                    paso_id=paso_datos.get("paso_id", ""),
                    nombre=paso_datos.get("nombre", ""),
                    herramienta=paso_datos.get("herramienta"),
                    agente=paso_datos.get("agente"),
                    accion=paso_datos.get("accion"),
                    parametros=paso_datos.get("parametros", {}),
                    condicion=paso_datos.get("condicion"),
                    siguiente=paso_datos.get("siguiente"),
                )
                pasos.append(paso)

            receta = Recipe(
                receta_id=receta_id,
                nombre=nombre,
                descripcion=descripcion,
                pasos=pasos,
                paso_inicial=datos.get("paso_inicial"),
                metadatos=datos.get("metadatos", {}),
            )

            self.compositor.registrar_receta(receta)
            return receta_id
        except Exception:
            return None

    def guardar_receta(self, receta: Recipe, ruta_archivo: str) -> bool:
        """Guarda una receta en un archivo JSON."""
        try:
            datos = {
                "receta_id": receta.receta_id,
                "nombre": receta.nombre,
                "descripcion": receta.descripcion,
                "pasos": [
                    {
                        "paso_id": paso.paso_id,
                        "nombre": paso.nombre,
                        "herramienta": paso.herramienta,
                        "agente": paso.agente,
                        "accion": paso.accion,
                        "parametros": paso.parametros,
                        "condicion": paso.condicion,
                        "siguiente": paso.siguiente,
                    }
                    for paso in receta.pasos
                ],
                "paso_inicial": receta.paso_inicial,
                "metadatos": receta.metadatos,
            }
            ruta = Path(ruta_archivo)
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
            return True
        except Exception:
            return False


__all__ = ["RecipeLoader"]
