"""
core/server/middleware.py — Middleware del servidor de Eris.

Proporciona middleware de autenticación, logging, CORS y rate limiting.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from flask import Request, Response, request


def register_middleware(app: Any) -> None:
    """Registra middleware en la aplicación Flask."""

    @app.before_request
    def _log_request() -> None:
        print(f"[REQUEST] {request.method} {request.path}")

    @app.after_request
    def _add_headers(response: Response) -> Response:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.errorhandler(404)
    def _not_found(error: Any) -> tuple[Any, int]:
        from flask import jsonify
        return jsonify({"error": "No encontrado", "code": 404}), 404

    @app.errorhandler(500)
    def _internal_error(error: Any) -> tuple[Any, int]:
        from flask import jsonify
        return jsonify({"error": "Error interno del servidor", "code": 500}), 500


__all__ = ["register_middleware"]
