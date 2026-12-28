"""A start repairs what is missing or broken; it never puts an old copy over good data."""
import json
import os

import pytest

from core import identity_persistence as ip


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(ip, "_BASE", tmp_path)
    monkeypatch.setattr(ip, "_IDENTITY_FILE", tmp_path / "memory" / "identity.json")
    monkeypatch.setattr(ip, "_BACKUP_DIR", tmp_path / "memory" / "identity_backups")
    (tmp_path / "memory").mkdir()
    return tmp_path


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def _backup(home, day, **files):
    for name, data in files.items():
        _write(home / "memory" / "identity_backups" / f"backup_{day}_100000" / f"{name}.json", data)


def _read(home, name):
    return json.loads((home / "memory" / f"{name}.json").read_text(encoding="utf-8"))


def test_a_start_never_goes_back_to_an_old_copy(home):
    _backup(home, "20261112", goals={"n": 1})
    _write(home / "memory/goals.json", {"n": 7})
    assert ip.repair()["files_restored"] == 0
    assert _read(home, "goals") == {"n": 7}


def test_a_missing_or_broken_file_comes_back_from_the_newest_good_copy(home):
    _backup(home, "20261112", goals={"n": 1}, emotional_growth={"n": 1})
    _backup(home, "20261220", goals={"n": 5}, emotional_growth="{half")
    _write(home / "memory/emotional_growth.json", '{"n": 9, ')
    assert ip.repair()["files_restored"] == 2
    assert _read(home, "goals") == {"n": 5} and _read(home, "emotional_growth") == {"n": 1}
    assert (home / "memory/emotional_growth.json.broken").read_text(encoding="utf-8") == '{"n": 9, '


def test_without_copies_nothing_happens(home):
    _write(home / "memory/goals.json", "")
    assert ip.repair()["files_restored"] == 0
    assert (home / "memory/goals.json").exists()


def test_a_copy_is_made_once_a_day_and_the_last_ones_are_kept(home, monkeypatch):
    _write(home / "memory/goals.json", {"n": 1})
    assert ip.backup_if_due() is True and ip.backup_if_due() is False
    for day in range(10, 20):
        _backup(home, f"202611{day}", goals={"n": day})
    monkeypatch.setattr(ip, "BACKUP_EVERY_S", 0)
    assert ip.backup_if_due() is True
    kept = sorted(os.listdir(home / "memory" / "identity_backups"))
    assert len(kept) == ip.KEEP_BACKUPS and "backup_20261110_100000" not in kept


def test_a_broken_file_is_not_copied_over_the_good_ones(home):
    _write(home / "memory/goals.json", "{half")
    _write(home / "memory/semantic.json", {"a": 1})
    ip.save_identity()
    only = next((home / "memory" / "identity_backups").iterdir())
    assert [p.name for p in only.iterdir()] == ["semantic.json"]


@pytest.mark.parametrize("name", ["core/app.py", "main_server.py"])
def test_the_start_repairs_instead_of_restoring(name):
    from pathlib import Path
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    assert "restore_latest" not in text and "repair()" in text
