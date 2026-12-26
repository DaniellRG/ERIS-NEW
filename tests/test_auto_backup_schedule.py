"""An overdue backup runs soon after start, not only in sessions over an hour."""
from __future__ import annotations

from actions import auto_backup


def test_the_first_check_comes_minutes_after_start(monkeypatch):
    waits, backups = [], []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            auto_backup._running = False

    monkeypatch.setattr(auto_backup, "_running", False)
    monkeypatch.setattr(auto_backup.time, "sleep", sleep)
    monkeypatch.setattr(auto_backup, "_load_config", lambda: {"enabled": True, "interval_hours": 6})
    monkeypatch.setattr(auto_backup, "_load_state", lambda: {"last_backup": "2020-01-01T00:00:00"})
    monkeypatch.setattr(auto_backup, "_do_backup", lambda: (
        backups.append(1) or {"timestamp": "t", "items_backed": 1, "items_failed": 0}, []))
    auto_backup._scheduler_loop()
    assert waits[0] <= 600
    assert waits[1] == 3600
    assert backups
