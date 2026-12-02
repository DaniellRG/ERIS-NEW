"""
core/audio_notifications.py — Notificaciones de audio del sistema para ERIS.

Modelo: Gentleman-Programming/gentle-shell (audio notifications).

Proporciona notificaciones de audio para eventos del sistema:
- Éxito de tarea completada
- Error en ejecución
- Atención requerida (necesita intervención humana)
- Mensaje recibido
- Tarea completada

Requiere archivos de audio WAV/OGG/FLAC en config/audio/ o usa sonidos
sintéticos integrados si no hay archivos disponibles.

Uso típico:
    from core.audio_notifications import AudioNotifier
    notifier = AudioNotifier()
    notifier.notify("task_completed", "Tarea completada exitosamente")
    notifier.notify("error", "Error al ejecutar herramienta", level="error")
"""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional


class AudioNotifier:
    """
    Notificador de audio para eventos del sistema.

    Reproduce sonidos según el tipo de evento. Si no hay archivos de audio
    disponibles, usa sonidos sintéticos generados con ffmpeg o beep del sistema.

    Parámetros:
        enabled: Si las notificaciones de audio están habilitadas
        sound_dir: Directorio con archivos de audio personalizados
        enabled_by_default: Si las notificaciones están activadas por defecto
    """

    def __init__(
        self,
        enabled: bool = True,
        sound_dir: Optional[str] = None,
        enabled_by_default: bool = True,
    ) -> None:
        self.enabled = enabled
        self.enabled_by_default = enabled_by_default
        self.sound_dir = Path(sound_dir) if sound_dir else None
        self._sounds: Dict[str, Optional[str]] = {}

    def is_enabled(self) -> bool:
        """Devuelve True si las notificaciones de audio están habilitadas."""
        return self.enabled

    def enable(self) -> None:
        """Habilita las notificaciones de audio."""
        self.enabled = True

    def disable(self) -> None:
        """Deshabilita las notificaciones de audio."""
        self.enabled = False

    def notify(
        self,
        event_type: str,
        message: str = "",
        *,
        level: str = "info",
    ) -> None:
        """
        Reproduce una notificación de audio para un evento.

        Parámetros:
            event_type: Tipo de evento (task_completed, error, attention, message)
            message: Mensaje asociado (opcional, para logs)
            level: Nivel de prioridad (info, warn, error, attention)
        """
        if not self.enabled:
            return

        sound_file = self._get_sound_file(event_type)
        if sound_file:
            self._play_sound(sound_file)

    def _get_sound_file(self, event_type: str) -> Optional[str]:
        """Devuelve la ruta del archivo de audio para un tipo de evento."""
        # Primero buscar en sound_dir
        if self.sound_dir:
            for ext in (".wav", ".ogg", ".flac", ".mp3"):
                path = self.sound_dir / f"{event_type}.{ext}"
                if path.exists():
                    return str(path)

        # Sonidos sintéticos integrados (usar ffmpeg o beep del sistema)
        synthetic_sounds = {
            "task_completed": "task_completed",
            "error": "error",
            "attention": "attention",
            "message": "message",
            "start": "start",
            "complete": "complete",
        }
        return synthetic_sounds.get(event_type)

    def _play_sound(self, sound_path_or_name: str) -> None:
        """Reproduce un archivo de audio o sonido sintético."""
        import subprocess
        import time

        # Si es un archivo existente, reproducirlo directamente
        if isinstance(sound_path_or_name, str) and (
            sound_path_or_name.endswith((".wav", ".ogg", ".flac", ".mp3"))
            and __import__("os").path.exists(sound_path_or_name)
        ):
            try:
                subprocess.run(
                    ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", sound_path_or_name],
                    capture_output=True,
                    timeout=10,
                )
                return
            except Exception:
                pass

        # Si es un sonido sintético, generar un tono simple
        sound_name = sound_path_or_name
        try:
            self._play_synthetic_sound(sound_name)
        except Exception:
            pass

    def _play_synthetic_sound(self, sound_name: str) -> None:
        """Reproduce un sonido sintético generado con ffmpeg."""
        import subprocess

        # Frecuencias para diferentes tipos de sonido
        frequencies = {
            "task_completed": 880,  # La5 - nota agradable
            "error": 220,  # La3 - nota grave
            "attention": 440,  # La4 - nota media
            "message": 660,  # Mi5 - nota media-alta
            "start": 523,  # Do5 - nota media
            "complete": 784,  # Sol5 - nota alta
        }

        freq = frequencies.get(sound_name, 440)
        duration = 0.3  # segundos

        try:
            import subprocess

            # Generar tono con ffmpeg
            cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={freq}:duration={duration}",
                "-f",
                "wav",
                "-",
            ]
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=10,
            )
            if result.returncode == 0:
                # Reproducir el audio generado
                subprocess.run(
                    ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-"],
                    input=result.stdout,
                    capture_output=True,
                    timeout=10,
                )
        except Exception:
            pass

    def get_available_sounds(self) -> dict:
        """Devuelve los sonidos disponibles."""
        return {
            "task_completed": "Tarea completada",
            "error": "Error",
            "attention": "Atención requerida",
            "message": "Mensaje recibido",
            "start": "Inicio",
            "complete": "Completado",
        }


__all__ = ["AudioNotifier"]
