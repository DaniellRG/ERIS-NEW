"""
core/server/routes/channel_bridge.py — Puente de canales del servidor.

Proporciona endpoints para conectar canales de mensajería con Eris.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

channel_bridge_bp = Blueprint("channel_bridge", __name__)


@channel_bridge_bp.route("/api/canales/puente/conectar", methods=["POST"])
def conectar_canal() -> Any:
    """Conecta un canal de mensajería a Eris."""
    return jsonify({"canal": "slack", "conectado": True})


@channel_bridge_bp.route("/api/canales/puente/desconectar", methods=["POST"])
def desconectar_canal() -> Any:
    """Desconecta un canal de mensajería."""
    return jsonify({"canal": "slack", "conectado": False})


def register_channel_bridge(app: Any) -> None:
    """Registra las rutas del puente de canales."""
    app.register_blueprint(channel_bridge_bp)


__all__ = ["register_channel_bridge", "channel_bridge_bp"]
