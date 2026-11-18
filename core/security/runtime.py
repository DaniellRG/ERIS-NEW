"""
core/security/runtime.py — Utilidades de seguridad para runtime de ERIS.

Modelo: OpenJarvis security/runtime.py. Proporciona funciones para inyectar
políticas de capacidades y limitadores de velocidad en agentes y herramientas
de forma segura.

Uso típico:
    from core.security.runtime import wire_agent_security
    wire_agent_security(agent, bus=bus, capability_policy=policy, agent_id="agente1")
"""

from __future__ import annotations

from typing import Any, Dict, Optional


def agent_security_kwargs(
    agent_cls: Any,
    *,
    capability_policy: Optional[Any] = None,
    rate_limiter: Optional[Any] = None,
    agent_id: str = "",
) -> Dict[str, Any]:
    """Construye kwargs de seguridad para un constructor de agente.

    Solo incluye kwargs que el constructor del agente acepta explícitamente
    o que acepta a través de **kwargs.
    """
    values = {
        "capability_policy": capability_policy,
        "rate_limiter": rate_limiter,
        "agent_id": agent_id,
    }
    return {
        name: value
        for name, value in values.items()
        if value is not None and _accepts_kwarg(agent_cls, name)
    }


def _accepts_kwarg(agent_cls: Any, name: str) -> bool:
    """Devuelve True si el constructor del agente acepta *name*."""
    try:
        import inspect

        parameters = inspect.signature(agent_cls.__init__).parameters
    except (TypeError, ValueError):
        return False
    return name in parameters or any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )


def wire_agent_security(
    agent: Any,
    *,
    bus: Optional[Any] = None,
    capability_policy: Optional[Any] = None,
    rate_limiter: Optional[Any] = None,
    agent_id: str = "",
    overwrite: bool = True,
) -> None:
    """Conecta seguridad en tiempo de ejecución a un agente ya creado.

    Asigna política de capacidades, limitador de velocidad, ID de agente y
    bus de eventos al agente y a su ejecutor de herramientas si existe.
    """
    if agent is None:
        return

    if bus is not None:
        agent._bus = bus

    if capability_policy is not None and (
        overwrite or getattr(agent, "_capability_policy", None) is None
    ):
        agent._capability_policy = capability_policy

    if rate_limiter is not None and (
        overwrite or getattr(agent, "_rate_limiter", None) is None
    ):
        agent._rate_limiter = rate_limiter

    if agent_id and (
        overwrite or not getattr(agent, "_runtime_agent_id", "")
    ):
        agent._runtime_agent_id = agent_id

    # Sincronizar con el ejecutor de herramientas si existe
    executor = getattr(agent, "_tool_executor", None)
    if executor is not None:
        if bus is not None:
            executor._bus = bus
        if capability_policy is not None and (
            overwrite or getattr(executor, "_capability_policy", None) is None
        ):
            executor._capability_policy = capability_policy
        if rate_limiter is not None and (
            overwrite or getattr(executor, "_rate_limiter", None) is None
        ):
            executor._rate_limiter = rate_limiter
        if agent_id:
            executor._agent_id = agent_id


def execute_secured_tool(
    tool: Any,
    params: Dict[str, Any],
    *,
    bus: Optional[Any] = None,
    capability_policy: Optional[Any] = None,
    rate_limiter: Optional[Any] = None,
    agent_id: str,
) -> Any:
    """Ejecuta una herramienta a través de las puertas de seguridad estándar.

    Crea un ejecutor temporal, ejecuta la herramienta y devuelve el resultado.
    """
    from core.permission_gate import PermissionGate

    gate = PermissionGate()
    result = gate.check(tool.name if hasattr(tool, "name") else str(tool), params, user=agent_id)
    if not result.allowed:
        raise PermissionError(f"Herramienta denegada: {result.reason}")

    # Ejecutar la herramienta
    if hasattr(tool, "execute"):
        return tool.execute(**params if isinstance(params, dict) else {})
    elif hasattr(tool, "__call__"):
        return tool(**params if isinstance(params, dict) else {})
    else:
        return tool


def authorize_secured_operation(
    operation: str,
    required_capabilities: Iterable[str],
    *,
    bus: Optional[Any] = None,
    capability_policy: Optional[Any] = None,
    rate_limiter: Optional[Any] = None,
    agent_id: str,
) -> bool:
    """Autoriza una operación no-BaseTool a través de las puertas estándar.

    Verifica que el agente tenga las capacidades requeridas para la operación.
    """
    from core.permission_gate import PermissionGate

    gate = PermissionGate()
    params = {"agent_id": agent_id, "capabilities": list(required_capabilities)}
    result = gate.check(operation, params, user=agent_id)
    return result.allowed


from typing import Iterable  # noqa: E402


__all__ = [
    "agent_security_kwargs",
    "authorize_secured_operation",
    "execute_secured_tool",
    "wire_agent_security",
]
