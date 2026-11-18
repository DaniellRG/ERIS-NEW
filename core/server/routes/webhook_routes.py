"""
core/server/routes/webhook_routes.py — Rutas de webhooks del servidor.

Proporciona endpoints para recibir webhooks de servicios externos.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify, request

webhook_bp = Blueprint("webhook", __name__)


@webhook_bp.route("/api/webhooks/recibir", methods=["POST"])
def recibir_webhook() -> Any:
    """Recibe un webhook de un servicio externo."""
    datos = request.get_json(silent=True) or {}
    return jsonify({
        "recibido": True,
        "evento": datos.get("evento", "desconocido"),
    })


def register_webhook_routes(app: Any) -> None:
    """Registra las rutas de webhooks."""
    app.register_blueprint(webhook_bp)


__all__ = ["register_webhook_routes", "webhook_bp"]
