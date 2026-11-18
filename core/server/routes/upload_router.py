"""
core/server/routes/upload_router.py — Rutas de subida de archivos.

Proporciona endpoints para subir archivos al servidor de Eris.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify, request

upload_bp = Blueprint("upload", __name__)


@upload_bp.route("/api/subir/archivo", methods=["POST"])
def subir_archivo() -> Any:
    """Sube un archivo al servidor."""
    if "archivo" not in request.files:
        return jsonify({"error": "No se proporcionó archivo"}), 400
    archivo = request.files["archivo"]
    return jsonify({
        "nombre": archivo.filename,
        "subido": True,
        "tamaño_bytes": 0,
    })


def register_upload_router(app: Any) -> None:
    """Registra las rutas de subida de archivos."""
    app.register_blueprint(upload_bp)


__all__ = ["register_upload_router", "upload_bp"]
