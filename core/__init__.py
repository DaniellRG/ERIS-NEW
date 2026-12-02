"""
core/__init__.paquete de núcleo para ERIS.

Expone los módulos principales del núcleo del sistema.
"""

from core.audio_config import get_config
from core.credentials import (
    TOOL_CREDENTIALS,
    OPTIONAL_TOOL_CREDENTIALS,
    is_credential_optional,
    get_required_credentials,
    load_credentials,
    save_credential,
    delete_credential,
    get_credential_status,
    inject_credentials,
    get_tool_credential,
)
from core.credentials import save_credential as save_credential_func
from core.events import EventBus, EventType, Event, get_event_bus
from core.guardrails import GuardrailsEngine, RedactionMode, SecurityBlockError
from core.guardrails import SecretScanner, PIIScanner, ScanResult, ScanFinding
from core.prompt_injection_scanner import PromptInjectionScanner, InjectionScanResult
from core.permission_gate import PermissionGate, PermissionResult, get_permission_gate
from core.permission_gate import CapabilityPolicy, Capability, CapabilityGrant, AgentPolicy
from core.permission_gate import canonical_tool_capabilities, DEFAULT_TOOL_CAPABILITIES
from core.permission_gate import DEFAULT_TOOL_CAPABILITIES as DEFAULT_TOOL_CAPS
from core.permission_modes import PermissionMode as PermissionModeEnum, PermissionGate as PermissionGateNew
from core.tts_engine import synthesize, get_backend as get_tts_backend, get_voice as get_tts_voice
from core.traces import Tracer, get_tracer, span, trace
from core.telemetry import Telemetry, get_telemetry, increment, set_gauge, observe, timer
from core.scheduler import Scheduler, get_scheduler, scheduler
from core.traces import Span
from core.telemetry import Histogram, Counter, Gauge

__all__ = [
    # TTS
    "synthesize",
    "get_backend",
    "get_voice",
    # Traces
    "Span",
    "Tracer",
    "get_tracer",
    "span",
    "trace",
    # Telemetry
    "Telemetry",
    "get_telemetry",
    "increment",
    "set_gauge",
    "observe",
    "timer",
    "Histogram",
    "Counter",
    "Gauge",
    # Scheduler
    "Scheduler",
    "get_scheduler",
    "scheduler",
    # Config
    "get_config",
    # Credentials
    "TOOL_CREDENTIALS",
    "OPTIONAL_TOOL_CREDENTIALS",
    "is_credential_optional",
    "get_required_credentials",
    "load_credentials",
    "save_credential",
    "delete_credential",
    "get_credential_status",
    "inject_credentials",
    "get_tool_credential",
    "save_credential as save_credential_func",
    # Events
    "EventBus",
    "EventType",
    "Event",
    "get_event_bus",
    # Guardrails
    "GuardrailsEngine",
    "RedactionMode",
    "SecurityBlockError",
    "SecretScanner",
    "PIIScanner",
    "ScanResult",
    "ScanFinding",
    # Prompt injection
    "PromptInjectionScanner",
    "InjectionScanResult",
    # Permission gate
    "PermissionGate",
    "PermissionResult",
    "get_permission_gate",
    "CapabilityPolicy",
    "Capability",
    "CapabilityGrant",
    "AgentPolicy",
    "canonical_tool_capabilities",
    "DEFAULT_TOOL_CAPABILITIES",
    "DEFAULT_TOOL_CAPS",
    # Permission modes
    "PermissionModeEnum",
    "PermissionGate as PermissionGateNew",
]
