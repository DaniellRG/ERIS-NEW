"""
core/security/rate_limiter.py — Limitador de velocidad (rate limiter) para ERIS.

Modelo: OpenJarvis security/rate_limiter.py. Implementa un algoritmo de
cubo de tokens (token bucket) thread-safe para throttling por agente y
herramienta, evitando el abuso de APIs y recursos.

Uso típico:
    from core.security.rate_limiter import RateLimiter, RateLimitConfig

    limiter = RateLimiter(config=RateLimitConfig(requests_per_minute=60, burst_size=10))
    allowed, wait = limiter.check("agente1:web_search")
    if not allowed:
        print(f"Rate limitado, esperar {wait:.1f}s")
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass(slots=True)
class RateLimitConfig:
    """Configuración de rate limiting."""

    requests_per_minute: int = 60
    burst_size: int = 10  # máximo de tokens en el cubo
    enabled: bool = True


class TokenBucket:
    """Cubo de tokens thread-safe para rate limiting."""

    def __init__(self, rate: float, capacity: int) -> None:
        self._rate = rate  # tokens por segundo
        self._capacity = capacity
        self._tokens = float(capacity)
        self._last_refill = time.monotonic()
        self._lock = threading.Lock()

    def consume(self, tokens: int = 1) -> Tuple[bool, float]:
        """
        Intenta consumir tokens.

        Devuelve (permitido, segundos_de_espera).
        """
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_refill
            self._tokens = min(
                self._capacity,
                self._tokens + elapsed * self._rate,
            )
            self._last_refill = now

            if self._tokens >= tokens:
                self._tokens -= tokens
                return True, 0.0
            else:
                wait = (
                    (tokens - self._tokens) / self._rate
                    if self._rate > 0
                    else float("inf")
                )
                return False, wait

    @property
    def available(self) -> float:
        """Tokens disponibles actuales (aproximado)."""
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_refill
            return min(self._capacity, self._tokens + elapsed * self._rate)


class RateLimiter:
    """
    Limitador de velocidad con cubos de tokens por clave.

    Las claves suelen ser "agent_id:tool_name" o solo "agent_id".
    """

    def __init__(self, config: Optional[RateLimitConfig] = None) -> None:
        self._config = config or RateLimitConfig()
        self._buckets: Dict[str, TokenBucket] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> Tuple[bool, float]:
        """
        Verifica si una solicitud está permitida para *key*.

        Devuelve (permitido, segundos_de_espera).
        """
        if not self._config.enabled:
            return True, 0.0
        return self._get_bucket(key).consume()

    def _get_bucket(self, key: str) -> TokenBucket:
        """Obtiene o crea un cubo para la clave dada."""
        with self._lock:
            if key not in self._buckets:
                rate = self._config.requests_per_minute / 60.0
                self._buckets[key] = TokenBucket(
                    rate=rate,
                    capacity=self._config.burst_size,
                )
            return self._buckets[key]

    def reset(self, key: Optional[str] = None) -> None:
        """Reinicia el estado de rate limit para una clave o todas."""
        with self._lock:
            if key is not None:
                self._buckets.pop(key, None)
            else:
                self._buckets.clear()

    @property
    def config(self) -> RateLimitConfig:
        return self._config

    @property
    def active_buckets(self) -> int:
        """Número de cubos activos (útil para monitoreo)."""
        with self._lock:
            return len(self._buckets)


__all__ = [
    "RateLimitConfig",
    "TokenBucket",
    "RateLimiter",
]
