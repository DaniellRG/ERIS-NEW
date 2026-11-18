"""
core/templates/agent_templates.py — Plantillas de agentes para ERIS.

Define plantillas predefinidas de agentes con herramientas, permisos y
prompts del sistema ya configurados, para crear agentes especializados
rápidamente sin tener que configurar todo desde cero.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class AgentTemplate:
    """Una plantilla de agente con configuración predefinida."""

    template_id: str
    name: str
    description: str
    system_prompt: str
    tools: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def instantiate(
        self,
        name: str,
        overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Crea una instancia del agente a partir de esta plantilla.

        Devuelve un diccionario con la configuración del agente.
        """
        overrides = overrides or {}
        return {
            "agent_id": overrides.get("agent_id", f"{self.template_id}_{name}"),
            "name": overrides.get("name", name),
            "template_id": self.template_id,
            "system_prompt": overrides.get("system_prompt", self.system_prompt),
            "tools": overrides.get("tools", list(self.tools)),
            "permissions": overrides.get("permissions", list(self.permissions)),
            "capabilities": overrides.get("capabilities", list(self.capabilities)),
            "metadata": {**self.metadata, **overrides.get("metadata", {})},
        }


class AgentTemplateRegistry:
    """
    Registro de plantillas de agentes.

    Permite registrar, obtener y crear instancias de agentes a partir de
    plantillas predefinidas.
    """

    def __init__(self) -> None:
        self._templates: dict[str, AgentTemplate] = {}
        self._register_default_templates()

    def _register_default_templates(self) -> None:
        """Registra las plantillas predeterminadas de Eris."""

        # Investigador: busca información en web y archivos
        self.register(AgentTemplate(
            template_id="research_agent",
            name="Investigador",
            description="Agente especializado en búsqueda y recopilación de información",
            system_prompt=(
                "Eres un investigador experto. Tu tarea es buscar, recopilar y "
                "sintetizar información sobre cualquier tema. Usa las herramientas "
                "de búsqueda web y archivos para encontrar datos relevantes, y "
                "siempre cita tus fuentes. Responde en español."
            ),
            tools=["web_search", "super_search", "browser"],
            permissions=["network:fetch", "file:read"],
            capabilities=["research", "synthesis", "citation"],
        ))

        # Programador: escribe y ejecuta código
        self.register(AgentTemplate(
            template_id="coder_agent",
            name="Programador",
            description="Agente especializado en escritura y ejecución de código",
            system_prompt=(
                "Eres un programador experto. Escribe código limpio, bien documentado "
                "y funcional. Puedes ejecutar código para probarlo y depurarlo. "
                "Responde en español."
            ),
            tools=["calculator", "code_interpreter", "file_editor", "git_control"],
            permissions=["code:execute", "file:write", "file:read"],
            capabilities=["coding", "debugging", "testing"],
        ))

        # Asistente personal: gestiona calendario, email, tareas
        self.register(AgentTemplate(
            template_id="assistant_agent",
            name="Asistente Personal",
            description="Agente para gestión de calendario, email y tareas diarias",
            system_prompt=(
                "Eres un asistente personal amable y eficiente. Ayudas al usuario con "
                "su calendario, email, recordatorios y tareas diarias. Siempre sé "
                "proactivo y organizado. Responde en español."
            ),
            tools=["calendar", "gmail", "scheduler"],
            permissions=["channel:send", "schedule:create"],
            capabilities=["scheduling", "communication", "task_management"],
        ))

        # Analista de datos: consulta bases de datos y analiza
        self.register(AgentTemplate(
            template_id="analyst_agent",
            name="Analista de Datos",
            description="Agente especializado en consultas de bases de datos y análisis",
            system_prompt=(
                "Eres un analista de datos experto. Consulta bases de datos, "
                "analiza datos y genera reportes. Siempre usa consultas de solo "
                "lectura cuando sea posible. Responde en español."
            ),
            tools=["db_query", "calculator"],
            permissions=["file:read", "network:fetch"],
            capabilities=["data_analysis", "sql", "reporting"],
        ))

        # Investigador profundo: investigación multi-paso
        self.register(AgentTemplate(
            template_id="deep_research_agent",
            name="Investigador Profundo",
            description="Agente de investigación autónoma de múltiples pasos",
            system_prompt=(
                "Eres un investigador profundo. Descomplejas preguntas complejas en "
                "subpreguntas, ejecutas múltiples búsquedas, recopilas fuentes y "
                "sintetizas una respuesta narrativa completa. Autoevaluas la calidad "
                "y regeneras si es necesario. Responde en español."
            ),
            tools=["web_search", "super_search", "browser", "deep_research"],
            permissions=["network:fetch", "file:read"],
            capabilities=["deep_research", "multi_step", "synthesis"],
        ))

    def register(self, template: AgentTemplate) -> None:
        """Registra una plantilla en el registro."""
        self._templates[template.template_id] = template

    def get(self, template_id: str) -> AgentTemplate | None:
        """Devuelve una plantilla por su ID."""
        return self._templates.get(template_id)

    def list_templates(self) -> list[str]:
        """Devuelve los IDs de todas las plantillas registradas."""
        return list(self._templates.keys())

    def create_agent(
        self,
        template_id: str,
        name: str,
        overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """
        Crea una instancia de agente a partir de una plantilla.

        Devuelve None si la plantilla no existe.
        """
        template = self.get(template_id)
        if template is None:
            return None
        return template.instantiate(name, overrides)


__all__ = ["AgentTemplate", "AgentTemplateRegistry"]
