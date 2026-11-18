"""
core/prompt/__init__.py — Sistema de prompts formales para ERIS.

Proporciona un constructor de prompts y contexto temporal para generar
prompts estructurados y consistentes para el sistema de IA.

Modelo: OpenJarvis core/prompt/.

Uso típico:
    from core.prompt import PromptBuilder, TimeContext
    builder = PromptBuilder()
    contexto_tiempo = TimeContext.obtener_actual()
    prompt = builder.construir("Eres un asistente", contexto_tiempo)
"""

from core.prompt.builder import PromptBuilder, PromptSection, PromptTemplate
from core.prompt.time_context import TimeContext, InformacionTiempo

__all__ = [
    "PromptBuilder",
    "PromptSection",
    "PromptTemplate",
    "TimeContext",
    "InformacionTiempo",
]
