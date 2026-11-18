"""
core/intelligence — Capacidades de inteligencia de ERIS (catálogo de modelos, routing).
"""

from core.intelligence.model_catalog import ModelSpec, ModelCatalog, get_model_catalog

__all__ = [
    "ModelSpec",
    "ModelCatalog",
    "get_model_catalog",
]
