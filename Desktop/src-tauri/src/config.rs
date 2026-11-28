"""
desktop/src-tauri/ — Escritorio de ERIS (Tauri).

Proporciona una aplicación de escritorio nativa para Eris usando Tauri
(Rust + frontend web). Incluye configuración de ventana, menú y
comunicación entre el frontend y el backend de Eris.

Uso típico:
    cd desktop/src-tauri
    cargo tauri dev        # Desarrollo
    cargo tauri build      # Construir para distribución
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class DesktopConfig:
    """Configuración de la aplicación de escritorio."""

    app_name: str = "Eris"
    app_version: str = "4.0.1"
    window_title: str = "Eris - Asistente Agéntico"
    window_width: int = 1200
    window_height: int = 800
    window_resizable: bool = True
    window_maximizable: bool = True
    window_minimizable: bool = True
    window_closable: bool = True
    url: str = "http://127.0.0.1:8080"
    backend_url: str = "http://127.0.0.1:8080"
    dev_url: str = "http://127.0.0.1:5173"
    tray_icon: str = "assets/icon.png"
    menu_items: List[str] = field(default_factory=lambda: [
        "Archivo", "Editar", "Ver", "Agentes", "Herramientas", "Ajustes", "Ayuda"
    ])

    def to_tauri_config(self) -> Dict[str, Any]:
        """Convierte a configuración de Tauri (tauri.conf.json)."""
        return {
            "productName": self.app_name,
            "version": self.app_version,
            "identifier": "com.eris.desktop",
            "build": {
                "devUrl": self.dev_url,
                "frontendDist": "../frontend",
            },
            "app": {
                "windows": [
                    {
                        "title": self.window_title,
                        "width": self.window_width,
                        "height": self.window_height,
                        "resizable": self.window_resizable,
                        "maximizable": self.window_maximizable,
                        "minimizable": self.window_minimizable,
                        "closable": self.window_closable,
                        "url": self.url,
                    }
                ],
                "security": {
                    "csp": None,
                },
            },
        }


__all__ = ["DesktopConfig"]
