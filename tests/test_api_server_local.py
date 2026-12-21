"""The REST API (port 8080) listens only on this PC unless its own config says otherwise."""

from pathlib import Path

import actions.api_server as api

ROOT = Path(__file__).resolve().parent.parent


def test_startup_does_not_open_the_api_to_the_network():
    src = (ROOT / "core" / "runtime" / "startup.py").read_text(encoding="utf-8")

    assert "0.0.0.0" not in src


def test_api_defaults_to_localhost(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "_API_CONFIG_FILE", tmp_path / "missing.json")

    assert api._load_config()["host"] == "127.0.0.1"
