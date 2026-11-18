"""
tools/image_tool.py — Herramienta de procesamiento de imágenes para ERIS.

Realiza operaciones básicas sobre imágenes: redimensionar, convertir formato,
extraer metadatos y obtener información básica. Requiere Pillow (PIL).

Uso típico:
    {
        "name": "image_tool",
        "arguments": {
            "action": "resize",
            "file_path": "foto.jpg",
            "width": 800,
            "height": 600
        }
    }
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _is_sensitive_path(path: Path) -> bool:
    sensitive_names = (".env", "api_keys.json", "id_rsa", "id_ed25519", "secret")
    if path.name.lower() in sensitive_names:
        return True
    lower = str(path).lower()
    return any(s in lower for s in sensitive_names)


def image_tool(**params: Any) -> dict[str, Any]:
    """
    Procesa una imagen según la acción solicitada.

    Acciones soportadas:
        * info        → devuelve metadatos (tamaño, modo, formato)
        * resize      → redimensiona a ancho/alto dados
        * convert     → convierte a otro formato (JPEG, PNG, WEBP)
        * thumbnail   → crea miniatura manteniendo proporción

    Parámetros comunes:
        file_path: ruta al archivo de imagen
        action: acción a ejecutar
        width/height: dimensiones para resize
        format: formato de salida para convert
        output_path: ruta de salida (opcional)

    Devuelve un dict con claves: tool_name, content, success, metadata.
    """
    file_path = params.get("file_path", "")
    action = params.get("action", "info")

    if not file_path:
        return {
            "tool_name": "image_tool",
            "content": "No se proporcionó file_path.",
            "success": False,
        }

    path = Path(file_path)

    if _is_sensitive_path(path):
        return {
            "tool_name": "image_tool",
            "content": f"Acceso denegado: {file_path} es un archivo sensible.",
            "success": False,
        }

    if not path.exists():
        return {
            "tool_name": "image_tool",
            "content": f"Archivo no encontrado: {file_path}",
            "success": False,
        }

    try:
        from PIL import Image
    except ImportError:
        return {
            "tool_name": "image_tool",
            "content": (
                "El paquete Pillow no está instalado. "
                "Instalar con: pip install Pillow"
            ),
            "success": False,
        }

    try:
        with Image.open(path) as img:
            if action == "info":
                return {
                    "tool_name": "image_tool",
                    "content": (
                        f"Imagen: {path.name}\n"
                        f"Tamaño: {img.size[0]}x{img.size[1]} px\n"
                        f"Modo: {img.mode}\n"
                        f"Formato: {img.format or 'desconocido'}"
                    ),
                    "success": True,
                    "metadata": {
                        "file_path": str(path.resolve()),
                        "width": img.size[0],
                        "height": img.size[1],
                        "mode": img.mode,
                        "format": img.format,
                    },
                }

            if action == "resize":
                width = int(params.get("width", img.size[0]))
                height = int(params.get("height", img.size[1]))
                resized = img.resize((width, height))
                output_path = params.get("output_path") or str(
                    path.with_suffix(f".resized{path.suffix}")
                )
                resized.save(output_path)
                return {
                    "tool_name": "image_tool",
                    "content": f"Imagen redimensionada a {width}x{height} y guardada en {output_path}",
                    "success": True,
                    "metadata": {
                        "output_path": output_path,
                        "width": width,
                        "height": height,
                    },
                }

            if action == "convert":
                fmt = params.get("format", "PNG").upper()
                output_path = params.get("output_path") or str(
                    path.with_suffix(f".{fmt.lower()}")
                )
                # Convertir a RGB si el formato no soporta alfa (ej. JPEG)
                if fmt in ("JPEG", "JPG") and img.mode in ("RGBA", "P"):
                    img = img.convert("RGB")
                img.save(output_path, format=fmt)
                return {
                    "tool_name": "image_tool",
                    "content": f"Imagen convertida a {fmt} y guardada en {output_path}",
                    "success": True,
                    "metadata": {
                        "output_path": output_path,
                        "format": fmt,
                    },
                }

            if action == "thumbnail":
                max_size = (
                    int(params.get("width", 256)),
                    int(params.get("height", 256)),
                )
                img.thumbnail(max_size)
                output_path = params.get("output_path") or str(
                    path.with_suffix(f".thumb{path.suffix}")
                )
                img.save(output_path)
                return {
                    "tool_name": "image_tool",
                    "content": f"Miniatura creada ({img.size[0]}x{img.size[1]}) en {output_path}",
                    "success": True,
                    "metadata": {
                        "output_path": output_path,
                        "width": img.size[0],
                        "height": img.size[1],
                    },
                }

            return {
                "tool_name": "image_tool",
                "content": f"Acción no reconocida: {action}. Acciones: info, resize, convert, thumbnail",
                "success": False,
            }

    except Exception as exc:  # noqa: BLE001
        return {
            "tool_name": "image_tool",
            "content": f"Error procesando imagen: {exc}",
            "success": False,
        }


__all__ = ["image_tool"]
