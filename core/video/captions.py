"""
core/video/captions.py — Generación de subtítulos para ERIS.

Modelo: OpenJarvis/OpenJarvis (SupoClip, AutoClip, ShortsFlow).

Proporciona funcionalidades para:
- Transcribir audio a texto con marcas de tiempo usando Whisper
- Generar archivos de subtítulos en formato SRT
- Aplicar subtítulos a videos usando ffmpeg
- Soporte para diferentes idiomas
- Estilos de subtítulos personalizables

Uso típico:
    from core.video.captions import VideoCaptions, SubtitleSegment
    captions = VideoCaptions()
    segments = captions.transcribe("audio.wav")
    captions.save_srt(segments, "subtitles.srt")
    captions.apply_to_video("video.mp4", "subtitles.srt", "output.mp4")
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class SubtitleSegment:
    """Un segmento de subtítulo con marca de tiempo."""

    start: float  # Tiempo de inicio en segundos
    end: float  # Tiempo de fin en segundos
    text: str  # Texto del subtítulo
    index: int = 0  # Número de orden del subtítulo
    confidence: float = 1.0  # Confianza de la transcripción (0.0 a 1.0)


class VideoCaptions:
    """
    Generador de subtítulos para videos.

    Permite transcribir audio a texto, generar archivos SRT y aplicar
    subtítulos a videos usando ffmpeg.

    Parámetros:
        model_size: Tamaño del modelo Whisper (tiny, base, small, medium, large)
        language: Idioma para la transcripción (ej. "es", "en", "auto")
        device: Dispositivo para procesamiento ("cpu", "cuda", "auto")
    """

    def __init__(
        self,
        model_size: str = "base",
        language: Optional[str] = None,
        device: str = "cpu",
    ) -> None:
        self.model_size = model_size
        self.language = language
        self.device = device
        self._whisper_model = None
        self._whisper_available = self._check_whisper_available()

    def _check_whisper_available(self) -> bool:
        """Verifica si whisper está disponible."""
        try:
            import whisper  # noqa: F401
            return True
        except ImportError:
            return False

    def transcribe(
        self,
        audio_file: str,
        language: Optional[str] = None,
        word_timestamps: bool = True,
    ) -> List[SubtitleSegment]:
        """
        Transcribe un archivo de audio a texto con marcas de tiempo.

        Parámetros:
            audio_file: Ruta del archivo de audio
            language: Idioma del audio (ej. "es", "en", None para detectar automáticamente)
            word_timestamps: Si incluir marcas de tiempo por palabra

        Devuelve:
            Lista de SubtitleSegment con los segmentos transcritos
        """
        if not os.path.exists(audio_file):
            raise FileNotFoundError(f"Archivo de audio no encontrado: {audio_file}")

        if not self._whisper_available:
            # Si whisper no está disponible, devolver un segmento vacío
            # o intentar usar un servicio externo
            return [
                SubtitleSegment(
                    start=0.0,
                    end=5.0,
                    text="[Subtítulos no disponibles - instale whisper]",
                    index=0,
                )
            ]

        try:
            import whisper

            model = whisper.load_model(self.model_size)
            result = model.transcribe(
                audio_file,
                language=language or self.language,
                word_timestamps=word_timestamps,
                verbose=False,
            )

            segments = []
            for i, segment in enumerate(result.get("segments", [])):
                segments.append(
                    SubtitleSegment(
                        start=float(segment.get("start", 0)),
                        end=float(segment.get("end", 0)),
                        text=segment.get("text", "").strip(),
                        index=i,
                        confidence=float(segment.get("avg_logprob", 0.0)),
                    )
                )

            return segments

        except Exception as e:
            print(f"[TTS] ⚠️ Error en transcripción: {e}")
            return []

    def save_srt(
        self,
        segments: List[SubtitleSegment],
        output_file: str,
    ) -> str:
        """
        Guarda los subtítulos en formato SRT.

        Parámetros:
            segments: Lista de SubtitleSegment
            output_file: Ruta del archivo SRT de salida

        Devuelve:
            La ruta del archivo SRT generado
        """
        with open(output_file, "w", encoding="utf-8") as f:
            for i, segment in enumerate(segments, 1):
                start_time = self._format_timestamp(segment.start)
                end_time = self._format_timestamp(segment.end)
                text = segment.text.replace("\n", " ")

                f.write(f"{i}\n")
                f.write(f"{start_time} --> {end_time}\n")
                f.write(f"{text}\n\n")

        return output_file

    def apply_to_video(
        self,
        input_video: str,
        subtitles_file: str,
        output_file: str,
        font_name: str = "Arial",
        font_size: int = 24,
        font_color: str = "white",
        outline_color: str = "black",
        outline_width: int = 2,
        position: str = "bottom",
        margin_v: int = 50,
    ) -> str:
        """
        Aplica subtítulos a un video usando ffmpeg.

        Parámetros:
            input_video: Ruta del video de entrada
            subtitles_file: Ruta del archivo SRT con subtítulos
            output_file: Ruta del video de salida con subtítulos
            font_name: Fuente para los subtítulos
            font_size: Tamaño de fuente
            font_color: Color de la fuente (color name o hexadecimal)
            outline_color: Color del contorno
            outline_width: Ancho del contorno en píxeles
            position: Posición de los subtítulos ("bottom", "top", "center")
            margin_v: Margen vertical en píxeles

        Devuelve:
            La ruta del video con subtítulos aplicados
        """
        if not os.path.exists(input_video):
            raise FileNotFoundError(f"Video no encontrado: {input_video}")

        if not os.path.exists(subtitles_file):
            raise FileNotFoundError(f"Archivo de subtítulos no encontrado: {subtitles_file}")

        # Escapar rutas para ffmpeg
        subtitles_escaped = subtitles_file.replace("\\", "/").replace(":", "\\:")

        # Construir filtro de subtítulos
        subtitles_filter = (
            f"subtitles='{subtitles_escaped}':"
            f"fontsdir='./':"
            f"fontname={font_name}:"
            f"fontsize={font_size}:"
            f"fontcolor={font_color}:"
            f"outline_color={outline_color}:"
            f"outline_width={outline_width}:"
            f"alignment={self._position_to_alignment(position)}:"
            f"margin_v={margin_v}"
        )

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            input_video,
            "-vf",
            subtitles_filter,
            "-c:a",
            "copy",
            "-c:v",
            "libx264",
            "-crf",
            "23",
            "-preset",
            "medium",
            output_file,
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            raise RuntimeError(
                f"Error al aplicar subtítulos: {result.stderr}"
            )

        return output_file

    def _format_timestamp(self, seconds: float) -> str:
        """Convierte segundos a formato de tiempo SRT (HH:MM:SS,mmm)."""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        seconds_remainder = seconds % 60
        seconds_int = int(seconds_remainder)
        milliseconds = int((seconds_remainder - seconds_int) * 1000)
        return f"{hours:02d}:{minutes:02d}:{seconds_int:02d},{milliseconds:03d}"

    def _position_to_alignment(self, position: str) -> int:
        """Convierte una posición de texto a valor de alineación de ffmpeg."""
        position_map = {
            "top": 8,      # Top center
            "bottom": 2,   # Bottom center
            "center": 5,   # Center
            "top_left": 7,  # Top left
            "top_right": 9,  # Top right
            "bottom_left": 1,  # Bottom left
            "bottom_right": 3,  # Bottom right
        }
        return position_map.get(position.lower(), 2)

    def is_available(self) -> bool:
        """Devuelve True si whisper está disponible."""
        return self._whisper_available


__all__ = ["VideoCaptions", "SubtitleSegment"]
