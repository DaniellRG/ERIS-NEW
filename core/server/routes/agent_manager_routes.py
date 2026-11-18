"""
core/server/routes/agent_manager_routes.py — Rutas de gestión de agentes.

Proporciona endpoints para crear, listar y gestionar agentes especializados.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify

agent_manager_bp = Blueprint("agent_manager", __name__)


@agent_manager_bp.route("/api/agent-manager/agentes", methods=["GET"])
def listar_agentes() -> Any:
    """Lista todos los agentes del gestor."""
    return jsonify({
        "agentes": [
            {"id": "asistente", "estado": "activo", "tareas": 5},
            {"id": "investigador", "estado": "activo", "tareas": 3},
            {"id": "programador", "estado": "inactivo", "tareas": 0},
        ],
    })


@agent_manager_bp.route("/api/agent-manager/agentes/<agente_id>/iniciar", methods=["POST"])
def iniciar_agente(agente_id: str) -> Any:
    """Inicia un agente específico."""
    return jsonify({"agente": agente_id, "estado": "iniciado"})


@agent_manager_bp.route("/api/agent-manager/agentes/<agente_id>/detener", methods=["POST"])
def detener_agente(agente_id: str) -> Any:
    """Detiene un agente específico."""
    return jsonify({"agente": agente_id, "estado": "detenido"})


def register_agent_manager_routes(app: Any) -> None:
    """Registra las rutas de gestión de agentes."""
    app.register_blueprint(agent_manager_bp)


__all__ = ["register_agent_manager_routes", "agent_manager_bp"]
