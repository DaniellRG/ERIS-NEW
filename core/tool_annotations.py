"""
core/tool_annotations.py — Anotaciones de seguridad para herramientas de ERIS.

Modelo: OpenJarvis _TOOL_ANNOTATIONS en mcp/server.py. Define metadatos de
seguridad por herramienta (readOnlyHint, destructiveHint) que se usan para:
  * Informar a clientes MCP sobre el efecto secundario de cada herramienta
  * Ayudar al permission_gate a decidir políticas predeterminadas
  * Ayudar al Tool Resolver a priorizar herramientas de solo lectura

Uso típico:
    from core.tool_annotations import get_annotation, is_destructive, is_read_only

    ann = get_annotation("memory_store")
    # ann → {"destructiveHint": True, "readOnlyHint": False}
    if is_destructive("memory_store"):
        require_confirmation()
"""

from __future__ import annotations

from typing import Any, Optional

# Anotaciones por herramienta (MCP spec 2025-11-25)
TOOL_ANNOTATIONS: dict[str, dict[str, Any]] = {
    # Memoria (lectura)
    "memory_retrieve": {"readOnlyHint": True, "destructiveHint": False},
    "memory_search": {"readOnlyHint": True, "destructiveHint": False},
    "memory_store": {"destructiveHint": True, "readOnlyHint": False},
    "memory_index": {"destructiveHint": True, "readOnlyHint": False},
    # Cálculo y pensamiento (solo lectura)
    "calculator": {"readOnlyHint": True, "destructiveHint": False},
    "think": {"readOnlyHint": True, "destructiveHint": False},
    # Búsqueda web (solo lectura)
    "web_search": {"readOnlyHint": True, "destructiveHint": False},
    # Código e intérprete (destructivo)
    "code_interpreter": {"destructiveHint": True, "readOnlyHint": False},
    "repl": {"destructiveHint": True, "readOnlyHint": False},
    # Canales (envío es destructivo, listado es lectura)
    "channel_send": {"destructiveHint": True, "readOnlyHint": False},
    "channel_list": {"readOnlyHint": True, "destructiveHint": False},
    "channel_status": {"readOnlyHint": True, "destructiveHint": False},
    # Archivos (lectura vs escritura)
    "file_read": {"readOnlyHint": True, "destructiveHint": False},
    "file_write": {"destructiveHint": True, "readOnlyHint": False},
    "file_editor": {"destructiveHint": True, "readOnlyHint": False},
    "delete": {"destructiveHint": True, "readOnlyHint": False},
    # Sistema (administrativo, destructivo)
    "shell_session": {"destructiveHint": True, "readOnlyHint": False},
    "terminal_agent": {"destructiveHint": True, "readOnlyHint": False},
    "pc_control": {"destructiveHint": True, "readOnlyHint": False},
    "process_manager": {"destructiveHint": True, "readOnlyHint": False},
    "git_control": {"destructiveHint": True, "readOnlyHint": False},
    "shutdown_eris": {"destructiveHint": True, "readOnlyHint": False},
    # LLM / chat (no es solo lectura, genera contenido)
    "llm": {"readOnlyHint": False, "destructiveHint": False},
    # Recuperación
    "retrieval": {"readOnlyHint": True, "destructiveHint": False},
}


def get_annotation(tool_name: str) -> dict[str, Any]:
    """Devuelve las anotaciones de una herramienta (vacío si no tiene)."""
    return dict(TOOL_ANNOTATIONS.get(tool_name, {}))


def is_destructive(tool_name: str) -> bool:
    """Devuelve True si la herramienta está marcada como destructiva."""
    return bool(TOOL_ANNOTATIONS.get(tool_name, {}).get("destructiveHint", False))


def is_read_only(tool_name: str) -> bool:
    """Devuelve True si la herramienta está marcada como solo lectura."""
    return bool(TOOL_ANNOTATIONS.get(tool_name, {}).get("readOnlyHint", False))


def list_destructive_tools() -> list[str]:
    """Devuelve todos los nombres de herramientas marcadas como destructivas."""
    return [name for name, ann in TOOL_ANNOTATIONS.items() if ann.get("destructiveHint")]


def list_read_only_tools() -> list[str]:
    """Devuelve todos los nombres de herramientas marcadas como solo lectura."""
    return [name for name, ann in TOOL_ANNOTATIONS.items() if ann.get("readOnlyHint")]


__all__ = [
    "TOOL_ANNOTATIONS",
    "get_annotation",
    "is_destructive",
    "is_read_only",
    "list_destructive_tools",
    "list_read_only_tools",
]
