"""The test session can read ERIS's real data folders but never change them."""

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PROBE = "_test_guard_probe.txt"


@pytest.mark.parametrize("folder", ["data", "memory", "config", "vault", "skills"])
def test_writing_a_real_data_file_is_refused(folder):
    target = ROOT / folder / PROBE

    with pytest.raises(PermissionError):
        target.write_text("x", encoding="utf-8")

    assert not target.exists()


def test_deleting_or_moving_a_real_data_file_is_refused():
    with pytest.raises(PermissionError):
        os.remove(ROOT / "memory" / PROBE)
    with pytest.raises(PermissionError):
        os.replace(ROOT / "memory" / PROBE, ROOT / "memory" / (PROBE + ".bak"))
    with pytest.raises(PermissionError):
        os.mkdir(ROOT / "data" / "_test_guard_probe_dir")


def test_reading_real_data_and_writing_temp_files_still_work(tmp_path):
    assert (ROOT / "config").is_dir()
    assert any((ROOT / "core" / "prompts").iterdir())

    scratch = tmp_path / "ok.txt"
    scratch.write_text("ok", encoding="utf-8")

    assert scratch.read_text(encoding="utf-8") == "ok"
