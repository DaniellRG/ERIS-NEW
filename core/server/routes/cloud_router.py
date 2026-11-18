"""
core/server/routes/cloud_router.py — Enrutador de nube del servidor.

Proporciona endpoints para enrutamiento entre servicios locales y en la nube.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

cloud_router_bp = Blueprint("cloud_router", __name__)


@cloud_router_bp.route("/api/cloud/estado", methods=["GET"])
def estado_cloud() -> Any:
    """Devuelve el estado de la conexión a la nube."""
    return jsonify({
        "conectado": False,
        "proveedor": "ninguno",
        "latencia_ms": 0,
    })


def register_cloud_router(app: Any) -> None:
    """Registra las rutas del enrutador de nube."""
    app.register_blueprint(cloud_router_bp)


__all__ = ["register_cloud_router", "cloud_router_bp"]
