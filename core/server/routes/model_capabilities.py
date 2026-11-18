"""
core/server/routes/model_capabilities.py — Rutas de capacidades de modelos.

Proporciona endpoints para consultar capacidades de modelos de IA.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

model_caps_bp = Blueprint("model_capabilities", __name__)


@model_caps_bp.route("/api/modelos/capacidades", methods=["GET"])
def capacidades_modelos() -> Any:
    """Devuelve las capacidades de modelos disponibles."""
    return jsonify({
        "qwen3:8b": {
            "chat": True,
            "herramientas": True,
            "espanol": True,
            "contexto_maximo": 32768,
        },
        "gemini-3.1-flash-lite": {
            "chat": True,
            "herramientas": True,
            "espanol": True,
            "contexto_maximo": 128000,
        },
    })


def register_model_capabilities(app: Any) -> None:
    """Registra las rutas de capacidades de modelos."""
    app.register_blueprint(model_caps_bp)


__all__ = ["register_model_capabilities", "model_caps_bp"]
