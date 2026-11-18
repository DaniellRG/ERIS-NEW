"""
core/server/routes/stream_bridge.py — Puente de flujos del servidor.

Proporciona endpoints para streaming de datos en tiempo real.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

stream_bp = Blueprint("stream_bridge", __name__)


@stream_bp.route("/api/stream/estado", methods=["GET"])
def estado_stream() -> Any:
    """Devuelve el estado de los flujos de streaming."""
    return jsonify({
        "flujos_activos": 0,
        "bytes_transferidos": 0,
    })


def register_stream_bridge(app: Any) -> None:
    """Registra las rutas del puente de flujos."""
    app.register_blueprint(stream_bp)


__all__ = ["register_stream_bridge", "stream_bp"]
