"""
core/security — Módulos de seguridad para ERIS.

Proporciona taint tracking, rate limiting, protección SSRF y firma Ed25519.
"""

from core.security.rate_limiter import RateLimiter, RateLimitConfig, TokenBucket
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
from core.security.taint import (
    TaintLabel,
    TaintSet,
    SINK_POLICY,
    auto_detect_taint,
    check_taint,
    declassify,
    propagate_taint,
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
]
