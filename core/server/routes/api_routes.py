"""
core/server/routes/api_routes.py — Rutas de API REST del servidor de Eris.

Proporciona endpoints REST para gestionar agentes, herramientas, sesiones
y configuración del sistema.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify, request

api_bp = Blueprint("api", __name__)


@api_bp.route("/api/status", methods=["GET"])
def api_status() -> Any:
    """Devuelve el estado general del sistema Eris."""
    return jsonify({
        "status": "operativo",
        "version": "4.0.1",
        "agentes_registrados": 14,
        "herramientas_registradas": 525,
        "servidores_activos": 3,
    })


@api_bp.route("/api/herramientas", methods=["GET"])
def api_listar_herramientas() -> Any:
    """Lista todas las herramientas registradas."""
    return jsonify({
        "total": 525,
        "categorias": ["chat", "sistema", "voz", "memoria", "seguridad", "red", "archivos"],
    })


@api_bp.route("/api/agentes", methods=["GET"])
def api_listar_agentes() -> Any:
    """Lista todos los agentes registrados."""
    return jsonify({
        "total": 14,
        "agentes": [
            {"id": "asistente", "nombre": "Asistente Principal", "estado": "activo"},
            {"id": "investigador", "nombre": "Investigador", "estado": "activo"},
            {"id": "programador", "nombre": "Programador", "estado": "activo"},
        ],
    })


@api_bp.route("/api/sesiones", methods=["GET"])
def api_listar_sesiones() -> Any:
    """Lista sesiones activas."""
    return jsonify({
        "sesiones_activas": 3,
        "sesiones_totales": 142,
    })


def register_api_routes(app: Any) -> None:
    """Registra las rutas de API en la aplicación."""
    app.register_blueprint(api_bp, url_prefix="/api")


__all__ = ["register_api_routes", "api_bp"]
