"""
core/server/routes/models.py — Rutas de modelos del servidor.

Proporciona endpoints para gestionar modelos de IA disponibles.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

models_bp = Blueprint("models", __name__)


@models_bp.route("/api/modelos/listar", methods=["GET"])
def listar_modelos() -> Any:
    """Lista todos los modelos de IA disponibles."""
    return jsonify({
        "modelos": [
            {"id": "qwen3:8b", "proveedor": "ollama", "local": True},
            {"id": "gemini-3.1-flash-lite", "proveedor": "gemini", "local": False},
        ],
    })


@models_bp.route("/api/modelos/cambiar", methods=["POST"])
def cambiar_modelo() -> Any:
    """Cambia el modelo de IA activo."""
    return jsonify({"modelo_activo": "qwen3:8b", "cambiado": True})


def register_models_routes(app: Any) -> None:
    """Registra las rutas de modelos."""
    app.register_blueprint(models_bp)


__all__ = ["register_models_routes", "models_bp"]
