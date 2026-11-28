"""
core/video/editor.py — Motor principal de edición de video para ERIS.

Modelo: OpenJarvis/OpenJarvis (SupoClip, AutoClip, ShortsFlow).

Proporciona un motor de edición de video que permite:
- Extraer clips cortos de videos largos (como hace OpenJarvis/OpenJarvis)
- Detectar momentos clave automáticamente
- Aplicar formato vertical 9:16 para redes sociales
- Agregar subtítulos sincronizados
- Aplicar plantillas para diferentes plataformas
- Exportar videos editados

Uso típico:
    from core.video import VideoEditor
    editor = VideoEditor()
    project = editor.create_project("mi_video.mp4")
    clip = editor.extract_clip(project, start=10, end=30)
    editor.apply_captions(clip, "Hola, este es un ejemplo de subtítulo")
    editor.export(clip, "resultado.mp4")
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.video.processor import VideoProcessor
from core.video.captions import VideoCaptions
from core.video.templates import TemplateManager, VideoTemplate


@dataclass(slots=True)
class Clip:
    """Representa un clip de video editado."""

    clip_id: str
    source_file: str
    output_file: Optional[str] = None
    start_time: float = 0.0
    end_time: float = 0.0
    duration: float = 0.0
    width: int = 1080
    height: int = 1920  # Formato vertical 9:16 por defecto
    has_captions: bool = False
    has_face_tracking: bool = False
    template: Optional[str] = None
    status: str = "pending"  # pending, processing, completed, failed
    created_at: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class VideoProject:
    """Representa un proyecto de video en edición."""

    project_id: str
    name: str
    source_file: str
    clips: List[Clip] = field(default_factory=list)
    created_at: float = 0.0
    updated_at: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


class VideoEditor:
    """
    Motor principal de edición de video para ERIS.

    Permite crear proyectos, extraer clips, agregar subtítulos,
    aplicar plantillas y exportar videos editados.

    Parámetros:
        work_dir: Directorio para archivos temporales y de trabajo
        ffmpeg_path: Ruta al ejecutable de ffmpeg (opcional)
        ffprobe_path: Ruta al ejecutable de ffprobe (opcional)
    """

    def __init__(
        self,
        work_dir: Optional[str] = None,
        ffmpeg_path: Optional[str] = None,
        ffprobe_path: Optional[str] = None,
    ) -> None:
        self.work_dir = Path(work_dir) if work_dir else Path("data/video_work")
        self.work_dir.mkdir(parents=True, exist_ok=True)

        self.processor = VideoProcessor(ffmpeg_path=ffmpeg_path, ffprobe_path=ffprobe_path)
        self.captions = VideoCaptions()
        self.template_manager = TemplateManager()

        self._projects: Dict[str, VideoProject] = {}
        self._clips: Dict[str, Clip] = {}

    def create_project(self, name: str, source_file: str) -> VideoProject:
        """Crea un nuevo proyecto de video."""

        project_id = f"proj_{uuid.uuid4().hex[:12]}"
        project = VideoProject(
            project_id=project_id,
            name=name,
            source_file=source_file,
            created_at=__import__("time").time(),
            updated_at=__import__("time").time(),
        )
        self._projects[project_id] = project
        return project

    def get_project(self, project_id: str) -> Optional[VideoProject]:
        """Devuelve un proyecto por su ID."""
        return self._projects.get(project_id)

    def list_projects(self) -> List[VideoProject]:
        """Devuelve todos los proyectos creados."""
        return list(self._projects.values())

    def extract_clip(
        self,
        project: VideoProject,
        start_time: float,
        end_time: float,
        clip_name: Optional[str] = None,
        width: int = 1080,
        height: int = 1920,
        apply_captions: bool = False,
        captions_text: Optional[str] = None,
        template: Optional[str] = None,
    ) -> Clip:
        """
        Extrae un clip de un video fuente.

        Parámetros:
            project: Proyecto al que pertenece el clip
            start_time: Tiempo de inicio en segundos
            end_time: Tiempo de final en segundos
            clip_name: Nombre del clip (opcional)
            width: Ancho del video de salida (default 1080 para vertical)
            height: Alto del video de salida (default 1920 para 9:16)
            apply_captions: Si se deben agregar subtítulos
            captions_text: Texto de los subtítulos (si apply_captions es True)
            template: Nombre de la plantilla a aplicar

        Devuelve:
            Un objeto Clip con la información del clip extraído
        """
        clip_id = f"clip_{uuid.uuid4().hex[:12]}"
        clip_name = clip_name or f"Clip {len(project.clips) + 1}"

        clip = Clip(
            clip_id=clip_id,
            source_file=project.source_file,
            start_time=start_time,
            end_time=end_time,
            duration=end_time - start_time,
            width=width,
            height=height,
            template=template,
            created_at=__import__("time").time(),
        )

        # Procesar el video
        output_path = self.work_dir / f"{clip_id}.mp4"

        try:
            self.processor.extract_clip(
                input_file=project.source_file,
                output_file=str(output_path),
                start_time=start_time,
                end_time=end_time,
                width=width,
                height=height,
            )
            clip.output_file = str(output_path)
            clip.status = "completed"

            # Agregar subtítulos si se solicitó
            if apply_captions and captions_text:
                self.captions.add_captions(
                    clip=clip,
                    text=captions_text,
                    start_time=start_time,
                    end_time=end_time,
                )
                clip.has_captions = True

            # Aplicar plantilla si se especificó
            if template:
                self.template_manager.apply_template(clip, template)

            project.clips.append(clip)
            project.updated_at = __import__("time").time()

            return clip

        except Exception as e:
            clip.status = "failed"
            clip.metadata["error"] = str(e)
            raise

    def list_clips(self, project_id: Optional[str] = None) -> List[Clip]:
        """Devuelve todos los clips, opcionalmente filtrados por proyecto."""
        if project_id:
            return [c for c in self._clips.values() if c.clip_id.startswith(project_id)]
        return list(self._clips.values())

    def get_clip(self, clip_id: str) -> Optional[Clip]:
        """Devuelve un clip por su ID."""
        return self._clips.get(clip_id)

    def export_clip(
        self,
        clip: Clip,
        output_path: str,
        format: str = "mp4",
        quality: str = "high",
    ) -> str:
        """
        Exporta un clip a un archivo de video.

        Parámetros:
            clip: El clip a exportar
            output_path: Ruta del archivo de salida
            format: Formato de salida (mp4, mov, avi, etc.)
            quality: Calidad de salida (low, medium, high, ultra)

        Devuelve:
            La ruta del archivo exportado
        """
        if not clip.output_file or not os.path.exists(clip.output_file):
            raise ValueError(f"Clip {clip.clip_id} no tiene archivo de salida válido")

        output_path = str(output_path)

        # Usar el procesador para convertir/exportar
        self.processor.convert(
            input_file=clip.output_file,
            output_file=output_path,
            format=format,
            quality=quality,
        )

        return output_path

    def delete_clip(self, clip_id: str) -> bool:
        """Elimina un clip y sus archivos asociados."""
        clip = self._clips.get(clip_id)
        if not clip:
            return False

        # Eliminar archivo de salida si existe
        if clip.output_file and os.path.exists(clip.output_file):
            try:
                os.remove(clip.output_file)
            except Exception:
                pass

        # Eliminar archivos de subtítulos si existen
        if clip.has_captions:
            self.captions.delete_captions(clip_id)

        del self._clips[clip_id]
        return True

    def get_stats(self) -> dict:
        """Devuelve estadísticas del editor de video."""
        total_clips = len(self._clips)
        completed_clips = sum(1 for c in self._clips.values() if c.status == "completed")
        failed_clips = sum(1 for c in self._clips.values() if c.status == "failed")
        total_duration = sum(c.duration for c in self._clips.values() if c.status == "completed")

        return {
            "total_clips": total_clips,
            "completed_clips": completed_clips,
            "failed_clips": failed_clips,
            "total_duration": total_duration,
            "projects": len(self._projects),
        }


__all__ = ["VideoEditor", "VideoProject", "Clip"]
