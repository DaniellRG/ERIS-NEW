"""
core/server/__init__.py — Servidor web de ERIS.

Proporciona un servidor web con múltiples rutas de API para gestión de
agentes, herramientas, sesiones, analytics, conectores y más.

Modelo: OpenJarvis core/server/.

Uso típico:
    from core.server.app import create_app
    app = create_app()
    app.run(host="127.0.0.1", port=8080)
"""

from core.server.app import create_app

__all__ = ["create_app"]
