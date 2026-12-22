"""eris.log keeps its history across restarts, stamps every line with the time,
and is only taken over by ERIS itself (never by pytest or test_all importing main)."""

from __future__ import annotations

import logging
import re
import sys

import pytest

from core import logging_setup as ls


@pytest.fixture
def restore_streams(monkeypatch):
    out, err = sys.stdout, sys.stderr
    yield monkeypatch
    sys.stdout, sys.stderr = out, err
    logging.basicConfig(level=logging.WARNING, force=True)


def test_restart_appends_instead_of_erasing(tmp_path, restore_streams):
    log = tmp_path / "eris.log"
    log.write_text("previous session line\n", encoding="utf-8")

    ls.setup_logging(log_path=log)
    print("new session line")
    sys.stdout.flush()

    text = log.read_text(encoding="utf-8")
    assert "previous session line" in text
    assert "new session line" in text
    assert re.search(r"=+ ERIS session \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", text)


def test_every_line_gets_the_time(tmp_path, restore_streams):
    log = tmp_path / "eris.log"

    ls.setup_logging(log_path=log)
    print("first\nsecond")
    sys.stdout.write("third")
    sys.stdout.write(" continues\n")
    sys.stdout.flush()

    lines = [ln for ln in log.read_text(encoding="utf-8").splitlines()
             if ln and "ERIS session" not in ln]
    assert lines == [ln for ln in lines if re.match(r"\d{2}:\d{2}:\d{2} ", ln)]
    assert [ln[9:] for ln in lines][-3:] == ["first", "second", "third continues"]


@pytest.mark.parametrize("entry, takes_log", [
    ("run.py", True), ("C:/x/ERIS-NEW/main.py", True), ("boot.py", True),
    ("pytest", False), ("test_all.py", False), ("-c", False),
])
def test_only_eris_itself_takes_over_the_default_log(tmp_path, restore_streams, entry, takes_log):
    log = tmp_path / "eris.log"
    restore_streams.setattr(ls, "LOG_PATH", log)
    restore_streams.setattr(sys, "argv", [entry])

    ls.setup_logging()
    print("hello")
    sys.stdout.flush()

    assert log.exists() is takes_log


def test_logging_handler_writes_to_the_log_not_to_a_missing_console(tmp_path, restore_streams):
    """pythonw has no console: a handler bound to sys.stderr=None raised
    "'NoneType' object has no attribute 'write'" on every warning."""
    restore_streams.setattr(sys, "stdout", None)
    restore_streams.setattr(sys, "stderr", None)
    log = tmp_path / "eris.log"

    ls.setup_logging(log_path=log)
    logging.getLogger("eris.test").warning("warning reaches the log")
    sys.stderr.flush()

    assert "warning reaches the log" in log.read_text(encoding="utf-8")
