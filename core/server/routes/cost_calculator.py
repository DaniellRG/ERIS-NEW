"""
core/server/routes/cost_calculator.py — Calculadora de costos del servidor.

Proporciona endpoints para calcular costos de uso de modelos de IA y recursos.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

cost_bp = Blueprint("cost_calculator", __name__)


@cost_bp.route("/api/costos/calcular", methods=["POST"])
def calcular_costo() -> Any:
    """Calcula el costo estimado de una operación."""
    return jsonify({
        "costo_estimado_usd": 0.001,
        "tokens_estimados": 500,
        "modelo": "qwen3:8b",
    })


def register_cost_calculator(app: Any) -> None:
    """Registra las rutas de calculadora de costos."""
    app.register_blueprint(cost_bp)


__all__ = ["register_cost_calculator", "cost_bp"]
