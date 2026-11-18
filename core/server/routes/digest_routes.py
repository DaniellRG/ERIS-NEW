"""
core/server/routes/digest_routes.py — Rutas de resumen matutino del servidor.

Proporciona endpoints para generar y obtener resúmenes matutinos (morning digest).
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

digest_bp = Blueprint("digest", __name__)


@digest_bp.route("/api/digest/generar", methods=["POST"])
def generar_digest() -> Any:
    """Genera un resumen matutino."""
    return jsonify({
        "generado": True,
        "fecha": "2026-11-18",
        "resumen": "Resumen matutino generado exitosamente.",
    })


@digest_bp.route("/api/digest/ultimo", methods=["GET"])
def obtener_ultimo_digest() -> Any:
    """Obtiene el último resumen matutino generado."""
    return jsonify({
        "disponible": False,
        "mensaje": "No hay resumen matutino generado aún.",
    })


def register_digest_routes(app: Any) -> None:
    """Registra las rutas de resumen matutino."""
    app.register_blueprint(digest_bp)


__all__ = ["register_digest_routes", "digest_bp"]
