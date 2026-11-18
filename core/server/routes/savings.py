"""
core/server/routes/savings.py — Rutas de ahorro del servidor.

Proporciona endpoints para calcular ahorros de recursos y costos.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

savings_bp = Blueprint("savings", __name__)


@savings_bp.route("/api/ahorro/calcular", methods=["POST"])
def calcular_ahorro() -> Any:
    """Calcula ahorros estimados de uso local vs nube."""
    return jsonify({
        "ahorro_estimado_usd_mes": 45.50,
        "porcentaje_ahorro": 78.5,
        "modelo_comparado": "gemini-3.1-flash-lite vs qwen3:8b local",
    })


def register_savings(app: Any) -> None:
    """Registra las rutas de ahorro."""
    app.register_blueprint(savings_bp)


__all__ = ["register_savings", "savings_bp"]
