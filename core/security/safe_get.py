"""Read an address of the internet, never one of this PC or of the house.

Every address is checked with `check_ssrf`, also each one a redirect points to, and the
machine that finally answered is looked at again: a name can change between the check and
the connection.
"""
from __future__ import annotations

import time
from urllib.parse import urljoin, urlsplit

from core.security.ssrf import check_ssrf, is_private_ip

MAX_BYTES = 10 * 1024 * 1024
_REDIRECTS = 6


class Refused(ValueError):
    """The address is not one of the internet, or the answer is not acceptable."""


def why_not(url: str) -> str:
    """'' when the address may be read, else the reason."""
    try:
        parts = urlsplit(str(url))
    except ValueError:
        return "la dirección no es válida"
    if parts.scheme not in ("http", "https"):
        return "solo se leen direcciones http o https"
    return check_ssrf(str(url)) or ""


def _peer(answer) -> str:
    for path in (("_connection", "sock"), ("_fp", "fp", "raw", "_sock")):
        thing = answer.raw
        for name in path:
            thing = getattr(thing, name, None)
        if thing is not None:
            try:
                return thing.getpeername()[0]
            except (OSError, AttributeError, IndexError):
                pass
    return ""


def safe_get(url: str, *, timeout: float = 10, headers: dict | None = None, max_bytes: int = MAX_BYTES):
    """A `requests` answer with its content already read. Raises `Refused`."""
    import requests
    with requests.Session() as session:
        for _ in range(_REDIRECTS):
            why = why_not(url)
            if why:
                raise Refused(why)
            answer = session.get(url, timeout=timeout, headers=headers, allow_redirects=False, stream=True)
            try:
                proxied = requests.utils.get_environ_proxies(url)
                peer = "" if proxied else _peer(answer)
                if peer and is_private_ip(peer):
                    raise Refused(f"la dirección terminó en una máquina de la red de casa: {peer}")
                if answer.is_redirect:
                    url = urljoin(url, answer.headers["Location"])
                    continue
                data, until = bytearray(), time.monotonic() + max(30, timeout * 3)
                for piece in answer.iter_content(65536):
                    data += piece
                    if len(data) > max_bytes or time.monotonic() > until:
                        raise Refused("la respuesta es demasiado grande o demasiado lenta")
                answer._content, answer._content_consumed = bytes(data), True
                return answer
            finally:
                answer.close()
    raise Refused("la página da demasiadas vueltas")
