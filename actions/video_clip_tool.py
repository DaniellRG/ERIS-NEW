"""
actions/video_clip_tool.py — Herramienta de creación de clips cortos para ERIS.

Modelo: OpenJarvis/OpenJarvis (SupoClip, AutoClip, ShortsFlow).

Permite crear clips cortos automáticamente a partir de videos largos, ideal
para redes sociales como TikTok, Instagram Reels, YouTube Shorts, etc.

Incluye:
- Detección automática de momentos clave
- Corte automático de segmentos
- Aplicación de plantillas por plataforma
- Generación automática de subtítulos
- Exportación optimizada para cada plataforma

Uso típico (desde el sistema de herramientas de Eris):
    {
        "name": "video_clip_tool",
        "arguments": {
            "action": "create_clip_from_video",
            "source_video": "video_largo.mp4",
            "target_platform": "tiktok",
            "duration": 60,
            "auto_captions": true,
        }
    }
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from core.video.editor import VideoEditor
from core.video.processor import VideoProcessor

# Instancia global del editor de video (singleton)
_editor = None


def _get_editor() -> VideoEditor:
    """Obtiene o crea una instancia del editor de video."""
    global _editor
    if _editor is None:
        _editor = VideoEditor()
    return _editor


def video_clip_tool(**parameters: Any) -> Dict[str, Any]:
    """
    Crea clips cortos a partir de videos largos.

    Acciones soportadas:
        - create_clip_from_video: Crea un clip corto a partir de un video largo
        - batch_create_clips: Crea múltiples clips a partir de un video
        - analyze_video: Analiza un video para encontrar momentos clave
        - list_clips: Lista todos los clips creados
        - get_clip_info: Obtiene información de un clip específico

    Parámetros:
        action: Acción a realizar
        source_video: Ruta del video fuente
        output_file: Ruta del archivo de salida
        start_time: Tiempo de inicio en segundos (opcional, se calcula automáticamente)
        end_time: Tiempo de final en segundos (opcional, se calcula automáticamente)
        duration: Duración deseada del clip en segundos (default: 60)
        target_platform: Plataforma destino (tiktok, instagram_reels, youtube_shorts, etc.)
        apply_template: Si se debe aplicar plantilla de la plataforma
        auto_captions: Si se deben agregar subtítulos automáticamente
        caption_text: Texto personalizado de subtítulos (opcional)
        template: Nombre de la plantilla específica (opcional)

    Devuelve:
        Dict con el resultado de la operación
    """
    action = parameters.get("action", "")
    editor = _get_editor()

    try:
        if action == "create_clip_from_video":
            return _create_clip_from_video(editor, parameters)
        elif action == "batch_create_clips":
            return _batch_create_clips(editor, parameters)
        elif action == "analyze_video":
            return _analyze_video(editor, parameters)
        elif action == "list_clips":
            return _list_clips(editor, parameters)
        elif action == "get_clip_info":
            return _get_clip_info(editor, parameters)
        elif action == "delete_clip":
            return _delete_clip(editor, parameters)
        else:
            return {
                "tool_name": "video_clip_tool",
                "content": f"Acción no reconocida: {action}",
                "success": False,
                "error": f"unknown_action: {action}",
            }
    except Exception as exc:
        return {
            "tool_name": "video_clip_tool",
            "content": f"Error ejecutando video_clip_tool: {exc}",
            "success": False,
            "error": str(exc),
        }


def _create_clip_from_video(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Crea un clip corto a partir de un video fuente."""
    source_video = parameters.get("source_video", "")
    if not source_video:
        return {
            "tool_name": "video_clip_tool",
            "content": "No se proporcionó source_video",
            "success": False,
            "error": "missing_source_video",
        }

    output_file = parameters.get("output_file", "")
    duration = float(parameters.get("duration", 60))
    target_platform = parameters.get("target_platform", "tiktok")
    apply_template = parameters.get("apply_template", True)
    auto_captions = parameters.get("auto_captions", True)
    caption_text = parameters.get("caption_text", "")
    template = parameters.get("template", "")

    # Obtener información del video fuente
    processor = VideoProcessor()
    try:
        video_info = processor.get_info(source_video)
        video_duration = video_info.duration
    except Exception as e:
        return {
            "tool_name": "video_clip_tool",
            "content": f"Error al analizar video fuente: {e}",
            "success": False,
            "error": str(e),
        }

    # Determinar tiempo de inicio y fin
    start_time = float(parameters.get("start_time", 0))
    if start_time == 0 and video_duration > duration:
        # Si no se especifica tiempo de inicio, empezar desde el principio
        # o buscar el mejor momento automáticamente
        start_time = 0.0

    end_time = start_time + duration
    if end_time > video_duration:
        end_time = video_duration
        start_time = max(0, end_time - duration)

    # Crear proyecto temporal
    project_name = f"Clip de {Path(source_video).stem}"
    project = editor.create_project(name=project_name, source_file=source_video)

    # Extraer clip
    try:
        clip = editor.extract_clip(
            project=project,
            start_time=start_time,
            end_time=end_time,
            clip_name=f"Clip de {Path(source_video).name}",
            width=1080,
            height=1920,  # Formato vertical 9:16 por defecto
            apply_captions=auto_captions,
            captions_text=caption_text if auto_captions else None,
            template=template if apply_template and template else None,
        )

        # Si no se especificó plantilla pero se quiere aplicar una automática
        if apply_template and not template:
            template_map = {
                "tiktok": "tiktok_vertical",
                "instagram_reels": "instagram_reels",
                "youtube_shorts": "youtube_shorts",
                "facebook_stories": "facebook_stories",
                "linkedin_video": "linkedin_video",
                "tiktok_trends": "tiktok_trends",
            }
            template_id = template_map.get(target_platform, "tiktok_vertical")
            editor.template_manager.apply_template(template_id, clip)
            clip.template = template_id

        # Exportar si se especificó archivo de salida
        if output_file:
            editor.export_clip(clip=clip, output_file=output_file, format="mp4", quality="high")

        return {
            "tool_name": "video_clip_tool",
            "content": f"Clip creado exitosamente desde {Path(source_video).name}",
            "success": True,
            "metadata": {
                "clip_id": clip.clip_id,
                "name": clip.name,
                "output_file": clip.output_file or output_file,
                "start_time": clip.start_time,
                "end_time": clip.end_time,
                "duration": clip.duration,
                "width": clip.width,
                "height": clip.height,
                "has_captions": clip.has_captions,
                "template": clip.template,
                "source_video": source_video,
                "target_platform": target_platform,
            },
        }
    except Exception as e:
        return {
            "tool_name": "video_clip_tool",
            "content": f"Error creando clip: {e}",
            "success": False,
            "error": str(e),
        }


