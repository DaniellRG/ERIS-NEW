"""
core/video/__init__.py — Sistema de edición de video para ERIS.

Modelo: OpenJarvis/OpenJarvis (SupoClip, AutoClip, ShortsFlow).
Permite editar videos, extraer clips cortos, agregar subtítulos y aplicar
plantillas para redes sociales (TikTok, Reels, Shorts).

Uso típico:
    from core.video import VideoEditor, VideoProcessor, VideoCaptions
    editor = VideoEditor()
    result = editor.extract_clip("video.mp4", start=10, end=30)
"""

from core.video.editor import VideoEditor, VideoProject, Clip
from core.video.processor import VideoProcessor
from core.video.captions import VideoCaptions, SubtitleSegment
from core.video.templates import VideoTemplate, TemplateManager

__all__ = [
    "VideoEditor",
    "VideoProcessor",
    "VideoCaptions",
    "VideoTemplate",
    "TemplateManager",
    "VideoProject",
    "Clip",
    "SubtitleSegment",
]
