"""What every little web server of this PC checks before it answers.

Listening on 127.0.0.1 is not enough: any page open in the browser can send requests
there, and a name of its own can point to it (DNS rebinding). So the name asked for must
be this PC's, a request from another page is refused, and what acts asks for a token.
"""
from __future__ import annotations

import hmac
import secrets
from urllib.parse import urlsplit

LOOPBACK = "127.0.0.1"
_NAMES = {"127.0.0.1", "localhost", "::1"}


def new_token() -> str:
    return secrets.token_urlsafe(24)


def same_token(given, token: str) -> bool:
    return bool(token) and hmac.compare_digest(str(given or "").encode("utf-8", "replace"), token.encode("utf-8"))


def host_ok(host: str | None) -> bool:
    """The Host header names this PC, not a page of the internet that points here."""
    try:
        return (urlsplit(f"//{host or ''}").hostname or "") in _NAMES
    except ValueError:
        return False


def origin_ok(origin: str | None, host: str | None) -> bool:
    """No Origin (not a page) or the very page this server gave."""
    return not origin or (host_ok(host) and origin == f"http://{host}")
