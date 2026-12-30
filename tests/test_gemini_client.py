"""Every Gemini SDK client talks to the v1beta API.

google-genai 3.x defaults to the v1 API, where the `gemini-flash-latest` and
`gemini-flash-lite-latest` aliases at the head of every model chain do not
exist (404). A client built without the pinned version wasted two requests
per call before reaching a model that answered.
"""
from __future__ import annotations

import re
from pathlib import Path

from core import model_config

ROOT = Path(__file__).resolve().parent.parent
SKIP = {".venv", ".venv-linux", "tests", ".git", "node_modules"}


def test_client_uses_the_v1beta_api():
    client = model_config.gemini_client("fake-key")
    assert client._api_client._http_options.api_version == "v1beta"


def test_client_keeps_a_timeout():
    client = model_config.gemini_client("fake-key", timeout_ms=1234)
    opts = client._api_client._http_options
    assert opts.api_version == "v1beta"
    assert opts.timeout == 1234


def test_no_module_builds_its_own_gemini_client():
    pattern = re.compile(r"genai\.Client\(")
    offenders = []
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT)
        if rel.parts[0] in SKIP or rel == Path("core/model_config.py"):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if pattern.search(text):
            offenders.append(str(rel))
    assert offenders == []
