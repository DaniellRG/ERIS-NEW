"""Importing ERIS's sound module never fails, even when PortAudio cannot start."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_sound_server_leaves_sound_off_instead_of_crashing(tmp_path):
    # sounddevice raises its own PortAudioError (not OSError) when PortAudio finds no
    # sound server, e.g. a Linux PC without PulseAudio running.
    (tmp_path / "sounddevice.py").write_text(
        "class PortAudioError(Exception):\n    pass\n"
        "raise PortAudioError(\"PulseAudio_Initialize: Can't connect to server\")\n",
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    out = subprocess.run(
        [sys.executable, "-c", "from core.runtime.sound import sd; print('sd', sd)"],
        cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=60,
    )
    assert out.returncode == 0, out.stderr
    assert "sd None" in out.stdout
    assert "[AUDIO] sounddevice disabled" in out.stdout
