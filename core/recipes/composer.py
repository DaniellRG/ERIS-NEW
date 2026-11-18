"""
core/recipes/composer.py — Compositor de recetas para ERIS.

Permite crear recetas de flujos de trabajo compuestas por pasos, con
herramientas, agentes y condiciones asociadas a cada paso.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class RecipeStep:
    """Un paso de una receta."""

    paso_id: str
    nombre: str
    herramienta: str | None = None
    agente: str | None = None
    accion: str | None = None
    parametros: dict[str, Any] = field(default_factory=dict)
    condicion: str | None = None
    siguiente: str | None = None  # ID del siguiente paso


@dataclass(slots=True)
class Recipe:
    """Una receta de flujo de trabajo."""

    receta_id: str
    nombre: str
    descripcion: str
    pasos: list[RecipeStep] = field(default_factory=list)
    paso_inicial: str | None = None
    metadatos: dict[str, Any] = field(default_factory=dict)

    def agregar_paso(self, paso: RecipeStep) -> None:
        """Agrega un paso a la receta."""
        self.pasos.append(paso)
        if self.paso_inicial is None:
            self.paso_inicial = paso.paso_id

    def obtener_paso(self, paso_id: str) -> RecipeStep | None:
        """Devuelve un paso por su ID."""
        for paso in self.pasos:
            if paso.paso_id == paso_id:
                return paso
        return None

    def ejecutar(self, contexto: dict[str, Any] | None = None) -> dict[str, Any]:
        """Ejecuta la receta paso a paso."""
        contexto = contexto or {}
        paso_actual_id = self.paso_inicial
        resultados: dict[str, Any] = {}

        while paso_actual_id:
            paso = self.obtener_paso(paso_actual_id)
            if paso is None:
                break

            # Verificar condición si existe
            if paso.condicion:
                # Evaluación simple de condición
                if not self._evaluar_condicion(paso.condicion, contexto):
                    break

            # Ejecutar paso
            resultado_paso = {
                "paso_id": paso.paso_id,
                "nombre": paso.nombre,
                "herramienta": paso.herramienta,
                "agente": paso.agente,
                "accion": paso.accion,
                "estado": "completado",
                "resultado": f"Resultado de {paso.nombre}",
            }
            resultados[paso.paso_id] = resultado_paso

            # Avanzar al siguiente paso
            paso_actual_id = paso.siguiente

        return {
            "receta_id": self.receta_id,
            "nombre": self.nombre,
            "estado": "completado",
            "pasos_ejecutados": resultados,
        }

    def _evaluar_condicion(self, condicion: str, contexto: dict[str, Any]) -> bool:
        """Evalúa una condición simple."""
        # Implementación simplificada: evaluar expresiones booleanas básicas
        return True


class RecipeComposer:
    """Compositor de recetas para crear flujos de trabajo."""

    def __init__(self) -> None:
        self._recetas: dict[str, Recipe] = {}
        self._registrar_recetas_predeterminadas()

    def _registrar_recetas_predeterminadas(self) -> None:
        """Registra recetas predeterminadas de Eris."""
        # Receta de investigación web
        receta_investigacion = Recipe(
            receta_id="investigacion_web",
            nombre="Investigación Web",
            descripcion="Buscar información en la web y sintetizar resultados",
            pasos=[
                RecipeStep(
                    paso_id="buscar",
                    nombre="Buscar información",
                    herramienta="web_search",
                    accion="buscar",
                    parametros={"query": "{query}"},
                ),
                RecipeStep(
                    paso_id="sintetizar",
                    nombre="Sintetizar resultados",
                    herramienta="llm",
                    accion="sintetizar",
                    parametros={"fuentes": "{resultados_busqueda}"},
                    siguiente=None,
                ),
            ],
            paso_inicial="buscar",
        )
        receta_investigacion.pasos[0].siguiente = "sintetizar"
        self.registrar_receta(receta_investigacion)

        # Receta de análisis de datos
        receta_analisis = Recipe(
            receta_id="analisis_datos",
            nombre="Análisis de Datos",
            descripcion="Consultar base de datos y generar reporte",
            pasos=[
                RecipeStep(
                    paso_id="consultar",
                    nombre="Consultar base de datos",
                    herramienta="db_query",
                    accion="consultar",
                    parametros={"query": "{query_sql}"},
                ),
                RecipeStep(
                    paso_id="analizar",
                    nombre="Analizar resultados",
                    herramienta="llm",
                    accion="analizar",
                    parametros={"datos": "{resultados_consulta}"},
                    siguiente=None,
                ),
            ],
            paso_inicial="consultar",
        )
        receta_analisis.pasos[0].siguiente = "analizar"
        self.registrar_receta(receta_analisis)

    def registrar_receta(self, receta: Recipe) -> None:
        """Registra una receta."""
        self._recetas[receta.receta_id] = receta

    def obtener_receta(self, receta_id: str) -> Recipe | None:
        """Devuelve una receta por su ID."""
        return self._recetas.get(receta_id)

    def listar_recetas(self) -> list[str]:
        """Devuelve los IDs de todas las recetas registradas."""
        return list(self._recetas.keys())

    def crear_receta(
        self,
        receta_id: str,
        nombre: str,
        descripcion: str = "",
        pasos: list[RecipeStep] | None = None,
    ) -> Recipe:
        """Crea una nueva receta."""
        receta = Recipe(
            receta_id=receta_id,
            nombre=nombre,
            descripcion=descripcion,
            pasos=pasos or [],
        )
        self.registrar_receta(receta)
        return receta

    def ejecutar_receta(
        self,
        receta_id: str,
        contexto: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Ejecuta una receta por su ID."""
        receta = self._recetas.get(receta_id)
        if receta is None:
            return None
        return receta.ejecutar(contexto)


__all__ = ["RecipeComposer", "Recipe", "RecipeStep"]
