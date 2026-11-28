"""
core/security — Módulos de seguridad para ERIS.

Proporciona taint tracking, rate limiting, protección SSRF, firma Ed25519,
detección de inyección de prompts, guardrails, gestión de credenciales,
auditoría, guardia de límites, políticas de archivo y sandbox de subprocesos.

Modelo: OpenJarvis core/security/.
"""

from core.security.audit import AuditEvent, AuditLogger
from core.security.boundary import BoundaryGuard, SecurityBlockError
from core.security.credential_stripper import CredentialStripper
from core.security.data_boundary_audit import DataBoundaryFinding, DataBoundaryReport, build_data_boundary_report
from core.security.file_policy import DEFAULT_SENSITIVE_PATTERNS, filter_sensitive_files, is_sensitive_file
from core.security.file_utils import secure_create
from core.security.rate_limiter import RateLimiter, RateLimitConfig, TokenBucket
from core.security.scanner import BaseScanner, PIIScanner, SecretScanner
from core.security.severity_policy import SeverityPolicy
from core.security.signing import (
    KeyPair,
    generate_keypair,
    load_public_key,
    save_keypair,
    sign,
    sign_b64,
    verify,
    verify_b64,
)
from core.security.ssrf import check_ssrf, is_private_ip
from core.security.subprocess_sandbox import SandboxResult, build_safe_env, kill_process_tree, run_sandboxed
from core.security.taint import (
    TaintLabel,
    TaintSet,
    SINK_POLICY,
    auto_detect_taint,
    check_taint,
    declassify,
    propagate_taint,
)
from core.security.types import (
    RedactionMode,
    ScanFinding,
    ScanResult,
    SecurityEvent,
    SecurityEventType,
    ThreatLevel,
)

__all__ = [
    # Taint
    "TaintLabel",
    "TaintSet",
    "SINK_POLICY",
    "check_taint",
    "declassify",
    "auto_detect_taint",
    "propagate_taint",
    # Rate limiter
    "RateLimitConfig",
    "TokenBucket",
    "RateLimiter",
    # SSRF
    "check_ssrf",
    "is_private_ip",
    # Signing
    "KeyPair",
    "generate_keypair",
    "load_public_key",
    "save_keypair",
    "sign",
    "sign_b64",
    "verify",
    "verify_b64",
    # Types
    "ThreatLevel",
    "RedactionMode",
    "SecurityEventType",
    "ScanFinding",
    "ScanResult",
    "SecurityEvent",
    # Scanner
    "BaseScanner",
    "SecretScanner",
    "PIIScanner",
    # Boundary
    "BoundaryGuard",
    "SecurityBlockError",
    # Audit
    "AuditLogger",
    "AuditEvent",
    # Credential stripper
    "CredentialStripper",
    # Data boundary audit
    "DataBoundaryFinding",
    "DataBoundaryReport",
    "build_data_boundary_report",
    # File policy
    "DEFAULT_SENSITIVE_PATTERNS",
    "is_sensitive_file",
    "filter_sensitive_files",
    # File utils
    "secure_create",
    # Runtime
    "agent_security_kwargs",
    "wire_agent_security",
    "execute_secured_tool",
    "authorize_secured_operation",
    # Severity policy
    "SeverityPolicy",
    # Subprocess sandbox
    "SandboxResult",
    "build_safe_env",
    "kill_process_tree",
    "run_sandboxed",
]
