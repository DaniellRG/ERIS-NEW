"""Code sync between the owner's PCs (odd/tasks/eris-sync-update.md, T2).

Real git repositories in tmp_path stand in for GitHub (a bare repo) and the
two PCs (two clones). No network, no real ERIS checkout is touched.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

from core import code_sync as cs

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _git(cwd, *args):
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def _commit(repo, files: dict, message: str):
    for rel, text in files.items():
        path = Path(repo) / rel
        if text is None:
            _git(repo, "rm", "-q", "--cached", rel)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        _git(repo, "add", rel)
    _git(repo, "commit", "-q", "-m", message)


@pytest.fixture
def pcs(tmp_path):
    """GitHub (bare), the Windows PC and the Linux PC, all on branch main."""
    hub = tmp_path / "hub.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(hub))
    win, lin = tmp_path / "win", tmp_path / "lin"
    for pc in (win, lin):
        _git(tmp_path, "clone", "-q", str(hub), str(pc))
        _git(pc, "config", "user.email", "t@example.com")
        _git(pc, "config", "user.name", "Test")
        _git(pc, "config", "core.autocrlf", "false")
    _commit(win, {"main.py": "print(1)\n", "requirements.txt": "requests\n",
                  "requirements-linux.txt": "requests\n", "memory/notes.md": "mis notas\n"}, "feat: start")
    _git(win, "push", "-q", "origin", "main")
    _git(lin, "pull", "-q", "origin", "main")
    return win, lin


def _push_from(pc, files, message):
    _commit(pc, files, message)
    _git(pc, "push", "-q", "origin", "main")


def test_nothing_new(pcs):
    win, _ = pcs
    info = cs.check(win)
    assert info["state"] == "up_to_date" and info["behind"] == 0 and info["branch"] == "main"


def test_a_change_on_the_other_pc_is_offered(pcs):
    win, lin = pcs
    _push_from(lin, {"main.py": "print(2)\n"}, "feat: faster startup")
    info = cs.check(win)
    assert info["state"] == "update" and info["behind"] == 1 and info["ahead"] == 0
    assert [c["subject"] for c in info["commits"]] == ["feat: faster startup"]
    assert info["remote_head"] == _git(lin, "rev-parse", "HEAD")


def test_update_brings_the_code(pcs):
    win, lin = pcs
    _push_from(lin, {"main.py": "print(2)\n"}, "feat: faster startup")
    installs = []
    result = cs.update(win, install=installs.append)
    assert result["ok"] is True and "1 cambio" in result["message"]
    assert (win / "main.py").read_text(encoding="utf-8") == "print(2)\n"
    assert installs == [] and result["deps"] == "sin cambios"
    assert cs.check(win)["state"] == "up_to_date"


def test_update_never_loses_this_pcs_data(pcs):
    """The other PC stops tracking memory/ (it became per-PC): git would delete
    this PC's copy; the update keeps it."""
    win, lin = pcs
    (win / "memory" / "notes.md").write_text("mis notas\n", encoding="utf-8")
    _push_from(lin, {".gitignore": "memory/*\n", "memory/notes.md": None}, "chore: memory stays on each PC")
    result = cs.update(win, install=lambda req: None)
    assert result["ok"] is True
    assert (win / "memory" / "notes.md").read_text(encoding="utf-8") == "mis notas\n"
    assert result["restored"] == ["memory/notes.md"]
    assert Path(result["backup"]).is_dir()


def test_data_this_pc_changed_is_kept_with_its_changes(pcs):
    """ERIS rewrote her notes here; the update that makes memory/ per-PC must
    not refuse and must not lose what she wrote."""
    win, lin = pcs
    (win / "memory" / "notes.md").write_text("mis notas\nlo de hoy\n", encoding="utf-8")
    _push_from(lin, {".gitignore": "memory/*\n", "memory/notes.md": None}, "chore: memory stays on each PC")
    result = cs.update(win, install=lambda req: None)
    assert result["ok"] is True, result["message"]
    assert (win / "memory" / "notes.md").read_text(encoding="utf-8") == "mis notas\nlo de hoy\n"
    assert cs.check(win)["state"] == "up_to_date"


def test_code_removed_on_purpose_stays_removed(pcs):
    win, lin = pcs
    (lin / "old.py").write_text("x = 1\n", encoding="utf-8")
    _push_from(lin, {"old.py": "x = 1\n"}, "feat: old")
    cs.update(win, install=lambda req: None)
    _git(lin, "rm", "-q", "old.py")
    _git(lin, "commit", "-q", "-m", "refactor: drop old")
    _git(lin, "push", "-q", "origin", "main")
    result = cs.update(win, install=lambda req: None)
    assert result["ok"] is True and not (win / "old.py").exists() and result["restored"] == []


