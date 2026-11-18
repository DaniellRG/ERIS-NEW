"""
core/recipes/__init__.py — Sistema de recetas para ERIS.

Proporciona un sistema de recetas predefinidas para flujos de trabajo
comunes de Eris, con composición, carga y datos de ejemplo.

Modelo: OpenJarvis core/recipes/.

Uso típico:
    from core.recipes import RecipeComposer, RecipeLoader
    composer = RecipeComposer()
    receta = composer.crear_receta("investigacion_web", ["buscar", "sintetizar", "citar"])
"""

from core.recipes.composer import RecipeComposer, Recipe, RecipeStep
from core.recipes.loader import RecipeLoader

__all__ = [
    "RecipeComposer",
    "Recipe",
    "RecipeStep",
    "RecipeLoader",
]
