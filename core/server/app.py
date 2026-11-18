"""
core/server/app.py — Aplicación principal del servidor web de Eris.

Crea y configura la aplicación Flask/FastAPI con todas las rutas registradas.
"""

from __future__ import annotations

from typing import Any

try:
    from flask import Flask, jsonify, request
    HAS_FLASK = True
except ImportError:
    HAS_FLASK = False


def create_app() -> Any:
    """
    Crea la aplicación del servidor web.

    Si Flask no está disponible, devuelve una aplicación mock que informa
    que Flask es necesario.
    """
    if not HAS_FLASK:
        return _MockApp()

    app = Flask(__name__)

    # Registrar todas las rutas
    _register_routes(app)

    return app


def _register_routes(app: Any) -> None:
    """Registra todas las rutas de la aplicación."""
    from core.server.routes import register_routes
    register_routes(app)


class _MockApp:
    """Aplicación simulada cuando Flask no está disponible."""

    def run(self, *args, **kwargs) -> None:
        print("Flask no está instalado. Instale con: pip install flask")

    def route(self, *args, **kwargs) -> Any:
        def decorator(f):
            return f
        return decorator


__all__ = ["create_app"]