def test_changed_requirements_are_installed(pcs, monkeypatch):
    win, lin = pcs
    monkeypatch.setattr(cs, "_requirements_name", lambda: "requirements.txt")
    _push_from(lin, {"requirements.txt": "requests\nrich\n"}, "build: add rich")
    installs = []
    result = cs.update(win, install=lambda req: installs.append(Path(req).name) or None)
    assert installs == ["requirements.txt"] and result["deps"] == "instaladas"


def test_a_failed_install_is_reported(pcs, monkeypatch):
    win, lin = pcs
    monkeypatch.setattr(cs, "_requirements_name", lambda: "requirements-linux.txt")
    _push_from(lin, {"requirements-linux.txt": "requests\nrich\n"}, "build: add rich")
    result = cs.update(win, install=lambda req: "pip exit 1")
    assert result["ok"] is True and result["deps"] == "falló la instalación: pip exit 1"


def test_changes_on_both_pcs_are_never_merged_blindly(pcs):
    win, lin = pcs
    _push_from(lin, {"main.py": "print('linux')\n"}, "feat: linux side")
    _commit(win, {"main.py": "print('windows')\n"}, "feat: windows side")
    before = _git(win, "rev-parse", "HEAD")
    info = cs.check(win)
    assert info["state"] == "diverged" and info["ahead"] == 1 and info["behind"] == 1
    result = cs.update(win, install=lambda req: None)
    assert result["ok"] is False and "las dos PCs" in result["message"]
    assert _git(win, "rev-parse", "HEAD") == before
    assert (win / "main.py").read_text(encoding="utf-8") == "print('windows')\n"


def test_unsaved_edits_on_the_same_file_stop_the_update(pcs):
    win, lin = pcs
    _push_from(lin, {"main.py": "print(2)\n"}, "feat: faster startup")
    (win / "main.py").write_text("print('a medio editar')\n", encoding="utf-8")
    before = _git(win, "rev-parse", "HEAD")
    result = cs.update(win, install=lambda req: None)
    assert result["ok"] is False and "sin guardar" in result["message"]
    assert _git(win, "rev-parse", "HEAD") == before
    assert (win / "main.py").read_text(encoding="utf-8") == "print('a medio editar')\n"


def test_only_local_commits_need_no_update(pcs):
    win, _ = pcs
    _commit(win, {"main.py": "print(3)\n"}, "feat: local only")
    info = cs.check(win)
    assert info["state"] == "ahead" and info["ahead"] == 1
    assert cs.update(win, install=lambda req: None)["ok"] is False


def test_unreachable_github_is_an_error_not_a_crash(pcs):
    win, _ = pcs
    _git(win, "remote", "set-url", "origin", str(win.parent / "missing.git"))
    info = cs.check(win)
    assert info["state"] == "error" and info["error"]


def test_watcher_notifies_once_per_new_head(pcs):
    win, lin = pcs
    seen = []
    watcher = cs.Watcher(seen.append, repo=win)
    watcher.tick()
    assert seen == []
    _push_from(lin, {"main.py": "print(2)\n"}, "feat: one")
    watcher.tick()
    watcher.tick()
    assert [i["state"] for i in seen] == ["update"]
    _push_from(lin, {"main.py": "print(3)\n"}, "feat: two")
    watcher.tick()
    assert len(seen) == 2 and seen[1]["behind"] == 2


def test_watcher_config(monkeypatch):
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "load_api_keys", lambda: {})
    assert cs.settings() == {"enabled": True, "minutes": 10}
    monkeypatch.setattr(cm, "load_api_keys", lambda: {"sync_enabled": False, "sync_check_minutes": 1})
    assert cs.settings() == {"enabled": False, "minutes": 2}


def test_relaunch_command_repeats_how_eris_was_started(monkeypatch):
    monkeypatch.setattr(cs.sys, "executable", "C:/eris/.venv/Scripts/pythonw.exe")
    monkeypatch.setattr(cs.sys, "argv", ["C:/eris/run.py", "--minimized"])
    assert cs.relaunch_argv() == ["C:/eris/.venv/Scripts/pythonw.exe", "C:/eris/run.py", "--minimized"]


# ── "Subir mis cambios" (T3) ────────────────────────────────────────────────

@pytest.fixture
def fpcs(pcs):
    """Both PCs on the work branch feature/x, with memory/ already per-PC."""
    win, lin = pcs
    _git(win, "checkout", "-q", "-b", "feature/x")
    _commit(win, {".gitignore": "memory/*\n", "memory/notes.md": None}, "chore: memory per PC")
    _git(win, "push", "-q", "-u", "origin", "feature/x")
    _git(lin, "fetch", "-q", "origin")
    _git(lin, "checkout", "-q", "-b", "feature/x", "origin/feature/x")
    return win, lin


def _head_subject(repo):
    return _git(repo, "log", "-1", "--format=%s")


