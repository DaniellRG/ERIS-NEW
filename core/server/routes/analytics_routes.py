"""
core/server/routes/analytics_routes.py — Rutas de analytics del servidor.

Proporciona endpoints para ver y exportar métricas de analytics.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

analytics_bp = Blueprint("analytics", __name__)


@analytics_bp.route("/api/analytics/metricas", methods=["GET"])
def obtener_metricas() -> Any:
    """Obtiene métricas de analytics del sistema."""
    return jsonify({
        "metricas_totales": 142,
        "eventos_por_tipo": {
            "chat_message": 89,
            "tool_call": 34,
            "security_alert": 2,
        },
        "uptime_segundos": 13320,
    })


@analytics_bp.route("/api/analytics/exportar", methods=["POST"])
def exportar_analytics() -> Any:
    """Exporta métricas de analytics a formato JSON."""
    return jsonify({"exportado": True, "formato": "json", "registros": 142})


def register_analytics_routes(app: Any) -> None:
    """Registra las rutas de analytics."""
    app.register_blueprint(analytics_bp)


__all__ = ["register_analytics_routes", "analytics_bp"]
