"""A typed request reaches ERIS's brain whole, like a spoken one."""
import time
from unittest.mock import MagicMock

import pytest

from core.runtime.text_router import TextRouterMixin


@pytest.mark.parametrize("text", [
    "Eris, buscá en internet qué tiempo va a hacer mañana",       # used to search the word "en"
    "abrí el navegador y buscá música",                          # used to open the address "el"
    "buscá una receta de milanesas y guardala en un archivo",    # used to stop after the search
])
def test_a_typed_request_is_not_cut_by_a_shortcut(monkeypatch, text):
    from core import eris_body, emotional_core, voice_clone_client
    for module, name in ((eris_body, "heard"), (emotional_core, "appraise_user_text"), (voice_clone_client, "wake")):
        monkeypatch.setattr(module, name, lambda *a, **k: None)
    host = MagicMock(_agent_router=None, _fallback_mode=True)
    TextRouterMixin._on_text_command(host, text)
    end = time.monotonic() + 3
    while not host._gemini_chat_sync.called and time.monotonic() < end:
        time.sleep(0.01)
    host._gemini_chat_sync.assert_called_once_with(text)