def test_upload_sends_code_and_the_other_pc_sees_it(fpcs):
    win, lin = fpcs
    (win / "main.py").write_text("print('nuevo')\n", encoding="utf-8")
    (win / "core").mkdir()
    (win / "core" / "nuevo.py").write_text("X = 1\n", encoding="utf-8")
    (win / "memory" / "notes.md").write_text("privado\n", encoding="utf-8")
    preview = cs.preview_upload(win)
    assert preview["files"] == ["core/nuevo.py", "main.py"] and preview["blocker"] == ""
    result = cs.upload(win, message="feat: algo nuevo")
    assert result["ok"] is True, result["message"]
    assert _head_subject(win) == "feat: algo nuevo"
    info = cs.check(lin)
    assert info["state"] == "update" and info["commits"][0]["subject"] == "feat: algo nuevo"
    shown = _git(win, "show", "--name-only", "--format=", "HEAD").split()
    assert sorted(shown) == ["core/nuevo.py", "main.py"]


def test_loose_files_outside_code_folders_are_not_uploaded(fpcs):
    win, _ = fpcs
    (win / "main.py").write_text("print(5)\n", encoding="utf-8")
    (win / "Desktop").mkdir()
    (win / "Desktop" / "pagina.html").write_text("<p>hola</p>\n", encoding="utf-8")
    preview = cs.preview_upload(win)
    assert preview["files"] == ["main.py"] and preview["skipped"] == ["Desktop/pagina.html"]
    result = cs.upload(win)
    assert result["ok"] is True and result["skipped"] == ["Desktop/pagina.html"]
    assert _git(win, "status", "--porcelain") == "?? Desktop/"


def test_a_secret_stops_the_upload(fpcs):
    win, lin = fpcs
    before = _git(win, "rev-parse", "HEAD")
    (win / "main.py").write_text("KEY = 'AIza" + "SyA1234567890abcdefghijklmnopqrstu'\n", encoding="utf-8")
    result = cs.upload(win)
    assert result["ok"] is False and "clave" in result["message"]
    assert _git(win, "rev-parse", "HEAD") == before
    assert _git(win, "diff", "--cached", "--name-only") == ""
    assert cs.check(lin)["state"] == "up_to_date"


def test_never_uploads_to_main(pcs):
    win, _ = pcs
    (win / "main.py").write_text("print(9)\n", encoding="utf-8")
    result = cs.upload(win)
    assert result["ok"] is False and "main" in result["message"]
    assert _git(win, "status", "--porcelain") == "M main.py"


def test_new_commits_on_github_must_be_brought_first(fpcs):
    win, lin = fpcs
    _commit(lin, {"main.py": "print('linux')\n"}, "feat: linux")
    _git(lin, "push", "-q", "origin", "feature/x")
    (win / "other.py").write_text("Y = 2\n", encoding="utf-8")
    before = _git(win, "rev-parse", "HEAD")
    result = cs.upload(win)
    assert result["ok"] is False and "actualizá" in result["message"]
    assert _git(win, "rev-parse", "HEAD") == before


def test_nothing_to_upload(fpcs):
    win, _ = fpcs
    result = cs.upload(win)
    assert result["ok"] is False and result["message"] == "No hay cambios para subir."


def test_a_commit_left_by_a_failed_push_is_sent_next_time(fpcs):
    win, lin = fpcs
    _commit(win, {"main.py": "print(7)\n"}, "feat: hecho sin internet")
    result = cs.upload(win)
    assert result["ok"] is True
    assert cs.check(lin)["commits"][0]["subject"] == "feat: hecho sin internet"


def test_a_failed_push_keeps_the_commit_and_says_so(fpcs):
    win, _ = fpcs
    (win / "main.py").write_text("print(8)\n", encoding="utf-8")
    _git(win, "remote", "set-url", "--push", "origin", str(win.parent / "missing.git"))
    result = cs.upload(win)
    assert result["ok"] is False and "quedaron guardados en esta PC" in result["message"]
    assert _git(win, "status", "--porcelain") == ""


# ── Verifier probes (L8) ────────────────────────────────────────────────────

def test_upload_handles_a_staged_rename(fpcs):
    win, lin = fpcs
    _git(win, "mv", "main.py", "app.py")
    result = cs.upload(win)
    assert result["ok"], result["message"]
    _git(lin, "fetch", "-q", "origin")
    assert "app.py" in _git(lin, "ls-tree", "-r", "--name-only", "origin/feature/x").split()


def test_a_secret_in_an_unpushed_commit_is_never_pushed(fpcs):
    win, lin = fpcs
    (win / "core").mkdir()
    (win / "core" / "leak.py").write_text("K = 'AIza" + "B" * 35 + "'\n", encoding="utf-8")
    _git(win, "add", "-A")
    _git(win, "commit", "-qm", "oops")
    result = cs.upload(win)
    assert result["ok"] is False and "core/leak.py" in result["message"]
    _git(lin, "fetch", "-q", "origin")
    assert "core/leak.py" not in _git(lin, "ls-tree", "-r", "--name-only", "origin/feature/x").split()


