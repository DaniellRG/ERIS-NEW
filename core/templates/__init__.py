"""
core/templates/__init__.py — Plantillas de agentes para ERIS.

Proporciona plantillas predefinidas para crear agentes especializados
rápidamente, con configuración de herramientas, permisos y prompts del
sistema.

Uso típico:
    from core.templates import AgentTemplateRegistry
    registry = AgentTemplateRegistry()
    template = registry.get('research_agent')
    agent = template.instantiate(name='investigador_1')
"""

from core.templates.agent_templates import AgentTemplate, AgentTemplateRegistry

__all__ = [
    "AgentTemplate",
    "AgentTemplateRegistry",
]
