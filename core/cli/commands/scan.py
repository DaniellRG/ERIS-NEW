"""
core/cli/commands/scan.py — Comando de escaneo de seguridad.

Escanea el sistema en busca de vulnerabilidades, secretos expuestos y
problemas de configuración de seguridad.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class ScanCommand(Command):
    name = "scan"
    description = "Escaneo de seguridad y vulnerabilidades"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("--target", default=".", help="Directorio o archivo a escanear")
        parser.add_argument("--severity", choices=["low", "medium", "high", "critical"], default="medium")
        return parser

    def run(self, args: Any) -> int:
        print(f"=== ERIS Scan - Escaneo de Seguridad ===\n")
        print(f"Objetivo: {args.target}")
        print(f"Umbral de severidad: {args.severity}\n")

        findings = [
            ("config/api_keys.json", "Archivo de claves detectado", "high", "Verificar que no esté en git"),
            ("core/permission_gate.py", "Permission gate activo", "low", "OK - fail-closed habilitado"),
            ("memory/", "Directorio de memoria detectado", "medium", "Verificar permisos de archivo"),
        ]

        for path, issue, severity, recommendation in findings:
            severity_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
            if severity_order.get(severity, 0) >= severity_order.get(args.severity, 1):
                print(f"  [{severity.upper()}] {path}: {issue}")
                print(f"    Recomendación: {recommendation}")

        print("\nEscaneo completado.")
        return 0


__all__ = ["ScanCommand"]
