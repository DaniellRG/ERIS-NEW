"""Tests for S6: reversible self-defense watcher, atomic quarantine/restore, rename detection."""
from __future__ import annotations

import errno
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import pytest


# ── 1. Atomic reservation & no-clobber move ──────────────────────────────────

def test_free_path_remains_non_creating(tmp_path):
    from core.user_folders import free_path

    target = tmp_path / "note.txt"
    candidate = free_path(target)
    assert candidate == target
    assert not candidate.exists()


def test_reserve_free_path_is_atomic_under_concurrency(tmp_path):
    from core.user_folders import reserve_free_path

    target = tmp_path / "item.bin"
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda _: reserve_free_path(target), range(16)))

    assert len(results) == 16
    assert len(set(results)) == 16
    for p in results:
        assert p.exists()
        assert p.is_file()


def test_move_no_clobber_preserves_existing_destination(tmp_path):
    from core.user_folders import move_no_clobber

    existing = tmp_path / "dst" / "report.txt"
    existing.parent.mkdir()
    existing.write_text("KEEP ME", encoding="utf-8")

    src = tmp_path / "report.txt"
    src.write_text("MOVED DATA", encoding="utf-8")

    moved = move_no_clobber(src, existing)
    assert moved != existing
    assert not src.exists()
    assert existing.read_text(encoding="utf-8") == "KEEP ME"
    assert moved.read_text(encoding="utf-8") == "MOVED DATA"


def test_move_no_clobber_cross_device_fallback(tmp_path, monkeypatch):
    from core.user_folders import move_no_clobber

    src = tmp_path / "src.bin"
    payload = b"cross-device-payload-12345"
    src.write_bytes(payload)
    dst = tmp_path / "dst" / "src.bin"
    dst.parent.mkdir()
    dst.write_bytes(b"already-here")

    def fake_link(_a, _b):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(os, "link", fake_link)
    moved = move_no_clobber(src, dst)
    assert moved != dst
    assert not src.exists()
    assert dst.read_bytes() == b"already-here"
    assert moved.read_bytes() == payload


def test_move_no_clobber_refuses_directory_and_symlink(tmp_path):
    from core.user_folders import move_no_clobber

    folder = tmp_path / "dir"
    folder.mkdir()
    with pytest.raises(ValueError):
        move_no_clobber(folder, tmp_path / "out")

    real = tmp_path / "real.txt"
    real.write_text("data", encoding="utf-8")
    link = tmp_path / "link.txt"
    try:
        link.symlink_to(real)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted in this environment")
    with pytest.raises(ValueError):
        move_no_clobber(link, tmp_path / "out.txt")


# ── 2. Atomic quarantine, manifest & restore/undo ────────────────────────────

@pytest.fixture
def isolated_quarantine(tmp_path, monkeypatch):
    from actions import security_scanner as ss

    qdir = tmp_path / "quarantine"
    monkeypatch.setattr(ss, "_quarantine_dir", lambda: qdir)
    return ss, qdir


def test_quarantine_and_restore_roundtrip_no_clobber(isolated_quarantine, tmp_path):
    ss, qdir = isolated_quarantine
    orig = tmp_path / "work" / "sample.txt"
    orig.parent.mkdir()
    orig.write_text("original bytes", encoding="utf-8")
    orig_hash = hashlib.sha256(b"original bytes").hexdigest()

    entry = ss.quarantine_file(str(orig), reason="test-case")
    assert entry["ok"] is True
    assert entry["sha256"] == orig_hash
    assert not orig.exists()
    assert Path(entry["quarantine_path"]).exists()

    # Place a newer file at the original path; restore must NOT clobber it.
    orig.write_text("newer owner file", encoding="utf-8")
    restored = ss.restore_quarantined(entry["id"])
    assert restored["ok"] is True
    assert orig.read_text(encoding="utf-8") == "newer owner file"
    restored_path = Path(restored["restored_to"])
    assert restored_path != orig
    assert restored_path.read_text(encoding="utf-8") == "original bytes"
    assert not Path(entry["quarantine_path"]).exists()

    listing = ss.security_scanner({"action": "list_quarantine"})
    assert entry["id"] in listing
    assert "restored" in listing.lower()


