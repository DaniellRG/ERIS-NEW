"""Backups skip what never changes or can be rebuilt (speech models, virtual
environments, caches), so each copy stays small."""
from __future__ import annotations

import subprocess

import actions.auto_backup as ab
import core.maintenance_scheduler as ms


def test_auto_backup_skips_the_speech_models(tmp_path, monkeypatch):
    base = tmp_path / "eris"
    (base / "config" / "vosk_model" / "am").mkdir(parents=True)
    (base / "config" / "vosk_model" / "am" / "final.mdl").write_text("big")
    (base / "config" / "vosk_model_big").mkdir()
    (base / "config" / "vosk_model_big" / "x").write_text("big")
    (base / "config" / "__pycache__").mkdir()
    (base / "config" / "__pycache__" / "a.pyc").write_text("c")
    (base / "config" / "tool_risk.json").write_text("{}")
    monkeypatch.setattr(ab, "_BASE", base)
    monkeypatch.setattr(ab, "_BACKUP_DIR", tmp_path / "out")
    monkeypatch.setattr(ab, "_STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(ab, "_CONFIG_FILE", tmp_path / "nope.json")
    ab._do_backup()
    copy = next((tmp_path / "out").iterdir()) / "config"
    assert (copy / "tool_risk.json").exists()
    assert not (copy / "vosk_model").exists()
    assert not (copy / "vosk_model_big").exists()
    assert not (copy / "__pycache__").exists()


def test_workspace_tarball_skips_venvs_models_and_caches(tmp_path, monkeypatch):
    seen = {}

    def fake_run(argv, **kw):
        seen["argv"] = argv
        return subprocess.CompletedProcess(argv, 1, "", "stop")
    monkeypatch.setattr(ms.subprocess, "run", fake_run)
    monkeypatch.setattr(ms, "BACKUP_DIR", tmp_path)
    ms._run_builtin({"name": "backup_workspace"})
    argv = seen["argv"]
    for pattern in (".venv", ".venv-linux", "venv", "__pycache__", ".git", "backups",
                    "graphify-out", "vosk_model*"):
        assert f"--exclude={pattern}" in argv, pattern
