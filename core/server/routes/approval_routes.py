"""
core/server/routes/approval_routes.py — Rutas de aprobación del servidor.

Proporciona endpoints para gestionar aprobaciones de herramientas de riesgo
medio/alto en el permission gate.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

approval_bp = Blueprint("approval", __name__)


@approval_bp.route("/api/aprobaciones/pendientes", methods=["GET"])
def listar_aprobaciones_pendientes() -> Any:
    """Lista aprobaciones pendientes de herramientas de riesgo."""
    return jsonify({
        "pendientes": 0,
        "lista": [],
    })


@approval_bp.route("/api/aprobaciones/<herramienta_id>/aprobar", methods=["POST"])
def aprobar_herramienta(herramienta_id: str) -> Any:
    """Aprueba una herramienta específica."""
    return jsonify({"herramienta": herramienta_id, "aprobada": True})


def register_approval_routes(app: Any) -> None:
    """Registra las rutas de aprobación."""
    app.register_blueprint(approval_bp)


__all__ = ["register_approval_routes", "approval_bp"]
