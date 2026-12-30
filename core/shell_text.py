"""Text from outside (a Wi-Fi name, a title, a path) inside a PowerShell script, always as plain text.

Quoting by hand is not enough: PowerShell also takes typographic quotes as quotes, and
expands `$(...)` inside double ones. For any other program use a list of arguments and
no shell at all.
"""
from __future__ import annotations

import base64
import re
from xml.sax.saxutils import escape


def ps(value) -> str:
    """A PowerShell expression worth exactly this text, whatever it holds. Never put it between quotes."""
    code = base64.b64encode(str(value).encode("utf-8", "replace")).decode("ascii")
    return f"([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{code}')))"


def xml(value) -> str:
    """Text for the inside of an XML element, without the characters XML refuses."""
    return escape(re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", str(value)))


def plain(value) -> str:
    """One argument for a program: '' when it could be read as an option or holds control characters."""
    text = str(value).strip()
    return "" if not text or text.startswith("-") or re.search(r"[\x00-\x1f\x7f]", text) else text