def test_concurrent_quarantine_keeps_every_file_and_record(isolated_quarantine, tmp_path):
    ss, qdir = isolated_quarantine
    sources = []
    for i in range(8):
        d = tmp_path / f"dir_{i}"
        d.mkdir()
        f = d / "dup.txt"
        f.write_text(f"payload-{i}", encoding="utf-8")
        sources.append(f)

    with ThreadPoolExecutor(max_workers=8) as pool:
        entries = list(pool.map(lambda p: ss.quarantine_file(str(p), reason="race"), sources))

    assert all(e["ok"] for e in entries)
    assert len({e["id"] for e in entries}) == 8
    assert len({e["quarantine_path"] for e in entries}) == 8
    manifest = json.loads((qdir / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["entries"]) == 8
    for i, e in enumerate(entries):
        assert Path(e["quarantine_path"]).read_text(encoding="utf-8") == f"payload-{i}"


def test_quarantine_rolls_back_if_manifest_save_fails(isolated_quarantine, tmp_path, monkeypatch):
    ss, qdir = isolated_quarantine
    src = tmp_path / "keep.txt"
    src.write_text("important", encoding="utf-8")

    def boom(_path, _data, indent=1):
        raise OSError("disk full")

    from core import safe_json
    monkeypatch.setattr(safe_json, "save", boom)

    entry = ss.quarantine_file(str(src), reason="fail-save")
    assert entry["ok"] is False
    assert src.exists()
    assert src.read_text(encoding="utf-8") == "important"


def test_security_scanner_restore_action_uses_undo(isolated_quarantine, tmp_path):
    ss, _qdir = isolated_quarantine
    src = tmp_path / "doc.txt"
    src.write_text("hello", encoding="utf-8")
    msg = ss.security_scanner({"action": "quarantine", "path": str(src), "confirm": True})
    assert "cuarentena" in msg.lower()
    assert not src.exists()

    restore_msg = ss.security_scanner({"action": "undo"})
    assert src.exists()
    assert src.read_text(encoding="utf-8") == "hello"
    assert "restaurado" in restore_msg.lower()


# ── 3. Ransomware shield rename detection & no auto process kill ─────────────

@pytest.fixture
def isolated_shield(tmp_path, monkeypatch):
    from actions import ransomware_shield as rs
    from core import self_defense_watcher as sdw

    monkeypatch.setattr(rs, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(rs, "LOG_FILE", str(tmp_path / "ransomware_log.json"))
    monkeypatch.setattr(sdw, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sdw, "INCIDENTS_FILE", tmp_path / "incidents.json")
    monkeypatch.setattr(sdw, "LESSONS_FILE", tmp_path / "lessons.json")
    monkeypatch.setattr(sdw, "PAUSED_FILE", tmp_path / "paused.json")
    monkeypatch.setattr(sdw, "BLOCKS_FILE", tmp_path / "blocks.json")
    monkeypatch.setattr(sdw, "_notifier", lambda _msg: None)
    return rs, sdw


def test_ransomware_shield_counts_renames_by_inode_and_extension(isolated_shield, tmp_path):
    rs, sdw = isolated_shield
    watch = tmp_path / "docs"
    watch.mkdir()
    a = watch / "a.txt"
    b = watch / "b.txt"
    c = watch / "c.txt"
    for f in (a, b, c):
        f.write_text(f"content-{f.name}", encoding="utf-8")

    snap0, res0 = rs._scan_watch_dir(str(watch), {})
    assert res0["renames"] == 0

    a.rename(watch / "a.txt.encrypted")
    b.rename(watch / "b.txt.locked")
    c.rename(watch / "c.renamed")

    _snap1, res1 = rs._scan_watch_dir(str(watch), snap0)
    assert res1["renames"] == 3
    assert len(res1["rename_events"]) == 3
    assert any(e["suspicious_ext"] for e in res1["rename_events"])

    data = rs._load_log()
    assert data["stats"]["files_renamed"] == 3
    incidents = sdw.list_incidents()
    assert incidents
    assert incidents[-1]["kind"] in ("ransomware_extension", "mass_rename")


def test_ransomware_shield_quarantine_pid_never_kills_process(isolated_shield, monkeypatch):
    rs, sdw = isolated_shield
    ran = []
    monkeypatch.setattr(rs, "_run_ps", lambda cmd: (ran.append(cmd), ("killed", "", 0))[1])

    out = rs._quarantine({"pid": "12345"})
    assert ran == []
    assert "aprobación" in out.lower() or "owner" in out.lower() or "dueño" in out.lower()
    incidents = sdw.list_incidents()
    assert incidents
    assert any(r["kind"] == "kill_process" for r in incidents[-1]["pending_owner_approval"])
    assert incidents[-1]["outcome"] == "awaiting_owner"


def test_ransomware_shield_quarantine_path_is_reversible(isolated_shield, isolated_quarantine, tmp_path):
    rs, _sdw = isolated_shield
    _ss, _qdir = isolated_quarantine
    target = tmp_path / "sus.bin"
    target.write_bytes(b"bad")

    out = rs._quarantine({"path": str(target)})
    assert not target.exists()
    assert "cuarentena" in out.lower()


# ── 4. Self-defense watcher: correlation, reversible actions, undo, learning ─

@pytest.fixture
def watcher_env(tmp_path, monkeypatch):
    from actions import security_scanner as ss
    from core import self_defense_watcher as sdw

    notes = []
    blocked = []
    unblocked = []
    monkeypatch.setattr(ss, "_quarantine_dir", lambda: tmp_path / "q")
    monkeypatch.setattr(sdw, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sdw, "INCIDENTS_FILE", tmp_path / "incidents.json")
    monkeypatch.setattr(sdw, "LESSONS_FILE", tmp_path / "lessons.json")
    monkeypatch.setattr(sdw, "PAUSED_FILE", tmp_path / "paused.json")
    monkeypatch.setattr(sdw, "BLOCKS_FILE", tmp_path / "blocks.json")
    monkeypatch.setattr(sdw, "_notifier", lambda msg: notes.append(msg))
    monkeypatch.setattr(sdw, "_block_fn", lambda ip: (blocked.append(ip), (True, f"blocked {ip}"))[1])
    monkeypatch.setattr(sdw, "_unblock_fn", lambda ip: (unblocked.append(ip), (True, f"unblocked {ip}"))[1])
    return sdw, ss, notes, blocked, unblocked


def test_watcher_allows_reversible_and_blocks_irreversible_auto_actions(watcher_env, tmp_path):
    sdw, _ss, notes, blocked, unblocked = watcher_env
    sus = tmp_path / "drop.exe"
    sus.write_bytes(b"MZ-test")

    inc = sdw.handle_detection(
        kind="suspicious_activity",
        severity="high",
        summary="Correlated threat detected",
        evidence=[{"event": "rename", "old_path": "a", "new_path": str(sus)}],
        responses=[
            {"kind": "quarantine_file", "target": str(sus)},
            {"kind": "block_connection", "target": "203.0.113.9"},
            {"kind": "pause_tool", "target": "web_scraper"},
            {"kind": "delete_file", "target": str(sus)},
            {"kind": "kill_process", "target": "9999"},
            {"kind": "modify_own_code", "target": "core/permission_gate.py"},
        ],
    )

    assert not sus.exists()
    assert blocked == ["203.0.113.9"]
    assert sdw.is_tool_paused("web_scraper")[0] is True
    assert {r["kind"] for r in inc["responses"] if r["status"] == "applied"} == {
        "quarantine_file", "block_connection", "pause_tool"
    }
    assert {r["kind"] for r in inc["pending_owner_approval"]} == {
        "delete_file", "kill_process", "modify_own_code"
    }
    assert inc["reported"] is True
    assert notes

    # Undo reverses all three reversible actions cleanly.
    undone = sdw.undo_incident(inc["id"])
    assert undone["ok"] is True
    assert sus.exists()
    assert sus.read_bytes() == b"MZ-test"
    assert unblocked == ["203.0.113.9"]
    assert sdw.is_tool_paused("web_scraper")[0] is False
    assert undone["incident"]["outcome"] == "undone"


def test_watcher_refuses_loopback_block_own_code_quarantine_and_safety_tool_pause(watcher_env):
    sdw, _ss, _notes, blocked, _unblocked = watcher_env
    own_file = Path(__file__).resolve().parent.parent / "core" / "permission_gate.py"

    inc = sdw.handle_detection(
        kind="self_lockout_test",
        severity="high",
        summary="Guard check",
        responses=[
            {"kind": "block_connection", "target": "127.0.0.1"},
            {"kind": "quarantine_file", "target": str(own_file)},
            {"kind": "pause_tool", "target": "undo"},
            {"kind": "pause_tool", "target": "auto_defensa"},
        ],
    )
    assert blocked == []
    assert own_file.exists()
    assert sdw.is_tool_paused("undo")[0] is False
    assert sdw.is_tool_paused("auto_defensa")[0] is False
    assert all(r["status"] == "skipped" for r in inc["responses"])


def test_permission_gate_enforces_paused_tool_and_resumes(watcher_env):
    from core import permission_gate as pg

    sdw, _ss, _notes, _blocked, _unblocked = watcher_env
    sdw.handle_detection(
        kind="tool_abuse",
        severity="high",
        summary="Pause test tool",
        responses=[{"kind": "pause_tool", "target": "weather_report"}],
    )
    gate = pg.PermissionGate()
    res = gate.check("weather_report", {"action": "status"})
    assert res.allowed is False
    assert "paused_by_self_defense" in res.reason

    sdw.resume_tool("weather_report")
    res2 = gate.check("weather_report", {"action": "status"})
    assert res2.allowed is True


def test_watcher_learning_is_bounded_and_suppresses_repeated_false_positives(watcher_env):
    sdw, _ss, _notes, _blocked, _unblocked = watcher_env

    # Two undone incidents for the same non-critical pattern suppress auto action on the 3rd.
    for i in range(2):
        inc = sdw.handle_detection(
            kind="noisy_tool",
            severity="medium",
            pattern_key="noisy:demo",
            summary=f"Noisy #{i}",
            responses=[{"kind": "pause_tool", "target": "demo_tool"}],
        )
        assert sdw.is_tool_paused("demo_tool")[0] is True
        sdw.undo_incident(inc["id"])

    inc3 = sdw.handle_detection(
        kind="noisy_tool",
        severity="medium",
        pattern_key="noisy:demo",
        summary="Noisy #3",
        responses=[{"kind": "pause_tool", "target": "demo_tool"}],
    )
    assert sdw.is_tool_paused("demo_tool")[0] is False
    assert inc3["outcome"] == "observed"
    lessons = sdw.list_lessons()
    demo = next(l for l in lessons if l["pattern_key"] == "noisy:demo")
    assert demo["suppress_auto"] is True
    assert demo["undone_count"] == 2

    # Bounded cap
    for idx in range(sdw.MAX_LESSONS + 15):
        sdw.handle_detection(
            kind="cap_test",
            severity="low",
            pattern_key=f"cap:{idx}",
            summary=f"cap {idx}",
            responses=[],
        )
    assert len(sdw.list_lessons()) <= sdw.MAX_LESSONS


def test_auto_defensa_exposes_incidents_lessons_undo_and_resume(watcher_env):
    from core import auto_defensa as ad

    sdw, _ss, _notes, _blocked, _unblocked = watcher_env
    inc = sdw.handle_detection(
        kind="tool_abuse",
        severity="high",
        summary="Test tool pause",
        responses=[{"kind": "pause_tool", "target": "demo_tool"}],
    )
    assert inc["id"] in ad.auto_defensa({"action": "incidents"})
    assert "tool_abuse" in ad.auto_defensa({"action": "lessons"})
    assert "deshecho" in ad.auto_defensa({"action": "undo", "id": inc["id"]}).lower()
    assert sdw.is_tool_paused("demo_tool")[0] is False


def test_restore_refuses_tampered_quarantined_file(isolated_quarantine, tmp_path):
    ss, _qdir = isolated_quarantine
    orig = tmp_path / "tamper.bin"
    orig.write_bytes(b"original")
    entry = ss.quarantine_file(str(orig), reason="integrity-test")
    assert entry["ok"] is True

    Path(entry["quarantine_path"]).write_bytes(b"corrupted!")
    restored = ss.restore_quarantined(entry["id"])
    assert restored["ok"] is False
    assert "integridad" in restored["error"].lower()
    assert not orig.exists()


def test_critical_pattern_is_not_suppressed_by_prior_undos(watcher_env):
    sdw, _ss, _notes, _blocked, _unblocked = watcher_env
    for i in range(2):
        inc = sdw.handle_detection(
            kind="critical_threat",
            severity="critical",
            pattern_key="crit:demo",
            summary=f"Critical #{i}",
            responses=[{"kind": "pause_tool", "target": "crit_tool"}],
        )
        sdw.undo_incident(inc["id"])

    inc3 = sdw.handle_detection(
        kind="critical_threat",
        severity="critical",
        pattern_key="crit:demo",
        summary="Critical #3",
        responses=[{"kind": "pause_tool", "target": "crit_tool"}],
    )
    assert sdw.is_tool_paused("crit_tool")[0] is True
    assert inc3["outcome"] == "contained"


def test_default_unblock_reports_firewall_failure(monkeypatch):
    from actions import active_firewall as af
    from core import self_defense_watcher as sdw

    monkeypatch.setattr(af, "active_firewall", lambda _params: "Error: permisos de admin requeridos")
    ok, detail = sdw._default_unblock("203.0.113.9")
    assert ok is False
    assert "error" in detail.lower()


def test_undo_retries_after_incident_save_failure(watcher_env, tmp_path, monkeypatch):
    from core import safe_json

    sdw, _ss, _notes, _blocked, _unblocked = watcher_env
    sus = tmp_path / "retry.bin"
    sus.write_bytes(b"restore-me")
    inc = sdw.handle_detection(
        kind="quarantine_retry",
        severity="high",
        summary="Retry test",
        responses=[{"kind": "quarantine_file", "target": str(sus)}],
    )
    assert not sus.exists()

    real_save = safe_json.save
    failed_once = {"done": False}

    def fail_incident_once(path, data, indent=1):
        if Path(path) == sdw.INCIDENTS_FILE and not failed_once["done"]:
            failed_once["done"] = True
            raise OSError("transient incident write failure")
        return real_save(path, data, indent=indent)

    monkeypatch.setattr(safe_json, "save", fail_incident_once)
    with pytest.raises(OSError):
        sdw.undo_incident(inc["id"])

    # File was restored, incident still recorded as applied; retry must reconcile cleanly.
    assert sus.exists()
    assert sus.read_bytes() == b"restore-me"
    retried = sdw.undo_incident(inc["id"])
    assert retried["ok"] is True
    assert retried["incident"]["outcome"] == "undone"


def test_restore_quarantined_rolls_back_on_manifest_write_failure(isolated_quarantine, tmp_path, monkeypatch):
    from core import safe_json

    ss, qdir = isolated_quarantine
    orig = tmp_path / "rollback.bin"
    orig.write_bytes(b"stay-quarantined")
    entry = ss.quarantine_file(str(orig), reason="manifest-fail")
    assert entry["ok"] is True

    real_save = safe_json.save

    def fail_manifest(path, data, indent=1):
        if Path(path) == qdir / "manifest.json":
            raise OSError("manifest full")
        return real_save(path, data, indent=indent)

    monkeypatch.setattr(safe_json, "save", fail_manifest)
    res = ss.restore_quarantined(entry["id"])
    assert res["ok"] is False
    assert Path(entry["quarantine_path"]).exists()
    assert not orig.exists()


def test_slow_block_does_not_stall_watcher_queries(watcher_env, monkeypatch):
    import threading

    sdw, _ss, _notes, _blocked, _unblocked = watcher_env
    entered = threading.Event()
    release = threading.Event()

    def slow_block(ip):
        entered.set()
        release.wait(timeout=5)
        return True, f"blocked {ip}"

    monkeypatch.setattr(sdw, "_block_fn", slow_block)
    worker = threading.Thread(
        target=lambda: sdw.handle_detection(
            kind="slow_net",
            severity="high",
            summary="Slow firewall test",
            responses=[{"kind": "block_connection", "target": "203.0.113.55"}],
        )
    )
    worker.start()
    try:
        assert entered.wait(timeout=2)
        # Must return promptly while slow_block is still running.
        result = {"done": False}

        def query():
            sdw.list_incidents()
            sdw.is_tool_paused("weather_report")
            result["done"] = True

        qt = threading.Thread(target=query)
        qt.start()
        qt.join(timeout=1.5)
        assert result["done"] is True
    finally:
        release.set()
        worker.join(timeout=5)
