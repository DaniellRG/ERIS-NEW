"""
actions/video_edit_tool.py — Herramienta de edición de video para ERIS.

Permite editar videos usando el motor de video de Eris. Incluye operaciones
como extraer clips, aplicar plantillas, agregar subtítulos y exportar videos.

Modelo: OpenJarvis/OpenJarvis (SupoClip, AutoClip, ShortsFlow).

Uso típico (desde el sistema de herramientas de Eris):
    {
        "name": "video_edit",
        "arguments": {
            "action": "extract_clip",
            "source_file": "video.mp4",
            "start_time": 10.0,
            "end_time": 30.0,
            "output_file": "clip.mp4",
            "width": 1080,
            "height": 1920,
        }
    }
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from core.video.editor import VideoEditor, Clip
from core.video.processor import VideoProcessor

# Instancia global del editor de video (singleton)
_editor: Optional[VideoEditor] = None


def _get_editor() -> VideoEditor:
    """Obtiene o crea una instancia del editor de video."""
    global _editor
    if _editor is None:
        _editor = VideoEditor()
    return _editor


def video_edit(**parameters: Any) -> Dict[str, Any]:
    """
    Edita video utilizando el motor de video de Eris.

    Acciones soportadas:
        - create_project: Crea un nuevo proyecto de video
        - extract_clip: Extrae un clip de un video
        - apply_template: Aplica una plantilla a un clip
        - add_captions: Agrega subtítulos a un clip
        - export: Exporta un clip a un archivo
        - list_clips: Lista todos los clips de un proyecto
        - get_clip: Obtiene información de un clip
        - delete_clip: Elimina un clip

    Parámetros:
        action: Acción a realizar
        project_name: Nombre del proyecto (para create_project)
        source_file: Ruta del archivo de video fuente
        clip_id: ID del clip (para operaciones sobre clips existentes)
        start_time: Tiempo de inicio en segundos
        end_time: Tiempo de final en segundos
        output_file: Ruta del archivo de salida
        width: Ancho del video de salida
        height: Alto del video de salida
        template: Nombre de la plantilla a aplicar
        caption_text: Texto de los subtítulos
        apply_captions: Si se deben agregar subtítulos

    Devuelve:
        Dict con el resultado de la operación
    """
    action = parameters.get("action", "")
    editor = _get_editor()

    try:
        if action == "create_project":
            return _create_project(editor, parameters)
        elif action == "extract_clip":
            return _extract_clip(editor, parameters)
        elif action == "apply_template":
            return _apply_template(editor, parameters)
        elif action == "add_captions":
            return _add_captions(editor, parameters)
        elif action == "export":
            return _export_clip(editor, parameters)
        elif action == "list_clips":
            return _list_clips(editor, parameters)
        elif action == "get_clip":
            return _get_clip(editor, parameters)
        elif action == "delete_clip":
            return _delete_clip(editor, parameters)
        elif action == "list_projects":
            return _list_projects(editor)
        else:
            return {
                "tool_name": "video_edit",
                "content": f"Acción no reconocida: {action}",
                "success": False,
                "error": f"unknown_action: {action}",
            }
    except Exception as exc:
        return {
            "tool_name": "video_edit",
            "content": f"Error ejecutando video_edit: {exc}",
            "success": False,
            "error": str(exc),
        }


def _create_project(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Crea un nuevo proyecto de video."""
    name = parameters.get("project_name", "Proyecto sin nombre")
    source_file = parameters.get("source_file", "")

    if not source_file:
        return {
            "tool_name": "video_edit",
            "content": "No se proporcionó source_file",
            "success": False,
            "error": "missing_source_file",
        }

    try:
        project = editor.create_project(name=name, source_file=source_file)
        return {
            "tool_name": "video_edit",
            "content": f"Proyecto '{name}' creado exitosamente",
            "success": True,
            "metadata": {
                "project_id": project.project_id,
                "name": project.name,
                "source_file": project.source_file,
            },
        }
    except Exception as e:
        return {
            "tool_name": "video_edit",
            "content": f"Error creando proyecto: {e}",
            "success": False,
            "error": str(e),
        }


