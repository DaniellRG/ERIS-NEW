"""Shared test isolation: keep the suite from writing ERIS's real data files."""
import os
import re
import shutil
import sys
import tempfile
import types
import webbrowser
from pathlib import Path

import pytest

# Distillation caches the vault during collection, before any fixture runs.
_test_vault = tempfile.TemporaryDirectory(prefix="eris-obsidian-")
os.environ["ERIS_OBSIDIAN_VAULT"] = _test_vault.name


# ── Real-data guard ─────────────────────────────────────────────────────────
# ERIS keeps her memory, emotions, learned procedures and settings in these
# folders while she runs. Tests used to rewrite and even delete them (memory/
# procedimientos.json, memory/emotional_core.json, config/user_profile.json).
# For the whole test process, any write, delete, rename or mkdir there raises
# PermissionError, and so does touching eris.log (the running ERIS's log);
# reading stays allowed. A test that needs such a file
# redirects the module's path to tmp_path. ERIS_TESTS_ALLOW_REAL_DATA=1 turns
# the guard off.
_ROOT = os.path.normcase(str(Path(__file__).resolve().parent.parent))
_PROTECTED = tuple(os.path.join(_ROOT, d) + os.sep
                   for d in ("data", "memory", "config", "vault", "skills"))
_PROTECTED += (os.path.normcase(os.path.join(os.path.dirname(_ROOT), "Eris_NEW")) + os.sep,)
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_PATH_EVENTS = {"os.remove": (0,), "os.rmdir": (0,), "os.mkdir": (0,),
                "os.rename": (0, 1), "os.replace": (0, 1), "shutil.rmtree": (0,),
                "os.truncate": (0,), "os.unlink": (0,)}


def _protected(path) -> bool:
    if isinstance(path, int):
        return False
    try:
        full = os.path.normcase(os.path.abspath(os.fsdecode(path)))
    except Exception:
        return False
    return full.startswith(_PROTECTED) or (os.path.basename(full).startswith("eris.log")
                                           and os.path.dirname(full) == _ROOT)


def _real_data_guard(event, args):
    if event == "open":
        path, mode = args[0], args[1] if len(args) > 1 else "r"
        flags = args[2] if len(args) > 2 else 0
        writes = ((isinstance(mode, str) and any(c in mode for c in "wax+"))
                  or (isinstance(flags, int) and flags & _WRITE_FLAGS))
        if writes and _protected(path):
            raise PermissionError(f"test tried to write ERIS's real data: {path}")
    elif event in _PATH_EVENTS:
        for i in _PATH_EVENTS[event]:
            if len(args) > i and _protected(args[i]):
                raise PermissionError(f"test tried to change ERIS's real data: {args[i]}")


if os.environ.get("ERIS_TESTS_ALLOW_REAL_DATA") != "1":
    sys.addaudithook(_real_data_guard)


# ── Real-desktop guard ──────────────────────────────────────────────────────
# A test once opened a page in the owner's browser. The `desktop` fixture below
# replaces the usual launchers for every test; this hook stops the rest: a
# program with a window, a notice or a sound raises PermissionError.
_REAL_BROWSER_OPEN = webbrowser.open
_WINDOWED = {"explorer", "notepad", "mspaint", "calc", "wscript", "mshta", "code", "wt", "firefox", "chrome",
             "msedge", "brave", "opera", "vlc", "wmplayer", "xdg-open", "notify-send", "open", "spotify", "discord"}
_LAUNCHES = re.compile(r"start-process|invoke-item|toastnotification|notifyicon|messagebox|soundplayer|"
                       r"speechsynthesizer|\[console\]::beep|new-burnttoast", re.I)
_CMD_START = re.compile(r"\bcmd(\.exe)?[\"']?\s+/[ck]\s+[\"']*start\b|^\s*start\s", re.I)


def _reaches_desktop(command) -> bool:
    """Whether this command opens a window, a notice or a sound."""
    if isinstance(command, (str, bytes, os.PathLike)):
        line = os.fsdecode(command)
        first = re.match(r'\s*(?:"([^"]+)"|(\S+))', line)
        program = (first[1] or first[2]) if first else ""
    else:
        words = [os.fsdecode(w) for w in command]
        program, line = (words or [""])[0], " ".join(words)
    name = re.split(r"[\\/]", program)[-1].lower()
    name = re.sub(r"\.(exe|cmd|bat)$", "", name)
    return (name in _WINDOWED or bool(_CMD_START.search(line))
            or name in ("powershell", "pwsh") and bool(_LAUNCHES.search(line)))


def _desktop_guard(event, args):
    if event == "subprocess.Popen":
        if not _reaches_desktop(args[1] or args[0]):
            return
    elif event == "os.system":
        if not _reaches_desktop(args[0]):
            return
    elif event not in ("webbrowser.open", "os.startfile", "os.startfile/2") and not event.startswith("winsound."):
        return
    raise PermissionError(f"test tried to reach the real desktop: {event} {args[:2]}")


sys.addaudithook(_desktop_guard)


@pytest.fixture(autouse=True)
def desktop(monkeypatch):
    """What a test tried to open, noted here instead of shown on the owner's desktop."""
    opened = []

    def note(what="", *args, **kwargs):
        opened.append(str(what))
        return True
    for name in ("open", "open_new", "open_new_tab"):
        monkeypatch.setattr(webbrowser, name, note)
    monkeypatch.setattr(webbrowser, "get", lambda *a, **k: types.SimpleNamespace(open=note, open_new=note, open_new_tab=note))
    if os.name == "nt":
        import winsound
        monkeypatch.setattr(os, "startfile", note)
        for name in ("PlaySound", "Beep", "MessageBeep"):
            monkeypatch.setattr(winsound, name, note)
    return opened


