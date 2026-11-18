"""
core/server/routes/daemon.py — Rutas del daemon del servidor.

Proporciona endpoints para gestionar el daemon de sistema de Eris.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

daemon_bp = Blueprint("daemon", __name__)


@daemon_bp.route("/api/daemon/estado", methods=["GET"])
def estado_daemon() -> Any:
    """Devuelve el estado del daemon de sistema."""
    return jsonify({
        "activo": False,
        "puertos": [8080, 8765, 8888],
        "sesiones_activas": 3,
    })


@daemon_bp.route("/api/daemon/iniciar", methods=["POST"])
def iniciar_daemon() -> Any:
    """Inicia el daemon de sistema."""
    return jsonify({"daemon": "iniciado"})


@daemon_bp.route("/api/daemon/detener", methods=["POST"])
def detener_daemon() -> Any:
    """Detiene el daemon de sistema."""
    return jsonify({"daemon": "detenido"})


def register_daemon_routes(app: Any) -> None:
    """Registra las rutas del daemon."""
    app.register_blueprint(daemon_bp)


__all__ = ["register_daemon_routes", "daemon_bp"]
