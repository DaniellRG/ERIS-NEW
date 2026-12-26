"""core.user_folders: files go to the Desktop he sees, not to a leftover ~/Desktop."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import user_folders as uf


@pytest.fixture
def home(monkeypatch, tmp_path):
    (tmp_path / "Desktop").mkdir()
    (tmp_path / "OneDrive" / "Desktop").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for name in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setattr(uf, "folder", lambda kind: tmp_path / "OneDrive" / "Desktop" if kind == "desktop"
                        else tmp_path / kind)
    return tmp_path


@pytest.mark.parametrize("written", ["{home}{sep}Desktop{sep}a.txt", "~/Desktop/a.txt", "~/Escritorio/a.txt",
                                     "%USERPROFILE%{sep}Desktop{sep}a.txt"])
def test_the_leftover_desktop_becomes_the_real_one(home, written):
    out = uf.redirect(written.format(home=home, sep=os.sep))
    assert Path(out) == home / "OneDrive" / "Desktop" / "a.txt"


def test_paths_inside_a_command_are_fixed_too(home):
    out = uf.redirect(f'copy "{home}{os.sep}Desktop{os.sep}a.txt" x')
    assert str(home / "OneDrive" / "Desktop") in out and out.endswith('" x')


@pytest.mark.parametrize("text", ["C:/otra/Desktop/a.txt", "Desktop", "hola", "~/DesktopViejo/a.txt"])
def test_everything_else_is_left_alone(home, text):
    assert uf.redirect(text) == text


def test_the_real_folder_is_not_changed_again(home):
    real = str(home / "OneDrive" / "Desktop" / "a.txt")
    assert uf.redirect(real) == real


def test_a_file_that_exists_where_it_was_written_is_kept(home):
    f = home / "Desktop" / "viejo.txt"
    f.write_text("x", encoding="utf-8")
    assert uf.redirect(str(f)) == str(f)


def test_only_paths_are_touched_never_what_he_wrote(home):
    args = {"path": "~/Desktop/a.txt", "content": "mirá en ~/Desktop/a.txt", "n": 3}
    out = uf.redirect_args(args)
    assert Path(out["path"]) == home / "OneDrive" / "Desktop" / "a.txt"
    assert out["content"] == args["content"] and out["n"] == 3


def test_folders_inside_the_lab_machine_are_not_his(home):
    args = {"command": r"type %USERPROFILE%\Desktop\a.txt"}
    assert uf.redirect_args(args, "vm_exec") == args
    assert uf.redirect_args(args, "terminal") != args


def test_another_home_never_gets_this_accounts_folders(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert uf.folder("desktop") == tmp_path / "Desktop"


def test_the_dispatcher_and_agent_work_fix_the_paths(monkeypatch):
    import inspect

    from core import agent_architecture, tool_dispatcher
    assert "redirect_args" in inspect.getsource(tool_dispatcher.ToolDispatcher.execute)
    assert "redirect_args" in inspect.getsource(agent_architecture._run_tool)


def test_no_module_builds_the_desktop_by_hand():
    import re
    base = Path(__file__).resolve().parent.parent
    bad = [f.name for d in ("actions", "core") for f in (base / d).glob("*.py")
           if f.name not in ("path_helper.py", "platform_compat.py", "credential_recovery.py", "user_folders.py")
           and re.search(r'home\(\) / "(Desktop|Pictures|Videos|Music)"', f.read_text(encoding="utf-8", errors="replace"))]
    assert not bad


def test_tool_descriptions_name_nobodys_folder():
    import json

    from core.tool_declarations import TOOL_DECLARATIONS
    assert "danie" not in json.dumps(TOOL_DECLARATIONS, ensure_ascii=False).lower()