def _extract_clip(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Extrae un clip de un video."""
    project_id = parameters.get("project_id", "")
    start_time = float(parameters.get("start_time", 0))
    end_time = float(parameters.get("end_time", 0))
    clip_name = parameters.get("clip_name", "")
    width = int(parameters.get("width", 1080))
    height = int(parameters.get("height", 1920))
    apply_captions = parameters.get("apply_captions", False)
    caption_text = parameters.get("caption_text", "")
    template = parameters.get("template", "")

    project = editor.get_project(project_id) if project_id else None
    if not project:
        # Buscar el primer proyecto disponible
        projects = editor.list_projects()
        if projects:
            project = projects[0]
        else:
            return {
                "tool_name": "video_edit",
                "content": "No hay proyectos disponibles. Crea uno primero con action='create_project'.",
                "success": False,
                "error": "no_project",
            }

    try:
        clip = editor.extract_clip(
            project=project,
            start_time=start_time,
            end_time=end_time,
            clip_name=clip_name,
            width=width,
            height=height,
            apply_captions=apply_captions,
            captions_text=caption_text if apply_captions else None,
            template=template if template else None,
        )
        return {
            "tool_name": "video_edit",
            "content": f"Clip '{clip_name}' creado exitosamente",
            "success": True,
            "metadata": {
                "clip_id": clip.clip_id,
                "name": clip.name,
                "output_file": clip.output_file,
                "start_time": clip.start_time,
                "end_time": clip.end_time,
                "duration": clip.duration,
                "width": clip.width,
                "height": clip.height,
                "has_captions": clip.has_captions,
                "template": clip.template,
            },
        }
    except Exception as e:
        return {
            "tool_name": "video_edit",
            "content": f"Error extrayendo clip: {e}",
            "success": False,
            "error": str(e),
        }


def _apply_template(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Aplica una plantilla a un clip."""
    clip_id = parameters.get("clip_id", "")
    template_id = parameters.get("template", "")

    if not clip_id:
        return {
            "tool_name": "video_edit",
            "content": "No se proporcionó clip_id",
            "success": False,
            "error": "missing_clip_id",
        }

    clip = editor.get_clip(clip_id)
    if not clip:
        return {
            "tool_name": "video_edit",
            "content": f"Clip no encontrado: {clip_id}",
            "success": False,
            "error": "clip_not_found",
        }

    try:
        editor.template_manager.apply_template(template_id, clip)
        return {
            "tool_name": "video_edit",
            "content": f"Plantilla '{template_id}' aplicada al clip {clip_id}",
            "success": True,
            "metadata": {
                "clip_id": clip.clip_id,
                "template": template_id,
            },
        }
    except Exception as e:
        return {
            "tool_name": "video_edit",
            "content": f"Error aplicando plantilla: {e}",
            "success": False,
            "error": str(e),
        }


def _add_captions(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Agrega subtítulos a un clip."""
    clip_id = parameters.get("clip_id", "")
    caption_text = parameters.get("caption_text", "")
    start_time = float(parameters.get("start_time", 0))
    end_time = float(parameters.get("end_time", 0))

    if not clip_id:
        return {
            "tool_name": "video_edit",
            "content": "No se proporcionó clip_id",
            "success": False,
            "error": "missing_clip_id",
        }

    clip = editor.get_clip(clip_id)
    if not clip:
        return {
            "tool_name": "video_edit",
            "content": f"Clip no encontrado: {clip_id}",
            "success": False,
            "error": "clip_not_found",
        }

    try:
        editor.captions.add_captions(
            clip=clip,
            text=caption_text,
            start_time=start_time,
            end_time=end_time,
        )
        clip.has_captions = True
        return {
            "tool_name": "video_edit",
            "content": f"Subtítulos agregados al clip {clip_id}",
            "success": True,
            "metadata": {
                "clip_id": clip.clip_id,
                "caption_text": caption_text,
                "start_time": start_time,
                "end_time": end_time,
            },
        }
    except Exception as e:
        return {
            "tool_name": "video_edit",
            "content": f"Error agregando subtítulos: {e}",
            "success": False,
            "error": str(e),
        }


def _export_clip(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Exporta un clip a un archivo."""
    clip_id = parameters.get("clip_id", "")
    output_file = parameters.get("output_file", "")
    format = parameters.get("format", "mp4")
    quality = parameters.get("quality", "medium")

    if not clip_id:
        return {
            "tool_name": "video_edit",
            "content": "No se proporcionó clip_id",
            "success": False,
            "error": "missing_clip_id",
        }

    clip = editor.get_clip(clip_id)
    if not clip:
        return {
            "tool_name": "video_edit",
            "content": f"Clip no encontrado: {clip_id}",
            "success": False,
            "error": "clip_not_found",
        }

    try:
        output_path = editor.export_clip(
            clip=clip,
            output_file=output_file,
            format=format,
            quality=quality,
        )
        return {
            "tool_name": "video_edit",
            "content": f"Clip exportado a {output_path}",
            "success": True,
            "metadata": {
                "clip_id": clip.clip_id,
                "output_file": output_path,
                "format": format,
            },
        }
    except Exception as e:
        return {
            "tool_name": "video_edit",
            "content": f"Error exportando clip: {e}",
            "success": False,
            "error": str(e),
        }


def _list_clips(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Lista todos los clips."""
    project_id = parameters.get("project_id", "")
    clips = editor.list_clips(project_id=project_id if project_id else None)
    return {
        "tool_name": "video_edit",
        "content": f"Se encontraron {len(clips)} clips",
        "success": True,
        "metadata": {
            "clips": [
                {
                    "clip_id": c.clip_id,
                    "name": c.name,
                    "status": c.status,
                    "duration": c.duration,
                    "has_captions": c.has_captions,
                    "template": c.template,
                }
                for c in clips
            ],
        },
    }


def _get_clip(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Obtiene información de un clip."""
    clip_id = parameters.get("clip_id", "")
    if not clip_id:
        return {
            "tool_name": "video_edit",
            "content": "No se proporcionó clip_id",
            "success": False,
            "error": "missing_clip_id",
        }

    clip = editor.get_clip(clip_id)
    if not clip:
        return {
            "tool_name": "video_edit",
            "content": f"Clip no encontrado: {clip_id}",
            "success": False,
            "error": "clip_not_found",
        }

    return {
        "tool_name": "video_edit",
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
        },
    }


def _delete_clip(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Elimina un clip."""
    clip_id = parameters.get("clip_id", "")
    if not clip_id:
        return {
            "tool_name": "video_edit",
            "content": "No se proporcionó clip_id",
            "success": False,
            "error": "missing_clip_id",
        }

    success = editor.delete_clip(clip_id)
    if success:
        return {
            "tool_name": "video_edit",
            "content": f"Clip {clip_id} eliminado",
            "success": True,
        }
    else:
        return {
            "tool_name": "video_edit",
            "content": f"Clip no encontrado: {clip_id}",
            "success": False,
            "error": "clip_not_found",
        }


def _list_projects(editor: VideoEditor, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Lista todos los proyectos."""
    projects = editor.list_projects()
    return {
        "tool_name": "video_edit",
        "content": f"Se encontraron {len(projects)} proyectos",
        "success": True,
        "metadata": {
            "projects": [
                {
                    "project_id": p.project_id,
                    "name": p.name,
                    "source_file": p.source_file,
                    "clip_count": len(p.clips),
                }
                for p in projects
            ],
        },
    }


__all__ = ["video_edit"]
