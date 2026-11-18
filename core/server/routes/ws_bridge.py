"""
core/server/routes/ws_bridge.py — Puente de WebSocket del servidor.

Proporciona endpoints para comunicación WebSocket en tiempo real.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

ws_bp = Blueprint("ws_bridge", __name__)


@ws_bp.route("/api/ws/estado", methods=["GET"])
def estado_websocket() -> Any:
    """Devuelve el estado de las conexiones WebSocket."""
    return jsonify({
        "conexiones_activas": 0,
        "mensajes_enviados": 0,
    })


def register_ws_bridge(app: Any) -> None:
    """Registra las rutas del puente WebSocket."""
    app.register_blueprint(ws_bp)


__all__ = ["register_ws_bridge", "ws_bp"]
