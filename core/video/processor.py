"""
core/video/processor.py — Procesamiento de video con FFmpeg para ERIS.

Modelo: OpenJarvis/OpenJarvis (SupoClip, AutoClip, ShortsFlow).

Proporciona funcionalidades de bajo nivel para procesar videos:
- Extraer clips de videos largos
- Convertir entre formatos
- Redimensionar videos (incluido formato vertical 9:16)
- Obtener información de videos (duración, resolución, fps, etc.)
- Aplicar filtros básicos
- Extraer audio para transcripción

Uso típico:
    from core.video.processor import VideoProcessor
    processor = VideoProcessor()
    processor.extract_clip("video.mp4", "clip.mp4", start=10, end=30)
    info = processor.get_video_info("video.mp4")
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class VideoInfo:
    """Información de un archivo de video."""

    file_path: str
    duration: float
    width: int
    height: int
    fps: float
    codec: str
    audio_codec: Optional[str] = None
    audio_channels: Optional[int] = None
    audio_sample_rate: Optional[int] = None
    file_size: Optional[int] = None
    bit_rate: Optional[int] = None


@dataclass(slots=True)
class ProcessResult:
    """Resultado de un procesamiento de video."""

    success: bool
    input_file: str
    output_file: Optional[str]
    duration: float
    error: Optional[str] = None
    metadata: dict = field(default_factory=dict)


from dataclasses import field


class VideoProcessor:
    """
    Procesador de video basado en FFmpeg.

    Permite extraer clips, convertir formatos, redimensionar videos y
    obtener información de archivos de video.

    Parámetros:
        ffmpeg_path: Ruta al ejecutable de ffmpeg (opcional, usa el del PATH por defecto)
        ffprobe_path: Ruta al ejecutable de ffprobe (opcional, usa el del PATH por defecto)
    """

    def __init__(
        self,
        ffmpeg_path: Optional[str] = None,
        ffprobe_path: Optional[str] = None,
    ) -> None:
        self.ffmpeg_path = ffmpeg_path or "ffmpeg"
        self.ffprobe_path = ffprobe_path or "ffprobe"

    def _run_command(self, args: List[str]) -> str:
        """Ejecuta un comando y devuelve su salida estándar."""
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"Comando falló ({result.returncode}): {result.stderr}"
            )
        return result.stdout

    def get_info(self, file_path: str) -> VideoInfo:
        """
        Obtiene información de un archivo de video.

        Devuelve un objeto VideoInfo con detalles como duración, resolución,
        FPS, códecs, etc.
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Archivo no encontrado: {file_path}")

        # Obtener información general
        cmd = [
            self.ffprobe_path,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            file_path,
        ]
        output = self._run_command(cmd)
        data = json.loads(output)

        # Extraer información del stream de video
        video_stream = None
        audio_stream = None
        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video" and video_stream is None:
                video_stream = stream
            elif stream.get("codec_type") == "audio" and audio_stream is None:
                audio_stream = stream

        format_info = data.get("format", {})

        return VideoInfo(
            file_path=file_path,
            duration=float(format_info.get("duration", 0)),
            width=int(video_stream.get("width", 0)) if video_stream else 0,
            height=int(video_stream.get("height", 0)) if video_stream else 0,
            fps=float(video_stream.get("r_frame_rate", "0/1").split("/")[0]) / max(
                1, int(video_stream.get("r_frame_rate", "0/1").split("/")[1])
            )
            if video_stream
            else 0.0,
            codec=video_stream.get("codec_name", "unknown") if video_stream else "unknown",
            audio_codec=audio_stream.get("codec_name") if audio_stream else None,
            audio_channels=audio_stream.get("channels") if audio_stream else None,
            audio_sample_rate=int(audio_stream.get("sample_rate", 0)) if audio_stream else None,
            file_size=int(format_info.get("size", 0)) if format_info.get("size") else None,
            bit_rate=int(format_info.get("bit_rate", 0)) if format_info.get("bit_rate") else None,
        )

    def extract_clip(
        self,
        input_file: str,
        output_file: str,
        start_time: float,
        end_time: float,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ) -> str:
        """
        Extrae un clip de un video.

        Parámetros:
            input_file: Ruta del video de entrada
            output_file: Ruta del archivo de salida
            start_time: Tiempo de inicio en segundos
            end_time: Tiempo de final en segundos
            width: Ancho de salida (opcional, para redimensionar)
            height: Alto de salida (opcional, para redimensionar)

        Devuelve:
            La ruta del archivo de salida
        """
        if not os.path.exists(input_file):
            raise FileNotFoundError(f"Archivo no encontrado: {input_file}")

        duration = end_time - start_time
        if duration <= 0:
            raise ValueError("end_time debe ser mayor que start_time")

        # Construir comando ffmpeg
        cmd = [self.ffmpeg_path, "-y", "-i", input_file]

        # Agregar opciones de inicio y duración
        cmd.extend(["-ss", str(start_time), "-t", str(duration)])

        # Agregar filtros de video si se especifican dimensiones
        vf_filters = []
        if width and height:
            vf_filters.append(f"scale={width}:{height}")
        if vf_filters:
            cmd.extend(["-vf", ",".join(vf_filters)])

        # Agregar opciones de codificación
        cmd.extend(["-c:v", "libx264", "-preset", "fast", "-crf", "23"])
        cmd.extend(["-c:a", "aac", "-b:a", "128k"])
        cmd.extend(["-movflags", "+faststart"])
        cmd.extend([output_file])

        # Ejecutar comando
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            raise RuntimeError(
                f"Error al extraer clip: {result.stderr}"
            )

        return output_file

    def convert(
        self,
        input_file: str,
        output_file: str,
        format: str = "mp4",
        quality: str = "medium",
    ) -> str:
        """
        Convierte un video a otro formato.

        Parámetros:
            input_file: Ruta del archivo de entrada
            output_file: Ruta del archivo de salida
            format: Formato de salida (mp4, mov, avi, webm, etc.)
            quality: Calidad de salida (low, medium, high, ultra)

        Devuelve:
            La ruta del archivo de salida
        """
        if not os.path.exists(input_file):
            raise FileNotFoundError(f"Archivo no encontrado: {input_file}")

        # Configurar calidad
        quality_settings = {
            "low": "-crf 28",
            "medium": "-crf 23",
            "high": "-crf 18",
            "ultra": "-crf 12",
        }
        crf = quality_settings.get(quality, "23")

        cmd = [
            self.ffmpeg_path,
            "-y",
            "-i",
            input_file,
            "-c:v",
            "libx264",
            "-crf",
            crf,
            "-preset",
            "medium",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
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
                f"Error al convertir video: {result.stderr}"
            )

        return output_file

    def resize(
        self,
        input_file: str,
        output_file: str,
        width: int,
        height: int,
        maintain_aspect: bool = True,
    ) -> str:
        """
        Redimensiona un video.

        Parámetros:
            input_file: Ruta del archivo de entrada
            output_file: Ruta del archivo de salida
            width: Ancho de salida
            height: Alto de salida
            maintain_aspect: Si mantener el aspecto original (agrega barras negras)

        Devuelve:
            La ruta del archivo de salida
        """
        if not os.path.exists(input_file):
            raise FileNotFoundError(f"Archivo no encontrado: {input_file}")

        if maintain_aspect:
            # Usar escala con preservación de aspecto y relleno con negro
            vf_filter = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
        else:
            vf_filter = f"scale={width}:{height}"

        cmd = [
            self.ffmpeg_path,
            "-y",
            "-i",
            input_file,
            "-vf",
            vf_filter,
            "-c:v",
            "libx264",
            "-crf",
            "23",
            "-c:a",
            "copy",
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
                f"Error al redimensionar video: {result.stderr}"
            )

        return output_file

    def extract_audio(
        self,
        input_file: str,
        output_file: str,
        format: str = "wav",
    ) -> str:
        """
        Extrae el audio de un video.

        Parámetros:
            input_file: Ruta del archivo de video
            output_file: Ruta del archivo de audio de salida
            format: Formato de audio (wav, mp3, aac, etc.)

        Devuelve:
            La ruta del archivo de audio de salida
        """
        if not os.path.exists(input_file):
            raise FileNotFoundError(f"Archivo no encontrado: {input_file}")

        cmd = [
            self.ffmpeg_path,
            "-y",
            "-i",
            input_file,
            "-vn",
            "-acodec",
            "pcm_s16le" if format == "wav" else "libmp3lame",
            "-ar",
            "16000",
            "-ac",
            "1",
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
                f"Error al extraer audio: {result.stderr}"
            )

        return output_file

    def is_available(self) -> bool:
        """Devuelve True si ffmpeg está disponible en el sistema."""
        try:
            result = subprocess.run(
                [self.ffmpeg_path, "-version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return result.returncode == 0
        except Exception:
            return False

    def get_version(self) -> Optional[str]:
        """Devuelve la versión de ffmpeg instalada."""
        try:
            result = subprocess.run(
                [self.ffmpeg_path, "-version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                first_line = result.stdout.split("\n")[0]
                return first_line
        except Exception:
            pass
        return None


__all__ = ["VideoProcessor", "VideoInfo", "ProcessResult"]
