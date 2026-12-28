"""
core/security/data_boundary_audit.py — Auditoría de límites de datos para ERIS.

Modelo: OpenJarvis security/data_boundary_audit.py. Analiza la configuración
y el entorno para detectar posibles fugas de datos hacia servicios en la nube,
endpoints externos y canales de mensajería.

Uso típico:
    from core.security.data_boundary_audit import build_data_boundary_report
    reporte = build_data_boundary_report(config, root_path)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional
from pathlib import Path


@dataclass(slots=True)
class DataBoundaryFinding:
    """Un hallazgo de auditoría de límites de datos."""

    id: str
    status: str  # "fail", "warn", "info"
    title: str
    potential_data_path: str
    evidence: str
    recommendation: str
    location: str = ""
    absolute_location: str = ""


@dataclass(slots=True)
class DataBoundaryReport:
    """Informe de auditoría de límites de datos."""

    verdict: str
    root: str
    config_loaded: bool
    findings: List[DataBoundaryFinding] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        """Cuenta hallazgos por estado."""
        counts = {"fail": 0, "warn": 0, "info": 0}
        for finding in self.findings:
            counts[finding.status] += 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        """Serializa el informe a un diccionario."""
        return {
            "verdict": self.verdict,
            "root": self.root,
            "config_loaded": self.config_loaded,
            "summary": self.summary(),
            "findings": [
                {
                    "id": f.id,
                    "status": f.status,
                    "title": f.title,
                    "potential_data_path": f.potential_data_path,
                    "evidence": f.evidence,
                    "recommendation": f.recommendation,
                    "location": f.location,
                    "absolute_location": f.absolute_location,
                }
                for f in self.findings
            ],
        }


def build_data_boundary_report(
    config: Any = None,
    root: Optional[str] = None,
) -> DataBoundaryReport:
    """Construye un informe de límites de datos para ERIS.

    Analiza la configuración y el entorno para detectar posibles fugas
    de datos hacia servicios en la nube, endpoints externos y canales
    de mensajería.

    Parámetros:
        config: Objeto de configuración de Eris (o None)
        root: Ruta raíz del proyecto (o None)

    Devuelve:
        DataBoundaryReport con los hallazgos y veredicto general.
    """
    import os

    findings: List[DataBoundaryFinding] = []
    root_path = Path(root) if root else Path.cwd()

    # Verificar configuración
    if config is None:
        findings.append(
            DataBoundaryFinding(
                id="config-not-loaded",
                status="info",
                title="Configuración no cargada",
                potential_data_path="config -> límites de datos",
                evidence="config es None",
                recommendation="Cargue la configuración antes de ejecutar la auditoría",
            )
        )
    else:
        # Verificar proveedor de IA en la nube
        provider = getattr(config, "tts_backend", None) or getattr(
            config, "llm_backend", None
        )
        if provider in ("edge", "gemini", "elevenlabs"):
            findings.append(
                DataBoundaryFinding(
                    id="cloud-provider",
                    status="warn",
                    title="Proveedor de IA en la nube configurado",
                    potential_data_path="prompt, contexto de memoria -> proveedor en la nube",
                    evidence=f"backend = {provider}",
                    recommendation=(
                        "Revise qué contexto se envía antes de usar proveedores en la nube. "
                        "Use backends locales (kokoro, ollama) para operación sin cloud."
                    ),
                )
            )

        # Verificar servidores expuestos
        for port, service in [
            (8765, "mobile_server"),
            (8080, "api_server"),
            (8888, "web_dashboard"),
            (8766, "websocket"),
        ]:
            bind_host = getattr(config, "bind_host", "127.0.0.1")
            if bind_host not in ("127.0.0.1", "localhost"):
                findings.append(
                    DataBoundaryFinding(
                        id=f"server-bind-{port}",
                        status="warn",
                        title=f"Servidor {service} expuesto en {bind_host}",
                        potential_data_path=f"tráfico de {service} -> {bind_host}",
                        evidence=f"{service} bindado en {bind_host}:{port}",
                        recommendation=(
                            f"Configure {service} para bind en 127.0.0.1 solo "
                            "salvo que necesite acceso externo explícito."
                        ),
                    )
                )

    # Verificar archivos de credenciales
    credential_files = [
        "config/api_keys.json",
        ".env",
        "memory/*.json",
        "data/*.json",
    ]
    for cred_file in credential_files:
        cred_path = root_path / cred_file
        if cred_path.exists():
            findings.append(
                DataBoundaryFinding(
                    id=f"credential-file-{cred_file.replace('/', '_').replace('.', '_')}",
                    status="info",
                    title=f"Archivo de credenciales encontrado: {cred_file}",
                    potential_data_path="credenciales -> archivo local",
                    evidence=f"archivo existe: {cred_file}",
                    recommendation=(
                        "Revise permisos de archivo y asegúrese de que no esté en git. "
                        "Use variables de entorno para credenciales sensibles."
                    ),
                    location=cred_file,
                    absolute_location=str(cred_path.resolve()),
                )
            )

    # Determinar veredicto general
    has_fail = any(f.status == "fail" for f in findings)
    has_warn = any(f.status == "warn" for f in findings)

    if has_fail:
        verdict = "fail"
    elif has_warn:
        verdict = "warn"
    else:
        verdict = "pass"

    return DataBoundaryReport(
        verdict=verdict,
        root=str(root_path),
        config_loaded=config is not None,
        findings=findings,
    )


__all__ = ["DataBoundaryFinding", "DataBoundaryReport", "build_data_boundary_report"]
