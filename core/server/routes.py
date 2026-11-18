"""
core/server/routes.py — Registro de todas las rutas del servidor.

Registra los blueprints de todos los módulos de rutas en la aplicación Flask.
"""

from __future__ import annotations

from typing import Any

from core.server.routes.agent_manager_routes import register_agent_manager_routes
from core.server.routes.analytics_routes import register_analytics_routes
from core.server.routes.approval_routes import register_approval_routes
from core.server.routes.api_routes import register_api_routes
from core.server.routes.channel_bridge import register_channel_bridge
from core.server.routes.cloud_router import register_cloud_router
from core.server.routes.comparison import register_comparison
from core.server.routes.connectors_router import register_connectors_router
from core.server.routes.cost_calculator import register_cost_calculator
from core.server.routes.daemon import register_daemon_routes
from core.server.routes.dashboard import register_dashboard
from core.server.routes.digest_routes import register_digest_routes
from core.server.routes.middleware import register_middleware
from core.server.routes.model_capabilities import register_model_capabilities
from core.server.routes.models import register_models_routes
from core.server.routes.research_router import register_research_router
from core.server.routes.savings import register_savings
from core.server.routes.session_store import register_session_store
from core.server.routes.stream_bridge import register_stream_bridge
from core.server.routes.timezone_middleware import register_timezone_middleware
from core.server.routes.upload_router import register_upload_router
from core.server.routes.webhook_routes import register_webhook_routes
from core.server.routes.ws_bridge import register_ws_bridge


def register_routes(app: Any) -> None:
    """Registra todas las rutas en la aplicación Flask."""
    _register_agent_manager(app)
    _register_analytics(app)
    _register_approval(app)
    _register_api(app)
    _register_channel_bridge(app)
    _register_cloud_router(app)
    _register_comparison(app)
    _register_connectors(app)
    _register_cost_calculator(app)
    _register_daemon(app)
    _register_dashboard(app)
    _register_digest(app)
    _register_middleware(app)
    _register_model_capabilities(app)
    _register_models(app)
    _register_research(app)
    _register_savings(app)
    _register_session_store(app)
    _register_stream_bridge(app)
    _register_timezone(app)
    _register_upload(app)
    _register_webhook(app)
    _register_ws_bridge(app)


def _register_agent_manager(app: Any) -> None:
    register_agent_manager_routes(app)

def _register_analytics(app: Any) -> None:
    register_analytics_routes(app)

def _register_approval(app: Any) -> None:
    register_approval_routes(app)

def _register_api(app: Any) -> None:
    register_api_routes(app)

def _register_channel_bridge(app: Any) -> None:
    register_channel_bridge(app)

def _register_cloud_router(app: Any) -> None:
    register_cloud_router(app)

def _register_comparison(app: Any) -> None:
    register_comparison(app)

def _register_connectors(app: Any) -> None:
    register_connectors_router(app)

def _register_cost_calculator(app: Any) -> None:
    register_cost_calculator(app)

def _register_daemon(app: Any) -> None:
    register_daemon_routes(app)

def _register_dashboard(app: Any) -> None:
    register_dashboard(app)

def _register_digest(app: Any) -> None:
    register_digest_routes(app)

def _register_middleware(app: Any) -> None:
    register_middleware(app)

def _register_model_capabilities(app: Any) -> None:
    register_model_capabilities(app)

def _register_models(app: Any) -> None:
    register_models_routes(app)

def _register_research(app: Any) -> None:
    register_research_router(app)

def _register_savings(app: Any) -> None:
    register_savings(app)

def _register_session_store(app: Any) -> None:
    register_session_store(app)

def _register_stream_bridge(app: Any) -> None:
    register_stream_bridge(app)

def _register_timezone(app: Any) -> None:
    register_timezone_middleware(app)

def _register_upload(app: Any) -> None:
    register_upload_router(app)

def _register_webhook(app: Any) -> None:
    register_webhook_routes(app)

def _register_ws_bridge(app: Any) -> None:
    register_ws_bridge(app)


__all__ = ["register_routes"]
