"""
core/analytics/bridge.py — Puente entre el bus de eventos y analytics.

Conecta el event bus de Eris con el sistema de analytics, permitiendo que
eventos internos se envíen automáticamente como eventos de analytics con
redacción de PII.
"""

from __future__ import annotations

from typing import Any, Optional

from core.analytics.client import AnalyticsClient
from core.analytics.redaction import PIIRedaction


class AnalyticsBridge:
    """
    Puente que conecta el event bus de Eris con analytics.

    Suscríbete a eventos del bus y los reenvía como eventos de analytics,
    aplicando redacción de PII automáticamente.
    """

    def __init__(
        self,
        event_bus: Any,
        analytics_client: Optional[AnalyticsClient] = None,
        redaction: Optional[PIIRedaction] = None,
        event_mapping: Optional[dict[str, str]] = None,
    ) -> None:
        self.event_bus = event_bus
        self.analytics_client = analytics_client or AnalyticsClient()
        self.redaction = redaction or PIIRedaction()
        self.event_mapping = event_mapping or self._default_mapping()
        self._subscribed = False

    def _default_mapping(self) -> dict[str, str]:
        """Mapeo predeterminado de eventos de Eris a eventos de analytics."""
        return {
            "tool_call_start": "tool.call",
            "tool_call_end": "tool.success",
            "security_alert": "security.alert",
            "security_block": "security.block",
            "capability_denied": "capability.denied",
            "chat_exchange_completed": "agent.response",
            "agent_turn_start": "agent.query",
            "loop_guard_triggered": "system.warning",
        }

    def subscribe(self) -> None:
        """Suscribe el bridge al event bus."""
        if self._subscribed:
            return
        bus = self.event_bus
        for event_type, analytics_event in self.event_mapping.items():
            try:
                bus.subscribe(event_type, self._handle_event)
            except Exception:
                pass
        self._subscribed = True

    def unsubscribe(self) -> None:
        """Desuscribe el bridge del event bus."""
        if not self._subscribed:
            return
        bus = self.event_bus
        for event_type in self.event_mapping:
            try:
                bus.unsubscribe(event_type, self._handle_event)
            except Exception:
                pass
        self._subscribed = False

    def _handle_event(self, event: Any) -> None:
        """Maneja un evento del bus y lo envía a analytics."""
        try:
            event_type = getattr(event, "event_type", None) or getattr(event, "type", None) or "unknown"
            analytics_event = self.event_mapping.get(str(event_type), str(event_type))

            properties = {}
            if hasattr(event, "data") and isinstance(event.data, dict):
                properties = self.redaction.redact_dict(event.data)

            self.analytics_client.send_event(
                event_name=analytics_event,
                properties=properties,
            )
        except Exception:
            # Fallar silenciosamente: analytics no debe bloquear el bus
            pass

    def track_custom(
        self,
        event_name: str,
        properties: Optional[dict[str, Any]] = None,
    ) -> None:
        """Rastrea un evento personalizado en analytics."""
        safe_properties = self.redaction.redact_dict(properties or {})
        self.analytics_client.send_event(event_name=event_name, properties=safe_properties)


__all__ = ["AnalyticsBridge"]
