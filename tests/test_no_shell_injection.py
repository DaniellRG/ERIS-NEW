"""Names, titles and paths written by others never become a command."""
import base64
import re
import subprocess
from types import SimpleNamespace

import pytest

EVIL = 'casa" & calc & "$(calc)`calc`\u201d; calc; \u2019'


@pytest.fixture
def ran(monkeypatch):
    """Nothing runs: every call is kept here, with whether a shell would have read it."""
    calls = []

    def run(cmd, *a, **k):
        calls.append((cmd, bool(k.get("shell"))))
        return SimpleNamespace(returncode=0, stdout="    All User Profile     : " + EVIL + "\n", stderr="", pid=1, poll=lambda: None)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "Popen", run)
    return calls


def clean(calls, evil=EVIL):
    """No shell, and in a script the outside text only appears coded."""
    assert calls
    for cmd, shell in calls:
        assert not shell, cmd
        if isinstance(cmd, str) or str(cmd[0]).lower() in ("powershell", "cmd"):
            text = cmd if isinstance(cmd, str) else " ".join(cmd)
            assert "calc" not in text, text
    return calls


def test_text_for_powershell_is_only_text():
    from core.shell_text import plain, ps, xml
    code = ps(EVIL)
    assert "calc" not in code and base64.b64decode(re.search(r"'([A-Za-z0-9+/=]*)'", code)[1]).decode() == EVIL
    assert xml("<a>&\x07") == "&lt;a&gt;&amp;"
    assert plain("-oX file") == plain("a\nb") == plain("  ") == "" and plain(" 10.0.0.1 ") == "10.0.0.1"


@pytest.mark.skipif(not __import__("shutil").which("powershell"), reason="needs Windows PowerShell")
def test_powershell_gives_the_text_back_whole():
    from core.shell_text import ps
    done = subprocess.run(["powershell", "-NoProfile", "-Command", f"[Console]::OutputEncoding=[Text.Encoding]::UTF8; {ps(EVIL)}"],
                          capture_output=True, timeout=60)
    assert done.stdout.decode("utf-8").strip() == EVIL


def test_the_name_of_a_wifi_is_one_argument(ran):
    from actions import credential_recovery as cr
    cr.credential_recovery({"action": "wifi_detail", "ssid": EVIL})
    assert clean(ran)[-1][0][-2] == f"name={EVIL}"
    ran.clear()
    cr.credential_recovery({"action": "wifi"})
    clean(ran)


@pytest.mark.parametrize("module,name,args", [
    ("actions.desktop_notifications", "_deliver_windows", (EVIL, EVIL, "normal", False)),
    ("actions.notification_center", "_ps_notification", (EVIL, EVIL)),
    ("actions.terminal_agent", "_open_with_start_process", (EVIL,)),
    ("actions.vscode_controller", "_start_live_server", (EVIL, 5511)),
    ("actions.app_installer", "app_installer", ({"action": "run", "app_name": EVIL},)),
    ("actions.docker_deploy", "docker_deploy", ({"action": "exec", "cmd": "ls & calc"},)),
    ("core.docker_manager", "docker_manager_tool", ({"action": "logs", "name": EVIL},)),
    ("core.docker_manager", "docker_manager_tool", ({"action": "run", "image": EVIL, "name": EVIL, "ports": EVIL},)),
    ("core.changelog_generator", "changelog_generator_tool", ({"action": "since_tag", "tag": EVIL},)),
    ("core.coverage_reporter", "coverage_reporter_tool", ({"action": "run", "path": EVIL, "test_path": EVIL},)),
    ("core.test_runner", "test_runner_tool", ({"action": "run", "path": EVIL, "framework": "pytest"},)),
    ("core.pentest_exploit", "detectar_ms08_067", (EVIL,)),
])
def test_no_shell_reads_what_others_wrote(ran, monkeypatch, module, name, args):
    import importlib
    mod = importlib.import_module(module)
    if module == "actions.terminal_agent":
        monkeypatch.setattr(mod, "IS_WIN", True)
    if module == "actions.app_installer":
        from actions import open_app
        monkeypatch.setattr(open_app, "open_app", lambda parameters, **k: ran.append(([parameters["app_name"]], False)) or "ok")
    getattr(mod, name)(*args)
    clean(ran)


