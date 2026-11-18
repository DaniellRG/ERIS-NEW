"""
core/analytics/__init__.py — Sistema de analytics con redaction de PII para ERIS.

Modelo: OpenJarvis core/analytics/. Proporciona recopilación de métricas,
agregación de eventos, identificación de usuarios y redaction automática de
datos personales (PII) antes de enviar a sistemas externos.

Incluye:
  * AnalyticsClient: cliente para enviar eventos
  * AnalyticsAggregator: agregador de métricas
  * AnalyticsBridge: puente entre el bus de eventos y analytics
  * Identity: gestión de identidad de usuario (anonimizada)
  * AnalyticsEvents: tipos de eventos de analytics
  * PIIRedaction: redacción automática de PII en eventos

Uso típico:
    from core.analytics import AnalyticsClient, PIIRedaction
    client = AnalyticsClient(endpoint='https://analytics.eris.local/collect')
    redacted = PIIRedaction.redact({'email': 'juan@email.com', 'texto': 'Hola'})
    client.send_event('chat_message', redacted)
"""

from core.analytics.client import AnalyticsClient
from core.analytics.aggregator import AnalyticsAggregator
from core.analytics.bridge import AnalyticsBridge
from core.analytics.identity import IdentityManager, AnonymousIdentity
from core.analytics.events import AnalyticsEvents, EventCategory
from core.analytics.redaction import PIIRedaction, RedactionRule

__all__ = [
    "AnalyticsClient",
    "AnalyticsAggregator",
    "AnalyticsBridge",
    "IdentityManager",
    "AnonymousIdentity",
    "AnalyticsEvents",
    "EventCategory",
    "PIIRedaction",
    "RedactionRule",
]
