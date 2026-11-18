"""
tools/browser.py — Herramienta de navegación web para ERIS.

Modelo: OpenJarvis tools/browser.py. Navega a páginas web, extrae el
contenido de texto (eliminando tags HTML) y los enlaces. Integra con la
protección SSRF de `core.security.ssrf` para bloquear direcciones
privadas y endpoints de metadata de cloud.

Uso típico:
    {
        "name": "browser",
        "arguments": {
            "url": "https://example.com",
            "action": "get_text"  # o "get_links"
        }
    }
"""

from __future__ import annotations

import re
import urllib.request
from html.parser import HTMLParser
from typing import Any

from core.security.ssrf import check_ssrf


class _TextExtractor(HTMLParser):
    """Extrae texto legible de un HTML eliminando tags y normalizando espacios."""

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip_tags = {"script", "style", "noscript", "head"}

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr"):
            self._parts.append("\n")
        elif tag == "a":
            href = dict(attrs).get("href", "")
            if href:
                self._parts.append(f" [enlace: {href}]")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li"):
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text:
            self._parts.append(text)

    def get_text(self) -> str:
        text = " ".join(self._parts)
        text = re.sub(r"\n\s*\n+", "\n", text)
        text = re.sub(r"[ \t]+", " ", text)
        return text.strip()


def _fetch_html(url: str, timeout: float = 15.0) -> str:
    """Descarga el HTML de una URL después de verificar SSRF."""
    block_reason = check_ssrf(url)
    if block_reason is not None:
        raise ValueError(f"SSRF bloqueado: {block_reason}")

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Eris/4.0.1 (+https://eris.local)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        html = resp.read().decode("utf-8", errors="replace")
    return html


def browser(**params: Any) -> dict[str, Any]:
    """
    Navega a una página web y extrae contenido.

    Acciones:
        * get_text   → extrae el texto legible de la página
        * get_links  → extrae todos los enlaces de la página

    Parámetros:
        url: URL a visitar
        action: acción a ejecutar (default: get_text)

    Devuelve un dict con claves: tool_name, content, success, metadata.
    """
    url = params.get("url", "")
    action = params.get("action", "get_text")

    if not url:
        return {
            "tool_name": "browser",
            "content": "No se proporcionó URL.",
            "success": False,
        }

    try:
        html = _fetch_html(url)
    except ValueError as exc:
        return {
            "tool_name": "browser",
            "content": str(exc),
            "success": False,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "tool_name": "browser",
            "content": f"Error navegando a {url}: {exc}",
            "success": False,
        }

    if action == "get_links":
        # Extraer enlaces href del HTML
        links = re.findall(
            r'href=["\']([^"\']+)["\']', html, flags=re.IGNORECASE
        )
        # Filtrar enlaces externos (http/https)
        external = [l for l in links if l.startswith(("http://", "https://"))]
        content = "\n".join(external[:50]) if external else "(no enlaces externos encontrados)"
        return {
            "tool_name": "browser",
            "content": content,
            "success": True,
            "metadata": {
                "url": url,
                "links_found": len(external),
            },
        }

    # get_text por defecto
    extractor = _TextExtractor()
    try:
        extractor.feed(html)
    except Exception:
        pass  # Si falla el parsing, devolver lo que se tenga
    text = extractor.get_text()

    # Limitar longitud
    max_chars = params.get("max_chars", 10000)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n\n[Contenido truncado]"

    return {
        "tool_name": "browser",
        "content": text or "(no se pudo extraer texto de la página)",
        "success": True,
        "metadata": {
            "url": url,
            "chars_extracted": len(text),
        },
    }


__all__ = ["browser"]