@pytest.mark.parametrize("secret", [
    "sk-svcacct-" + "A" * 30, "gho_" + "a" * 36, "ghs_" + "a" * 36, "gsk_" + "a" * 40,
    "sk_" + "a1" * 24, "AKIA" + "ABCDEFGHIJKLMNOP", "xoxb-1234567890-abcdefghij", "ya29." + "a" * 30,
    "Nz" + "a" * 22 + "." + "b" * 6 + "." + "c" * 27, "OD" + "a" * 22 + "." + "b" * 6 + "." + "c" * 27,
])
def test_common_key_shapes_are_caught(secret):
    assert cs._SECRET.search(f"token = '{secret}'")


def test_a_refused_upload_keeps_what_the_owner_had_staged(fpcs):
    win, _ = fpcs
    (win / "core").mkdir()
    (win / "core" / "ok.py").write_text("A = 1\n", encoding="utf-8")
    _git(win, "add", "core/ok.py")
    (win / "main.py").write_text("K = 'gsk_" + "a" * 40 + "'\n", encoding="utf-8")
    assert cs.upload(win)["ok"] is False
    assert _git(win, "diff", "--cached", "--name-only") == "core/ok.py"


def test_update_with_hundreds_of_edited_per_pc_files(pcs):
    """The T1 migration on a PC where ERIS edited hundreds of memory files
    (Windows limits a command line to ~32k characters)."""
    win, lin = pcs
    names = [f"memory/episodes/long_directory_name_{i:04d}/record_{i:04d}.json" for i in range(700)]
    _commit(win, {n: "{}\n" for n in names}, "feat: many files")
    _git(win, "push", "-q", "origin", "main")
    _git(lin, "pull", "-q", "origin", "main")
    _git(win, "rm", "-r", "-q", "--cached", "memory")
    _commit(win, {".gitignore": "memory/*\n"}, "chore: memory per PC")
    _git(win, "push", "-q", "origin", "main")
    for n in names:
        (lin / n).write_text('{"edited": true}\n', encoding="utf-8")
    result = cs.update(lin, install=lambda req: None)
    assert result["ok"], result["message"]
    assert all((lin / n).read_text(encoding="utf-8") == '{"edited": true}\n' for n in names)


def test_a_per_pc_file_deleted_here_does_not_break_the_update(pcs):
    win, lin = pcs
    (win / "memory" / "notes.md").unlink()
    (win / "blocker.py").write_text("local\n", encoding="utf-8")  # makes the merge fail
    _push_from(lin, {".gitignore": "memory/*\n", "memory/notes.md": None, "blocker.py": "remote\n"},
               "chore: memory per PC")
    result = cs.update(win, install=lambda req: None)
    assert result["ok"] is False and "No pude actualizar" in result["message"]
    assert (win / "blocker.py").read_text(encoding="utf-8") == "local\n"


def test_an_ignored_local_file_the_update_replaces_is_kept_in_the_backup(pcs):
    win, lin = pcs
    _push_from(lin, {".gitignore": "data/*\n"}, "chore: data per PC")
    cs.update(win, install=lambda req: None)
    (win / "data").mkdir()
    (win / "data" / "new.json").write_text("LOCAL\n", encoding="utf-8")
    (lin / "data").mkdir()
    (lin / "data" / "new.json").write_text("UPSTREAM\n", encoding="utf-8")
    _git(lin, "add", "-f", "data/new.json")
    _git(lin, "commit", "-qm", "feat: shipped data file")
    _git(lin, "push", "-q", "origin", "main")
    result = cs.update(win, install=lambda req: None)
    assert result["ok"] and result["replaced"] == ["data/new.json"]
    assert (Path(result["backup"]) / "data" / "new.json").read_text(encoding="utf-8") == "LOCAL\n"


def test_two_updates_never_run_at_once(pcs, monkeypatch):
    win, lin = pcs
    _push_from(lin, {"main.py": "print(2)\n"}, "feat: one")
    assert cs._BUSY.acquire(blocking=False)
    try:
        result = cs.update(win, install=lambda req: None)
        assert result["ok"] is False and "en curso" in result["message"]
        assert cs.upload(win)["ok"] is False
    finally:
        cs._BUSY.release()


def test_backups_of_the_same_second_never_collide(tmp_path, monkeypatch):
    monkeypatch.setattr(cs.time, "strftime", lambda fmt: "20261221_120000")
    a, b = cs._backup_dir(tmp_path), cs._backup_dir(tmp_path)
    assert a != b and a.is_dir() and b.is_dir()
