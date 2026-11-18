"""
tools/pdf_extract.py — Herramienta de extracción de texto de PDF para ERIS.

Modelo: OpenJarvis tools/pdf_tool.py. Extrae texto de archivos PDF usando
pdfplumber, con selección de páginas, límite de caracteres y validación
de archivos sensibles.

Uso típico:
    {
        "name": "pdf_extract",
        "arguments": {
            "file_path": "documento.pdf",
            "pages": "1-5",
            "max_chars": 50000
        }
    }
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, List

_DEFAULT_MAX_CHARS = 50_000


def _parse_pages(pages_str: str, total_pages: int) -> List[int]:
    """
    Convierte una cadena de rango de páginas en números de página (0-indexados).

    Soporta formatos como "1-5" (rango) y "1,3,5" (lista).
    Los números de página en la entrada son 1-indexados; la salida es 0-indexada.
    """
    result: list[int] = []
    for part in pages_str.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_str, end_str = part.split("-", 1)
            start = max(1, int(start_str.strip()))
            end = min(total_pages, int(end_str.strip()))
            result.extend(range(start - 1, end))
        else:
            page_num = int(part)
            if 1 <= page_num <= total_pages:
                result.append(page_num - 1)
    return sorted(set(result))


def pdf_extract(**params: Any) -> dict[str, Any]:
    """
    Extrae texto de un archivo PDF.

    Parámetros:
        file_path: ruta al archivo PDF
        pages: rango de páginas (ej: "1-5" o "1,3,5"). Omitir para todas.
        max_chars: máximo de caracteres a devolver (default: 50000)

    Devuelve un dict con claves: tool_name, content, success, metadata.
    """
    file_path = params.get("file_path", "")
    if not file_path:
        return {
            "tool_name": "pdf_extract",
            "content": "No se proporcionó file_path.",
            "success": False,
        }

    path = Path(file_path)

    # Validar extensión
    if path.suffix.lower() != ".pdf":
        return {
            "tool_name": "pdf_extract",
            "content": f"No es un archivo PDF: {file_path}",
            "success": False,
        }

    # Validar archivo sensible
    sensitive_names = (".env", "api_keys.json", "id_rsa", "id_ed25519", "secret")
    if path.name.lower() in sensitive_names or any(
        s in str(path).lower() for s in sensitive_names
    ):
        return {
            "tool_name": "pdf_extract",
            "content": f"Acceso denegado: {file_path} es un archivo sensible.",
            "success": False,
        }

    if not path.exists():
        return {
            "tool_name": "pdf_extract",
            "content": f"Archivo no encontrado: {file_path}",
            "success": False,
        }

    try:
        import pdfplumber
    except ImportError:
        return {
            "tool_name": "pdf_extract",
            "content": (
                "El paquete pdfplumber no está instalado. "
                "Instalar con: pip install pdfplumber"
            ),
            "success": False,
        }

    max_chars = params.get("max_chars", _DEFAULT_MAX_CHARS)
    pages_param = params.get("pages")

    try:
        with pdfplumber.open(str(path)) as pdf:
            total_pages = len(pdf.pages)

            if pages_param:
                page_indices = _parse_pages(pages_param, total_pages)
            else:
                page_indices = list(range(total_pages))

            text_parts: list[str] = []
            for idx in page_indices:
                if 0 <= idx < total_pages:
                    page_text = pdf.pages[idx].extract_text() or ""
                    text_parts.append(page_text)

            text = "\n\n".join(text_parts)
            if len(text) > max_chars:
                text = text[:max_chars] + "\n\n[Contenido truncado]"

            return {
                "tool_name": "pdf_extract",
                "content": text or "No se encontró contenido de texto en el PDF.",
                "success": True,
                "metadata": {
                    "file_path": str(path.resolve()),
                    "total_pages": total_pages,
                    "pages_extracted": len(page_indices),
                },
            }
    except Exception as exc:  # noqa: BLE001
        return {
            "tool_name": "pdf_extract",
            "content": f"Error extrayendo PDF: {exc}",
            "success": False,
        }


__all__ = ["pdf_extract"]
