"""The mobile token never reaches eris.log (the log keeps history on disk)."""
from __future__ import annotations

import io

from actions import mobile_server


def _fresh(monkeypatch):
    monkeypatch.delenv("ERIS_MOBILE_TOKEN", raising=False)
    monkeypatch.setattr(mobile_server, "_MOBILE_TOKEN", None)


def test_a_generated_token_is_not_printed(monkeypatch, capsys):
    _fresh(monkeypatch)
    monkeypatch.setattr(mobile_server.sys, "__stdout__", None)  # pythonw: no console
    token = mobile_server._load_mobile_token()
    out = capsys.readouterr()
    assert len(token) > 20
    assert token not in out.out + out.err
    assert "ERIS_MOBILE_TOKEN" in out.out


def test_a_real_console_still_shows_it(monkeypatch, capsys):
    class Console(io.StringIO):
        def isatty(self):
            return True

    _fresh(monkeypatch)
    console = Console()
    monkeypatch.setattr(mobile_server.sys, "__stdout__", console)
    token = mobile_server._load_mobile_token()
    assert token in console.getvalue()
    assert token not in capsys.readouterr().out
