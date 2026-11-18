"""
core/server/routes/comparison.py — Rutas de comparación del servidor.

Proporciona endpoints para comparar modelos, herramientas y configuraciones.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

comparison_bp = Blueprint("comparison", __name__)


@comparison_bp.route("/api/comparacion/modelos", methods=["GET"])
def comparar_modelos() -> Any:
    """Compara modelos de IA disponibles."""
    return jsonify({
        "modelos": [
            {"nombre": "qwen3:8b", "velocidad": "37-66 tok/s", "costo": 0},
            {"nombre": "gemini-3.1-flash-lite", "velocidad": "variable", "costo": "cuota gratuita"},
        ],
    })


def register_comparison(app: Any) -> None:
    """Registra las rutas de comparación."""
    app.register_blueprint(comparison_bp)


__all__ = ["register_comparison", "comparison_bp"]
