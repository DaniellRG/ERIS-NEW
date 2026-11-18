"""
core/prompt/builder.py — Constructor de prompts para ERIS.

Permite construir prompts estructurados con secciones, variables y
plantillas para el sistema de IA de Eris.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class PromptSection:
    """Una sección de un prompt."""

    nombre: str
    contenido: str
    orden: int = 0
    opcional: bool = False


@dataclass(slots=True)
class PromptTemplate:
    """Una plantilla de prompt con secciones y variables."""

    nombre: str
    secciones: list[PromptSection] = field(default_factory=list)
    variables: dict[str, Any] = field(default_factory=dict)
    descripcion: str = ""


class PromptBuilder:
    """Constructor de prompts para Eris."""

    def __init__(self) -> None:
        self._plantillas: dict[str, PromptTemplate] = {}
        self._registrar_plantillas_predeterminadas()

    def _registrar_plantillas_predeterminadas(self) -> None:
        """Registra plantillas de prompts predeterminadas."""
        self.registrar_plantilla(
            PromptTemplate(
                nombre="asistente_base",
                secciones=[
                    PromptSection(
                        nombre="sistema",
                        contenido="Eres {nombre_asistente}, un asistente de inteligencia artificial.{contexto_tiempo}",
                        orden=1,
                    ),
                    PromptSection(
                        nombre="capacidades",
                        contenido="Tus capacidades incluyen: {capacidades}",
                        orden=2,
                    ),
                    PromptSection(
                        nombre="instrucciones",
                        contenido="{instrucciones_especificas}",
                        orden=3,
                    ),
                ],
                variables={
                    "nombre_asistente": "Eris",
                    "capacidades": "chat, herramientas, memoria, voz",
                },
                descripcion="Plantilla base para el asistente Eris",
            )
        )

    def registrar_plantilla(self, plantilla: PromptTemplate) -> None:
        """Registra una plantilla de prompt."""
        self._plantillas[plantilla.nombre] = plantilla

    def obtener_plantilla(self, nombre: str) -> PromptTemplate | None:
        """Devuelve una plantilla por su nombre."""
        return self._plantillas.get(nombre)

    def construir(
        self,
        nombre_plantilla: str,
        variables_extra: dict[str, Any] | None = None,
    ) -> str | None:
        """Construye un prompt a partir de una plantilla."""
        plantilla = self._plantillas.get(nombre_plantilla)
        if plantilla is None:
            return None

        variables = dict(plantilla.variables)
        if variables_extra:
            variables.update(variables_extra)

        # Ordenar secciones por orden
        secciones_ordenadas = sorted(plantilla.secciones, key=lambda s: s.orden)

        partes: list[str] = []
        for seccion in secciones_ordenadas:
            contenido = seccion.contenido
            # Sustituir variables
            for clave, valor in variables.items():
                contenido = contenido.replace("{" + clave + "}", str(valor))
            partes.append(contenido)

        return "\n\n".join(partes)

    def construir_personalizado(
        self,
        secciones: list[PromptSection],
        variables: dict[str, Any] | None = None,
    ) -> str:
        """Construye un prompt a partir de secciones personalizadas."""
        secciones_ordenadas = sorted(secciones, key=lambda s: s.orden)
        partes: list[str] = []
        for seccion in secciones_ordenadas:
            contenido = seccion.contenido
            if variables:
                for clave, valor in variables.items():
                    contenido = contenido.replace("{" + clave + "}", str(valor))
            partes.append(contenido)
        return "\n\n".join(partes)

    def listar_plantillas(self) -> list[str]:
        """Devuelve los nombres de todas las plantillas registradas."""
        return list(self._plantillas.keys())


__all__ = ["PromptBuilder", "PromptSection", "PromptTemplate"]
