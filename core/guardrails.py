"""
core/guardrails.py — Guardrails de inferencia para ERIS.

Modelo: OpenJarvis security/guardrails.py. Envuelve el motor de inferencia
con escaneo de seguridad en input y output:

  * Prompt injection (core.prompt_injection_scanner)
  * SecretScanner (claves API, tokens, passwords en texto)
  * PIIScanner (datos personales: emails, teléfonos, DNI, tarjetas)

Modos de acción sobre hallazgos:
  * WARN   → publica evento de seguridad, deja el texto intacto
  * REDACT → publica evento, oculta el contenido sensible
  * BLOCK  → rechaza la operación, lanza SecurityBlockError

Uso típico en ERIS:
    from core.guardrails import GuardrailsEngine, SecurityBlockError, RedactionMode
    guardrails = GuardrailsEngine(engine=mi_motor, mode=RedactionMode.REDACT)
    respuesta = guardrails.generate(messages, model="qwen3:8b", ...)
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Sequence

from core.platform import safe_print
from core.prompt_injection_scanner import (
    InjectionFinding,
    InjectionScanResult,
    get_injection_scanner,
)

logger = logging.getLogger(__name__)


class RedactionMode(str, Enum):
    """Acción que toman los guardrails ante un hallazgo de seguridad."""

    WARN = "warn"
    REDACT = "redact"
    BLOCK = "block"


@dataclass(slots=True)
class ScanFinding:
    """Hallazgo genérico de seguridad (inyección, secreto, PII)."""

    pattern_name: str
    matched_text: str
    threat_level: str  # low | medium | high | critical
    start: int
    end: int
    description: str


@dataclass(slots=True)
class ScanResult:
    """Resultado agregado de escanear texto con múltiples scanners."""

    is_clean: bool
    findings: list[ScanFinding] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return self.is_clean


class SecurityBlockError(Exception):
    """Se lanza cuando el modo es BLOCK y se detectan hallazgos."""


# ── SecretScanner ──────────────────────────────────────────────────────────

_SECRET_PATTERNS: list[tuple[re.Pattern, str, str, str]] = [
    (
        re.compile(r"(?i)(?:sk|pk|api[_-]?key|token|secret|password|pwd)\s*[:=]\s*['\"]?([A-Za-z0-9_\-]{16,})['\"]?", re.IGNORECASE),
        "api_key_or_token",
        "high",
        "Posible clave API, token o contraseña expuesta",
    ),
    (
        re.compile(r"(?i)\bsk[-_][A-Za-z0-9]{20,}\b"),
        "openai_style_key",
        "high",
        "Clave estilo OpenAI (sk-...) o ElevenLabs (sk_...)",
    ),
    (
        re.compile(r"(?i)\b[A-Za-z0-9]{32,}\b"),
        "long_hex_or_base64",
        "medium",
        "Cadena larga tipo hash o base64 (posible secreto)",
    ),
    (
        re.compile(r"(?i)(?:bearer|authorization)\s+[A-Za-z0-9_\-=\.+/]{20,}", re.IGNORECASE),
        "bearer_token",
        "high",
        "Token Bearer o Authorization expuesto",
    ),
]


class SecretScanner:
    """Detecta claves API, tokens y secretos expuestos en texto."""

    def __init__(self) -> None:
        self._patterns = _SECRET_PATTERNS

    def scan(self, text: str) -> ScanResult:
        findings: list[ScanFinding] = []
        safe_text = text or ""
        for regex, name, level, desc in self._patterns:
            for m in regex.finditer(safe_text):
                findings.append(
                    ScanFinding(
                        pattern_name=name,
                        matched_text=m.group(0)[:100],
                        threat_level=level,
                        start=m.start(),
                        end=m.end(),
                        description=desc,
                    )
                )
        return ScanResult(is_clean=not findings, findings=findings)

    def redact(self, text: str) -> str:
        result = text
        for regex, _, _, _ in self._patterns:
            result = regex.sub("[SECRET_REDACTADO]", result)
        return result


# ── PIIScanner ─────────────────────────────────────────────────────────────

_PII_PATTERNS: list[tuple[re.Pattern, str, str, str]] = [
    (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "email",
        "medium",
        "Dirección de correo electrónico",
    ),
    (
        re.compile(r"\b\d{3}[-.\s]?\d{3}[-.\s]?\d{4}\b"),
        "phone",
        "medium",
        "Número de teléfono",
    ),
    (
        re.compile(r"\b\d{7,8}[-]?\d\b"),  # DNI argentino simplificado
        "dni",
        "high",
        "Documento de identidad (DNI)",
    ),
    (
        re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
        "credit_card",
        "high",
        "Número de tarjeta de crédito",
    ),
]


class PIIScanner:
    """Detecta datos de identificación personal (PII) en texto."""

    def __init__(self) -> None:
        self._patterns = _PII_PATTERNS

    def scan(self, text: str) -> ScanResult:
        findings: list[ScanFinding] = []
        safe_text = text or ""
        for regex, name, level, desc in self._patterns:
            for m in regex.finditer(safe_text):
                findings.append(
                    ScanFinding(
                        pattern_name=name,
                        matched_text=m.group(0)[:100],
                        threat_level=level,
                        start=m.start(),
                        end=m.end(),
                        description=desc,
                    )
                )
        return ScanResult(is_clean=not findings, findings=findings)

    def redact(self, text: str) -> str:
        result = text
        for regex, _, _, _ in self._patterns:
            result = regex.sub("[PII_REDACTADO]", result)
        return result


# ── GuardrailsEngine ───────────────────────────────────────────────────────


class GuardrailsEngine:
    """
    Envuelve un motor de inferencia con escaneo de seguridad.

    No está registrado en ningún registry — se instancia dinámicamente para
    envolver cualquier motor en tiempo de ejecución.

    Parámetros:
        engine:       Motor de inferencia envuelto (debe tener generate/stream).
        scanners:     Lista de scanners a ejecutar. Por defecto: SecretScanner +
                      PIIScanner + PromptInjectionScanner.
        mode:         Acción ante hallazgos: WARN, REDACT o BLOCK.
        scan_input:   Si escanear mensajes de entrada.
        scan_output:  Si escanear contenido de salida.
        bus:          Optional event bus para publicar eventos de seguridad.
    """

    def __init__(
        self,
        engine: Any,
        *,
        scanners: Optional[list] = None,
        mode: RedactionMode = RedactionMode.WARN,
        scan_input: bool = True,
        scan_output: bool = True,
        bus: Optional[Any] = None,
    ) -> None:
        self._engine = engine
        self._scanners: list = scanners if scanners is not None else [
            SecretScanner(),
            PIIScanner(),
            get_injection_scanner(),
        ]
        self._mode = mode
        self._scan_input = scan_input
        self._scan_output = scan_output
        self._bus = bus

    # -- properties --------------------------------------------------------

    @property
    def engine_id(self) -> str:
        return getattr(self._engine, "engine_id", "wrapped")

    # -- scanning helpers --------------------------------------------------

    def _scan_text(self, text: str) -> ScanResult:
        """Ejecuta todos los scanners sobre *text* y fusiona hallazgos."""
        merged = ScanResult(is_clean=True)
        for scanner in self._scanners:
            result = scanner.scan(text)
            merged.findings.extend(result.findings)
            if not result.clean:
                merged.is_clean = False
        return merged

    def _redact_text(self, text: str) -> str:
        """Aplica redact() de todos los scanners sobre *text*."""
        result = text
        for scanner in self._scanners:
            redactor = getattr(scanner, "redact", None)
            if redactor:
                try:
                    result = redactor(result)
                except Exception:
                    logger.warning("Scanner %s falló al redactar", type(scanner).__name__)
        return result

    def _finding_dicts(self, result: ScanResult) -> list[dict]:
        return [
            {
                "pattern": f.pattern_name,
                "threat": f.threat_level,
                "matched": f.matched_text,
                "description": f.description,
            }
            for f in result.findings
        ]

    def _handle_findings(
        self,
        text: str,
        result: ScanResult,
        direction: str,
    ) -> str:
        """Aplica el modo configurado a los hallazgos.

        Devuelve el texto (posiblemente redactado) o lanza SecurityBlockError
        si el modo es BLOCK.
        """
        findings = self._finding_dicts(result)

        if self._bus:
            try:
                self._bus.publish(
                    "security_alert",
                    {
                        "direction": direction,
                        "findings": findings,
                        "mode": self._mode.value,
                    },
                )
            except Exception:
                logger.warning("Event bus no disponible para publicar seguridad")

        if self._mode == RedactionMode.WARN:
            safe_print(f"[GUARDRAILS] WARN {direction}: {len(findings)} hallazgo(s)")
            return text

        if self._mode == RedactionMode.REDACT:
            safe_print(f"[GUARDRAILS] REDACT {direction}: {len(findings)} hallazgo(s)")
            return self._redact_text(text)

        # BLOCK
        safe_print(f"[GUARDRAILS] BLOCK {direction}: {len(findings)} hallazgo(s)")
        raise SecurityBlockError(
            f"Security scan blocked {direction}: {len(findings)} finding(s) detected"
        )

    def _prepare_messages(
        self, messages: Sequence[Any]
    ) -> Sequence[Any]:
        """Aplica la política de entrada sin mutar los mensajes del llamante."""
        if not self._scan_input:
            return messages

        processed = list(messages)
        for i, msg in enumerate(processed):
            content = getattr(msg, "content", None) or msg.get("content") if isinstance(msg, dict) else None
            if content:
                result = self._scan_text(content)
                if not result.clean:
                    new_content = self._handle_findings(content, result, "input")
                    if isinstance(msg, dict):
                        processed[i] = {**msg, "content": new_content}
                    else:
                        try:
                            msg.content = new_content
                        except AttributeError:
                            processed[i] = type(msg)(content=new_content)
        return processed

    # -- InferenceEngine interface ----------------------------------------

    def generate(
        self,
        messages: Sequence[Any],
        *,
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Escanea input, llama al motor envuelto, escanea output."""
        messages = self._prepare_messages(messages)

        response = self._engine.generate(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )

        if self._scan_output:
            content = response.get("content", "") if isinstance(response, dict) else ""
            if content:
                result = self._scan_text(content)
                if not result.clean:
                    if isinstance(response, dict):
                        response["content"] = self._handle_findings(
                            content, result, "output"
                        )
        return response

    async def stream(
        self,
        messages: Sequence[Any],
        *,
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        """Escanea input antes de emitir tokens; escanea output post-hoc."""
        messages = self._prepare_messages(messages)
        accumulated: list[str] = []
        async for token in self._engine.stream(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        ):
            accumulated.append(token)
            yield token

        if self._scan_output:
            full_output = "".join(accumulated)
            if full_output:
                result = self._scan_text(full_output)
                if not result.clean and self._bus:
                    try:
                        self._bus.publish(
                            "security_alert",
                            {
                                "direction": "output",
                                "findings": self._finding_dicts(result),
                                "mode": "stream_post_hoc",
                            },
                        )
                    except Exception:
                        pass

    def list_models(self) -> list[str]:
        return getattr(self._engine, "list_models", lambda: [])()

    def health(self) -> bool:
        return bool(getattr(self._engine, "health", lambda: False)())

    def close(self) -> None:
        closer = getattr(self._engine, "close", None)
        if closer:
            try:
                closer()
            except Exception:
                pass


__all__ = [
    "RedactionMode",
    "ScanFinding",
    "ScanResult",
    "SecurityBlockError",
    "SecretScanner",
    "PIIScanner",
    "GuardrailsEngine",
]