@pytest.fixture(autouse=True)
def _isolate_runtime_files(tmp_path_factory, monkeypatch):
    """Redirect files that ERIS rewrites while running to a temp copy.

    - config/eris_style.json: greeting rotation is saved on every pick.
    - data/auto_corrector/: failures recorded by the agentic loop.
    """
    tmp = tmp_path_factory.mktemp("eris_runtime")

    from core import style_engine
    style_copy = tmp / "eris_style.json"
    if style_engine._STYLE_FILE.exists():
        shutil.copyfile(style_engine._STYLE_FILE, style_copy)
    monkeypatch.setattr(style_engine, "_STYLE_FILE", style_copy)

    from core import auto_corrector
    monkeypatch.setattr(auto_corrector, "_DEFAULT_DATA_DIR", tmp / "auto_corrector")
    monkeypatch.setattr(auto_corrector, "_instance", None)

    # memory/instincts/: corrections and skill proposals (the prompt builder
    # stages proposals for mature instincts).
    monkeypatch.setenv("ERIS_INSTINCTS_DIR", str(tmp / "instincts"))

    # memory/learning/: every chat reply, gate answer and tool result is logged.
    from core import learning_log
    monkeypatch.setattr(learning_log, "LOG_DIR", tmp / "learning")
    from core import change_guard
    monkeypatch.setattr(change_guard, "STORE", tmp / "change_proposals.json")
    learning_log.reset()
    from core import call_mind  # what the calls taught her
    monkeypatch.setattr(call_mind, "WORDS_PATH", tmp / "discord_words.json")
    monkeypatch.setattr(call_mind, "SONGS_PATH", tmp / "discord_songs.json")
    from core import bond  # the days they shared are the owner's
    monkeypatch.setattr(bond, "FILE", tmp / "bond.json")
    monkeypatch.setattr(bond, "_FEELINGS", tmp / "emotional_core.json")
    from actions import emotional_growth
    monkeypatch.setattr(emotional_growth, "STATE_FILE", tmp / "emotional_growth.json")
    from core import old_moments, turn_notes  # her own small talk: no model, no line of another test
    monkeypatch.setattr(old_moments, "STATE", tmp / "old_moments.json")
    monkeypatch.setattr(old_moments, "prepare_later", lambda: None)
    monkeypatch.setattr(turn_notes, "_OWN", [])
    yield


@pytest.fixture(autouse=True)
def _no_live_llm(monkeypatch, tmp_path_factory):
    """No test reaches a real model provider unless it patches one in itself.

    Live calls made "mocked" tests slow and flaky (a reflection step inside
    AgenticLoop reached Gemini) and spent the owner's daily free-tier quota.
    """
    import core.agent_architecture as aa
    monkeypatch.setattr(aa, "_openai_key", lambda: "")
    monkeypatch.setattr(aa, "_gemini_key", lambda: "")
    monkeypatch.setattr(aa, "_openrouter_key", lambda: "")
    monkeypatch.setattr(aa, "_ollama_available", lambda: False)
    import core.local_vision as lv
    monkeypatch.setattr(lv, "_server_ready", lambda: False)
    import core.speech_text as st
    monkeypatch.setattr(st, "_recognizer", lambda: None)  # 670 MB model: never loaded or fetched
    import core.eleven_voice as ev
    monkeypatch.setattr(ev, "_config", lambda: {})  # the owner pays for every letter said
    import core.gpt_codex as gpt
    monkeypatch.setattr(gpt, "_command", lambda: [])  # the owner's ChatGPT plan pays for every run
    import core.openai_brain as brain
    monkeypatch.setattr(brain, "_rest_until", 0.0)
    monkeypatch.setattr(brain, "_told", "")
    import core.mic_mute as mic
    monkeypatch.setattr(mic, "_mics", lambda: [])  # the owner may be talking to someone
    import core.bar_desk as desk
    monkeypatch.setattr(desk, "config", lambda: {})  # not the look the owner chose on this PC
    monkeypatch.setattr(desk, "_ask_weather", lambda city: b"")
    import core.bar_keep as keep
    kept = tmp_path_factory.mktemp("bar")
    monkeypatch.setattr(keep, "DATA", kept)  # his notes, files and pinned texts
    monkeypatch.setattr(keep, "_clips", None)
    monkeypatch.setattr(desk.bar_pc, "APPS", kept / "bar_apps.json")
    import core.lyrics as lyrics
    monkeypatch.setattr(lyrics, "_get", lambda path, **asked: [])
    import core.gemini_quota as quota
    monkeypatch.setattr(quota, "_until", {})
    import core.model_router as mr
    monkeypatch.setattr(mr, "_GEMINI_REST", {})
    monkeypatch.setattr(mr, "_GEMINI_STRIKES", {})


_qt_app: list = []


def _keep_qt_app() -> None:
    """One QApplication for the whole run.

    Most window tests make theirs in a fixture; when the fixture ended Python dropped it,
    Qt destroyed it and the next file made another (29 in a run). Widgets and fonts of the
    dead one were still around, and on Linux that ended the process now and then.
    """
    widgets = sys.modules.get("PyQt6.QtWidgets")
    app = widgets.QApplication.instance() if widgets else None
    if app is not None and not _qt_app:
        _qt_app.append(app)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    _keep_qt_app()
    try:
        return (yield)
    finally:
        _keep_qt_app()