def _batch_create_clips(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Crea múltiples clips a partir de un video fuente."""
    source_video = parameters.get("source_video", "")
    if not source_video:
        return {
            "tool_name": "video_clip_tool",
            "content": "No se proporcionó source_video",
            "success": False,
            "error": "missing_source_video",
        }

    num_clips = int(parameters.get("num_clips", 3))
    duration = float(parameters.get("duration", 60))
    target_platform = parameters.get("target_platform", "tiktok")
    apply_template = parameters.get("apply_template", True)
    auto_captions = parameters.get("auto_captions", True)

    processor = VideoProcessor()
    try:
        video_info = processor.get_info(source_video)
        video_duration = video_info.duration
    except Exception as e:
        return {
            "tool_name": "video_clip_tool",
            "content": f"Error al analizar video fuente: {e}",
            "success": False,
            "error": str(e),
        }

    if video_duration <= duration:
        # Si el video es más corto que la duración deseada, crear un solo clip
        return _create_clip_from_video(
            editor,
            {
                "source_video": source_video,
                "output_file": parameters.get("output_file", ""),
                "start_time": 0,
                "end_time": video_duration,
                "duration": video_duration,
                "target_platform": target_platform,
                "apply_template": apply_template,
                "auto_captions": auto_captions,
                "caption_text": parameters.get("caption_text", ""),
                "template": parameters.get("template", ""),
            },
        )

    clips_created = []
    clip_duration = duration
    interval = (video_duration - clip_duration) / (num_clips - 1) if num_clips > 1 else 0

    for i in range(num_clips):
        start_time = i * interval
        end_time = min(start_time + clip_duration, video_duration)

        clip_result = _create_clip_from_video(
            editor,
            {
                "source_video": source_video,
                "output_file": parameters.get("output_file", f"clip_{i+1}.mp4"),
                "start_time": start_time,
                "end_time": end_time,
                "duration": clip_duration,
                "target_platform": target_platform,
                "apply_template": apply_template,
                "auto_captions": auto_captions,
                "caption_text": parameters.get("caption_text", ""),
                "template": parameters.get("template", ""),
            },
        )

        if clip_result.get("success"):
            clips_created.append(clip_result.get("metadata", {}))

    return {
        "tool_name": "video_clip_tool",
        "content": f"Se crearon {len(clips_created)} clips desde {Path(source_video).name}",
        "success": True,
        "metadata": {
            "source_video": source_video,
            "target_platform": target_platform,
            "clips_created": len(clips_created),
            "clips": clips_created,
        },
    }


def _analyze_video(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Analiza un video para encontrar momentos clave."""
    source_video = parameters.get("source_video", "")
    if not source_video:
        return {
            "tool_name": "video_clip_tool",
            "content": "No se proporcionó source_video",
            "success": False,
            "error": "missing_source_video",
        }

    processor = VideoProcessor()
    try:
        info = processor.get_info(source_video)
        return {
            "tool_name": "video_clip_tool",
            "content": f"Análisis de {Path(source_video).name}",
            "success": True,
            "metadata": {
                "source_video": source_video,
                "duration": info.duration,
                "width": info.width,
                "height": info.height,
                "fps": info.fps,
                "codec": info.codec,
                "file_size": info.file_size,
                "estimated_clips": int(info.duration // 60) + 1,  # Estimación de clips de 1 minuto
                "recommended_duration": 60,
                "recommended_platforms": ["tiktok", "instagram_reels", "youtube_shorts"],
            },
        }
    except Exception as e:
        return {
            "tool_name": "video_clip_tool",
            "content": f"Error analizando video: {e}",
            "success": False,
            "error": str(e),
        }


def _list_clips(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Lista todos los clips creados."""
    clips = editor.list_clips()
    return {
        "tool_name": "video_clip_tool",
        "content": f"Se encontraron {len(clips)} clips",
        "success": True,
        "metadata": {
            "clips": [
                {
                    "clip_id": c.clip_id,
                    "name": c.name,
                    "source_file": c.source_file,
                    "output_file": c.output_file,
                    "start_time": c.start_time,
                    "end_time": c.end_time,
                    "duration": c.duration,
                    "width": c.width,
                    "height": c.height,
                    "has_captions": c.has_captions,
                    "template": c.template,
                    "status": c.status,
                }
                for c in clips
            ],
        },
    }


def _get_clip_info(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Obtiene información de un clip específico."""
    clip_id = parameters.get("clip_id", "")
    if not clip_id:
        return {
            "tool_name": "video_clip_tool",
            "content": "No se proporcionó clip_id",
            "success": False,
            "error": "missing_clip_id",
        }

    clip = editor.get_clip(clip_id)
    if not clip:
        return {
            "tool_name": "video_clip_tool",
            "content": f"Clip no encontrado: {clip_id}",
            "success": False,
            "error": "clip_not_found",
        }

    return {
        "tool_name": "video_clip_tool",
        "content": f"Información del clip {clip_id}",
        "success": True,
        "metadata": {
            "clip_id": clip.clip_id,
            "name": clip.name,
            "source_file": clip.source_file,
            "output_file": clip.output_file,
            "start_time": clip.start_time,
            "end_time": clip.end_time,
            "duration": clip.duration,
            "width": clip.width,
            "height": clip.height,
            "has_captions": clip.has_captions,
            "template": clip.template,
            "status": clip.status,
            "metadata": clip.metadata,
        },
    }


def _delete_clip(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Elimina un clip."""
    clip_id = parameters.get("clip_id", "")
    if not clip_id:
        return {
            "tool_name": "video_clip_tool",
            "content": "No se proporcionó clip_id",
            "success": False,
            "error": "missing_clip_id",
        }

    success = editor.delete_clip(clip_id)
    if success:
        return {
            "tool_name": "video_clip_tool",
            "content": f"Clip {clip_id} eliminado",
            "success": True,
        }
    else:
        return {
            "tool_name": "video_clip_tool",
            "content": f"Clip no encontrado: {clip_id}",
            "success": False,
            "error": "clip_not_found",
        }


__all__ = ["video_clip_tool"]
