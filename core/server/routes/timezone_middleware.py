"""
core/server/routes/timezone_middleware.py — Middleware de zona horaria.

Proporciona middleware para manejar zonas horarias en las respuestas del servidor.
"""

from __future__ import annotations

from typing import Any

from flask import Request, Response


def register_timezone_middleware(app: Any) -> None:
    """Registra middleware de zona horaria en la aplicación."""

    @app.after_request
    def _agregar_zona_horaria(response: Response) -> Response:
        response.headers["X-Timezone"] = "America/Argentina/Buenos_Aires"
        return response


__all__ = ["register_timezone_middleware"]