def test_searching_a_file_never_runs_its_name(ran, monkeypatch, tmp_path):
    from actions import super_search as s
    monkeypatch.setattr(s, "_OS", "Windows")
    name = 'x" & calc & "'
    s._search_windows_index(name)
    s._search_powershell(name, path=str(tmp_path))
    s._search_content(name, path=str(tmp_path))
    before = len(ran)
    s._search_cmd(name, path=str(tmp_path))
    assert len(ran) == before
    s._search_cmd("nota", path=str(tmp_path))
    assert ran[-1][0].startswith('cmd /d /s /c "dir /s /b "')
    clean(ran)


def test_only_a_letter_is_a_drive():
    from actions.disk_wiper import _letter
    assert _letter("C:\\") == _letter("C") == "C"
    with pytest.raises(ValueError):
        _letter("C; calc")


def test_only_a_number_is_a_process(ran):
    from actions.ransomware_shield import _quarantine
    assert "número" in _quarantine({"pid": "1; calc"}) and ran == []


def test_the_commit_message_is_one_argument(ran, monkeypatch):
    from actions import dev_agent
    dev_agent._run_cmd(["git", "commit", "-m", EVIL], ".")
    dev_agent._run_cmd("git status --short", ".")
    assert clean(ran)[0][0] == ["git", "commit", "-m", EVIL] and ran[1][0] == ["git", "status", "--short"]
    assert "Error" in dev_agent._rewrite_git_history("a@b.c", 'x"; calc; "', "")


def test_the_steps_of_a_plan_ask_the_gate(ran, monkeypatch):
    from actions import auto_agent
    from core import agent_architecture as aa
    asked = []
    monkeypatch.setattr(aa, "_permission_denied", lambda name, params: asked.append((name, params)) or "[DENEGADO]")
    for step in ({"tool_to_use": "shell", "parameters": {"command": "calc"}}, {"tool_to_use": "python", "parameters": {"code": "1"}}):
        assert auto_agent._run_step(step) == {"success": False, "output": "[DENEGADO]"}
    assert len(asked) == 2 and ran == []


@pytest.mark.parametrize("target", ["192.168.56.5 & calc", "192.168.56.5;calc", "192.168.56.evil.example", "192.168.560.1", "-iL", ""])
def test_the_lab_only_takes_a_machine_of_the_lab(ran, target):
    from core import pentest_exploit, pentest_lab
    assert not pentest_lab._scope_check(target) and not pentest_exploit._scope_ok(target)
    assert "DENEGADO" in pentest_lab._scan(target) and ran == []


def test_what_the_lab_runs_has_no_shell(ran, monkeypatch, tmp_path):
    from core import pentest_lab
    monkeypatch.setattr(pentest_lab, "_save_config", lambda cfg: None)
    monkeypatch.setattr(pentest_lab, "_save_report", lambda *a: "")
    monkeypatch.setattr(pentest_lab.shutil, "which", lambda name: name)
    words = tmp_path / "words & calc.txt"
    words.write_text("a")
    pentest_lab._scan("192.168.56.5", "80 & calc")
    pentest_lab._brute_force("192.168.56.5", "ssh & calc", str(words), "root & calc")
    pentest_lab._sniff("192.168.56.5", 1)
    assert len(ran) == 3 and all(isinstance(cmd, list) and not shell for cmd, shell in ran)
    assert "80 & calc" in ran[0][0] and str(words) in ran[1][0]


def test_the_preview_only_asks_for_the_browser_once(ran, desktop):
    from actions import vscode_controller
    vscode_controller._start_live_server("a folder", 5511)
    assert desktop == ["http://localhost:5511"] and len(ran) == 1
