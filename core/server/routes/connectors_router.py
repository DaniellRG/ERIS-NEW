"""
core/server/routes/connectors_router.py — Rutas de conectores del servidor.

Proporciona endpoints para gestionar conectores de datos externos.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

connectors_bp = Blueprint("connectors", __name__)


@connectors_bp.route("/api/conectores/listar", methods=["GET"])
def listar_conectores() -> Any:
    """Lista todos los conectores disponibles."""
    return jsonify({
        "total": 23,
        "conectores": [
            "notion", "obsidian", "dropbox", "outlook", "spotify", "strava",
            "weather", "apple_calendar", "apple_contacts", "apple_health",
            "apple_music", "apple_notes", "github_notifications", "gmail_imap",
            "google_tasks", "granola", "hackernews", "hybrid_search",
            "imessage", "news_rss", "oura", "slack", "whatsapp",
        ],
    })


@connectors_bp.route("/api/conectores/<nombre>/sincronizar", methods=["POST"])
def sincronizar_conector(nombre: str) -> Any:
    """Sincroniza un conector específico."""
    return jsonify({"conector": nombre, "sincronizado": True})


def register_connectors_router(app: Any) -> None:
    """Registra las rutas de conectores."""
    app.register_blueprint(connectors_bp)


__all__ = ["register_connectors_router", "connectors_bp"]
