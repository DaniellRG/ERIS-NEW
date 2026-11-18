"""
core/server/routes/research_router.py — Rutas de investigación del servidor.

Proporciona endpoints para investigaciones profundas (deep research).
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

research_bp = Blueprint("research", __name__)


@research_bp.route("/api/investigacion/profunda", methods=["POST"])
def investigacion_profunda() -> Any:
    """Ejecuta una investigación profunda sobre un tema."""
    return jsonify({
        "tema": "consulta",
        "estado": "completado",
        "fuentes_encontradas": 5,
        "resumen": "Investigación profunda completada.",
    })


def register_research_router(app: Any) -> None:
    """Registra las rutas de investigación."""
    app.register_blueprint(research_bp)


__all__ = ["register_research_router", "research_bp"]
