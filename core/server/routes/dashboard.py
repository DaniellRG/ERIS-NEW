"""
core/server/routes/dashboard.py — Rutas del dashboard web.

Proporciona endpoints para el panel web de Eris.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify, render_template_string

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard", methods=["GET"])
def panel_dashboard() -> Any:
    """Devuelve el panel web de Eris."""
    html = """
    <html>
    <head><title>Eris Dashboard</title></head>
    <body>
        <h1>Eris Dashboard</h1>
        <p>Estado: Operativo</p>
        <p>Versión: 4.0.1</p>
    </body>
    </html>
    """
    return html


@dashboard_bp.route("/api/dashboard/estadisticas", methods=["GET"])
def estadisticas_dashboard() -> Any:
    """Devuelve estadísticas para el dashboard."""
    return jsonify({
        "agentes_activos": 3,
        "herramientas_ejecutadas_hoy": 1234,
        "errores": 0,
        "uptime_horas": 3.7,
    })


def register_dashboard(app: Any) -> None:
    """Registra las rutas del dashboard."""
    app.register_blueprint(dashboard_bp)


__all__ = ["register_dashboard", "dashboard_bp"]
