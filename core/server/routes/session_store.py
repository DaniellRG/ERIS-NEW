"""
core/server/routes/session_store.py — Rutas de almacenamiento de sesiones.

Proporciona endpoints para gestionar sesiones de usuario almacenadas.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

session_bp = Blueprint("session_store", __name__)


@session_bp.route("/api/sesiones/almacenadas", methods=["GET"])
def listar_sesiones_almacenadas() -> Any:
    """Lista sesiones almacenadas."""
    return jsonify({
        "total": 142,
        "activas": 3,
        "archivadas": 139,
    })


@session_bp.route("/api/sesiones/<sesion_id>", methods=["GET"])
def obtener_sesion(sesion_id: str) -> Any:
    """Obtiene una sesión específica por su ID."""
    return jsonify({
        "sesion_id": sesion_id,
        "estado": "archivada",
        "fecha_creacion": "2026-11-15T10:30:00Z",
    })


def register_session_store(app: Any) -> None:
    """Registra las rutas de almacenamiento de sesiones."""
    app.register_blueprint(session_bp)


__all__ = ["register_session_store", "session_bp"]
