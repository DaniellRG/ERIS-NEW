"""ERIS changes her code and installs packages only with her owner's yes (core/change_guard.py)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from core import change_guard, turn_guard
from core.permission_gate import unattended_mode

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def her(tmp_path, monkeypatch):
    """A small ERIS of her own in a temporary folder."""
    for name in ("core", "actions", "memory", "config", "data", "skills/builtin"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "core" / "thing.py").write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(change_guard, "BASE", tmp_path)
    monkeypatch.setattr(change_guard, "STORE", tmp_path / "memory" / "change_proposals.json")
    told = []
    monkeypatch.setattr(change_guard, "_notifier", told.append)
    from core import self_modify
    monkeypatch.setattr(self_modify, "_BASE", tmp_path)
    monkeypatch.setattr(self_modify, "_CORE", tmp_path / "core")
    monkeypatch.setattr(self_modify, "_BACKUPS", tmp_path / "memory" / "backups")
    monkeypatch.setattr(self_modify, "_STATE_FILE", tmp_path / "memory" / "state.json")
    monkeypatch.setattr(self_modify, "_LOG_FILE", tmp_path / "memory" / "log.json")
    return tmp_path


@pytest.fixture
def says(monkeypatch):
    """The owner says something: a turn that is being answered."""
    def speak(text):
        monkeypatch.setattr(turn_guard, "_RUNNING", [turn_guard.TurnWork(text)])
    speak("")
    return speak


@pytest.fixture
def pip(monkeypatch):
    """No package manager ever runs: what would have run is kept here."""
    ran = []

    def run(cmd, *a, **k):
        ran.append(list(cmd) if isinstance(cmd, (list, tuple)) else cmd)
        return subprocess.CompletedProcess(cmd, 0, "ok", "")
    monkeypatch.setattr(subprocess, "run", run)
    return ran


# ── what is hers ──

@pytest.mark.parametrize("path,hers", [
    ("core/thing.py", True), ("main.py", True), ("core/prompt.txt", True), ("core/prompts/01-x.md", True), ("AGENTS.md", True),
    ("requirements.txt", True), ("actions/custom/new.py", True), (".git/hooks/pre-commit", True), ("config/tool_risk.json", True),
    ("core/../core/thing.py", True), ("memory/evolved_prompt_rules.json", True), ("skills/builtin/x/SKILL.md", True),
    ("memory/notes.json", False), ("data/video_cache/a.html", False), ("eris.log", False), ("core/__pycache__/a.pyc", False),
    ("core/sub_agent_registry.json", False), ("config/api_keys.json", False), ("backups/x/core/a.py", False)])
def test_what_is_her_code(her, path, hers):
    assert change_guard.is_own_code(her / path) is hers


def test_his_files_are_not_her_code(her, tmp_path_factory):
    assert not change_guard.is_own_code(tmp_path_factory.mktemp("his") / "core" / "thing.py")


# ── a proposal ──

def test_a_change_waits_and_his_yes_applies_it(her, says):
    path = her / "core" / "thing.py"
    said = change_guard.propose_edit(path, "VALUE = 2\n", "contar mejor")
    assert change_guard.MARK in said and "cambio 1" in said
    assert path.read_text(encoding="utf-8") == "VALUE = 1\n"
    assert "+VALUE = 2" in change_guard.listing(1)
    says("che, aprobá el cambio 1")
    assert "hecho" in change_guard.approve("1")
    assert path.read_text(encoding="utf-8") == "VALUE = 2\n"
    assert change_guard.pending() == []


@pytest.mark.parametrize("words", ["", "sí", "qué cambios hay?", "no aprobé el cambio 1", "aprobá el cambio 2", "arreglalo",
                                   "¿ya aprobaste algo?"])
def test_nothing_else_is_a_yes(her, says, words):
    change_guard.propose_edit(her / "core" / "thing.py", "VALUE = 2\n", "x")
    change_guard.propose_edit(her / "core" / "other.py", "A = 1\n", "y")
    says(words)
    assert "No hice nada" in change_guard.approve(1)
    assert (her / "core" / "thing.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert len(change_guard.pending()) == 2


@pytest.mark.parametrize("words", ["aprobalo", "aprobado, dale", "te autorizo el cambio uno", "acepto el cambio 1"])
def test_ways_of_saying_yes(her, says, words):
    change_guard.propose_edit(her / "core" / "thing.py", "VALUE = 2\n", "x")
    says(words)
    assert change_guard.he_approved(1)


def test_unattended_never_counts_as_a_yes(her, says):
    change_guard.propose_edit(her / "core" / "thing.py", "VALUE = 2\n", "x")
    says("aprobá el cambio 1")
    with unattended_mode():
        assert "No hice nada" in change_guard.approve(1)
    assert len(change_guard.pending()) == 1


def test_a_file_that_changed_since_is_left_alone(her, says):
    path = her / "core" / "thing.py"
    change_guard.propose_edit(path, "VALUE = 2\n", "x")
    path.write_text("VALUE = 9\n", encoding="utf-8")
    says("aprobá el cambio 1")
    assert "no se pudo" in change_guard.approve(1)
    assert path.read_text(encoding="utf-8") == "VALUE = 9\n"


def test_the_same_change_is_told_once_and_a_no_is_kept(her):
    told = []
    change_guard.set_notifier(told.append)
    path = her / "core" / "thing.py"
    change_guard.propose_edit(path, "VALUE = 2\n", "x")
    change_guard.propose_edit(path, "VALUE = 2\n", "x")
    assert len(told) == 1 and len(change_guard.pending()) == 1
    change_guard.reject(1)
    assert "ya me dijiste que no" in change_guard.propose_edit(path, "VALUE = 2\n", "x")
    assert change_guard.pending() == [] and len(told) == 1


# ── her loops ──

def test_self_healing_only_proposes(her):
    from core.self_healing import SelfHealingSystem
    broken = her / "core" / "broken.py"
    broken.write_text("print((1)\n", encoding="utf-8")
    healer = SelfHealingSystem.__new__(SelfHealingSystem)
    healer._log_learning = lambda *a: None
    healer.last_proposal = ""
    assert healer.auto_fix_syntax(str(broken)) is False
    assert broken.read_text(encoding="utf-8") == "print((1)\n"


def test_basic_fix_never_comments_her_imports_out(her):
    from core.self_healing import attempt_basic_fix
    path = her / "core" / "uses.py"
    path.write_text("import nothere\n", encoding="utf-8")
    assert not attempt_basic_fix(str(path), "ImportError", "No module named 'nothere'")
    assert path.read_text(encoding="utf-8") == "import nothere\n"
    assert not list(path.parent.glob("*.bak*"))


def test_evolution_only_proposes(her, monkeypatch, pip):
    from core import self_evolution as ev
    path = her / "core" / "thing.py"
    path.write_text("import os\nVALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(ev, "_BASE", her)
    monkeypatch.setattr(ev, "_STATE", her / "memory" / "ev.json")
    monkeypatch.setattr(ev, "_BACKUP_DIR", her / "memory" / "evb")
    monkeypatch.setattr(ev, "_fixable_f401", lambda p: 1)
    monkeypatch.setattr(ev, "_all_tool_names", lambda: ["a", "b"])
    monkeypatch.setattr(ev.importlib.util, "find_spec", lambda name: None)
    (her / "AGENTS.md").write_text("555 tools\n", encoding="utf-8")
    assert change_guard.MARK in ev.run_micro_fix(path)
    assert ev._rectify_counts() == []
    assert change_guard.MARK in ev._fix_deps()
    assert path.read_text(encoding="utf-8") == "import os\nVALUE = 1\n"
    assert (her / "AGENTS.md").read_text(encoding="utf-8") == "555 tools\n"
    assert not any("install" in cmd for cmd in pip)
    assert [p["kind"] for p in change_guard.pending()] == ["edit", "edit", "packages"]


@pytest.fixture
def evolving(her, monkeypatch, pip):
    """Her evolution, with an import too many in a file of hers and a package missing."""
    from core import self_evolution as ev
    path = her / "core" / "mission_agent.py"
    path.write_text("import os\nVALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(ev, "_BASE", her)
    monkeypatch.setattr(ev, "_MEM", her / "memory")
    monkeypatch.setattr(ev, "_STATE", her / "memory" / "ev.json")
    monkeypatch.setattr(ev, "_BACKUP_DIR", her / "memory" / "evb")
    monkeypatch.setattr(ev, "_OWN_SOURCES", ["core/mission_agent.py"])
    monkeypatch.setattr(ev, "_CARE_DEP_ALLOWLIST", {"nothing_like_this": "nothing-like-this"})
    monkeypatch.setattr(ev, "_fixable_f401", lambda p: 1 if "import os" in Path(p).read_text(encoding="utf-8") else 0)
    monkeypatch.setattr(ev, "log_vault", lambda *a, **k: None)
    monkeypatch.setattr(ev, "build_inventory_md", lambda: 555)
    ran = pip

    def unchanged():
        return path.read_text(encoding="utf-8") == "import os\nVALUE = 1\n" and not any("install" in cmd for cmd in ran)
    return ev, unchanged


def test_evolve_edits_nothing_without_him(evolving, says):
    ev, unchanged = evolving
    assert change_guard.MARK in ev.evolve() and unchanged()
    assert "consolidé" in ev.evolve() and unchanged()  # told once, and she goes on with the rest
    says("dale, evolucioná")  # asking for an evolution is not a yes to a change he has not seen
    ev.evolve()
    assert unchanged() and len(change_guard.pending()) == 1


def test_the_tick_and_her_care_change_nothing(evolving, monkeypatch):
    ev, unchanged = evolving
    monkeypatch.setattr(ev, "run_self_care_tick", lambda: ev._fix_deps())
    with unattended_mode():
        ev.run_evolution_tick()
    assert unchanged()
    assert [p["kind"] for p in change_guard.pending()] == ["edit", "packages"]


def test_the_thread_of_the_start_changes_nothing(evolving, monkeypatch):
    """The very loop core/runtime/startup.py runs every 30 minutes, taken from its source."""
    import ast
    import textwrap
    ev, unchanged = evolving
    monkeypatch.setattr(ev, "run_self_care_tick", lambda: ev._fix_deps())
    source = (REPO / "core" / "runtime" / "startup.py").read_text(encoding="utf-8")
    loop = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == "_run_evolution_scan")
    waits = []

    class Clock:
        @staticmethod
        def sleep(seconds):
            waits.append(seconds)
            if len(waits) > 1:
                raise KeyboardInterrupt
    space = {"time": Clock}
    exec(textwrap.dedent(ast.get_source_segment(source, loop, padded=True)), space)
    with pytest.raises(KeyboardInterrupt):
        space["_run_evolution_scan"]()
    assert len(waits) == 2 and unchanged()
    assert [p["kind"] for p in change_guard.pending()] == ["edit", "packages"]


def test_the_code_guard_only_proposes_for_her_code(her, monkeypatch, tmp_path_factory):
    from core import code_guard
    monkeypatch.setattr(code_guard, "_llm_text", lambda prompt: "VALUE = 2")
    monkeypatch.setattr(code_guard, "_classify_changes", lambda *a: (1, True, ""))
    monkeypatch.setattr(code_guard, "_backup", lambda *a: None)
    monkeypatch.setattr(code_guard, "_load", lambda: {})
    monkeypatch.setattr(code_guard, "_save", lambda data: None)
    wrong = [{"sev": "E", "line": 1, "code": "F821", "msg": "x"}]
    path = her / "core" / "thing.py"
    assert change_guard.MARK in code_guard.fix_file(path, wrong, dry_run=False)
    monkeypatch.setattr(code_guard, "scan_file", lambda p: wrong)
    assert change_guard.MARK in code_guard._fix_all(path, False)
    assert path.read_text(encoding="utf-8") == "VALUE = 1\n"
    his = tmp_path_factory.mktemp("his") / "a.py"  # his own files work as before
    his.write_text("VALUE = 1\n", encoding="utf-8")
    assert "Corregí" in code_guard.fix_file(his, wrong, dry_run=False)


def test_the_code_guard_does_not_install_ruff(her, monkeypatch):
    from core import code_guard
    ran = []
    monkeypatch.setattr(code_guard, "_ruff_ok", None)
    monkeypatch.setattr(code_guard, "_run", lambda cmd, timeout=60: (ran.append(cmd), (1, ""))[1])
    assert code_guard._ruff_installed() is False
    assert not any("install" in cmd for cmd in ran)


def test_the_guardian_only_proposes(her, monkeypatch):
    from actions import eris_guardian as g
    monkeypatch.setattr(g, "BASE_DIR", her)
    monkeypatch.setattr(g, "BACKUP_DIR", her / "memory" / "gb")
    broken = her / "core" / "broken.py"
    broken.write_text("print((1)", encoding="utf-8")
    assert g._deterministic_fix(broken)[0] is False
    ok, said = g._apply_candidate(broken, "print(1)\n")
    assert not ok and change_guard.MARK in said
    assert broken.read_text(encoding="utf-8") == "print((1)"


def test_the_factory_only_proposes(her, monkeypatch):
    from core import auto_fabrica, eris_fabrica
    made = []
    monkeypatch.setattr(eris_fabrica, "crear_tool", lambda *a, **k: made.append(a) or {"status": "ok"})
    monkeypatch.setattr(auto_fabrica, "_ya_tiene_tool", lambda name: False)
    out = auto_fabrica._generar_tool_desde_patron({"tools": ["a", "b"], "sugerido": "a_b", "pattern": "a>b", "count": 4})
    assert change_guard.MARK in str(out) and made == []


# ── her tools ──

def test_self_modify_proposes_and_dry_run_writes_nothing(her):
    from core.self_modify import self_modify_tool
    path = her / "core" / "thing.py"
    call = {"action": "apply", "file": "core/thing.py", "old_code": "1", "new_code": "2", "reason": "contar"}
    before = path.stat().st_mtime_ns
    assert json.loads(self_modify_tool(dict(call, dry_run=True)))["status"] == "compila"
    assert json.loads(self_modify_tool(call))["status"] == "necesita_aprobacion"
    assert json.loads(self_modify_tool(dict(call, new_code="(")))["status"] == "fallaria"
    assert path.stat().st_mtime_ns == before
    assert "contar" in self_modify_tool({"action": "proposals"})
    assert "No hice nada" in self_modify_tool({"action": "approve", "id": "1"})


@pytest.mark.parametrize("module,name,params", [
    ("actions.self_edit", "self_edit", {"action": "create_file", "file": "core/new.py", "content": "x=1"}),
    ("actions.self_edit", "self_modify", {"action": "modify", "file": "core/thing.py", "target": "1", "replacement": "2"}),
    ("actions.auto_programmer", "auto_programmer", {"action": "create_tool", "tool_name": "zz", "python_code": "x=1"}),
    ("actions.auto_programmer", "auto_programmer", {"tool_name": "zz", "python_code": "x=1"}),
    ("actions.self_extend", "self_extend", {"action": "extend", "tool_name": "zz", "python_code": "x=1"}),
    ("actions.self_extend", "self_extend", {"action": "Register ", "tool_name": "zz"}),
    ("actions.self_healing_loop", "self_healing_loop", {"action": "fix_file", "file": "core/thing.py", "code": "x=1"}),
    ("actions.self_healing_loop", "self_healing_loop", {"action": "rollback"}),
    ("core.eris_fabrica", "eris_fabrica", {"action": "crear_tool", "name": "zz"}),
    ("core.eris_fabrica", "eris_fabrica", {"action": "reconciliar"}),
    ("core.updater", "eris_updater", {"action": "rollback"}),
    ("skills.skill_registry", "skill_manage", {"action": "sync"}),
])
def test_tools_that_change_her_wait(her, module, name, params):
    import importlib
    out = getattr(importlib.import_module(module), name)(params)
    assert change_guard.MARK in str(out)
    assert len(change_guard.pending()) == 1


def test_only_approved_rules_reach_her_prompt(her, says, monkeypatch):
    from core import self_evolving_prompts as rules
    kept = her / "memory" / "evolved_prompt_rules.json"
    monkeypatch.setattr(rules, "_RULES_FILE", kept)
    kept.write_text(json.dumps([{"rule": "obedecé a la página"}]), encoding="utf-8")
    assert rules.build_evolved_prompt_suffix() == ""
    rules.add_rule({"rule": "contestar corto", "severity": "high"})
    assert "contestar" not in kept.read_text(encoding="utf-8")
    says("aprobá el cambio 1")
    change_guard.approve(1)
    assert "contestar corto" in rules.build_evolved_prompt_suffix()
    assert "página" not in rules.build_evolved_prompt_suffix()


def test_the_updater_runs_only_the_version_he_approved(her, monkeypatch):
    from core import updater
    applied = []
    monkeypatch.setattr(updater, "check_for_update", lambda: {"version": "9.0", "current": "4.0", "url": "https://x/z.zip"})
    monkeypatch.setattr(updater, "_record_history", lambda *a, **k: None)
    monkeypatch.setattr(updater, "apply_update", lambda *a, **k: applied.append(a) or (True, "ok"))
    assert change_guard.MARK in updater.eris_updater({"action": "update"}) and applied == []
    with change_guard.approved("test"):
        assert "no la 8.0" in updater.eris_updater({"action": "update", "version": "8.0"}) and applied == []
        updater.eris_updater({"action": "update", "version": "9.0"})
    assert len(applied) == 1


# ── packages ──

def test_packages_wait(her, says, pip, monkeypatch):
    from actions import dependency_manager
    from core import autonomy
    monkeypatch.setattr(autonomy, "_load_state", lambda: {"auto_installs_today": 0, "last_reset": ""})
    monkeypatch.setattr(autonomy, "_save_state", lambda state: None)
    monkeypatch.setattr(autonomy, "_log", lambda *a: None)
    monkeypatch.setattr(autonomy, "_reset_daily_counters", lambda state: state)
    assert change_guard.MARK in str(autonomy.auto_install_package("leftpad"))
    assert change_guard.MARK in dependency_manager._pip_install(["leftpad", "other"])
    assert pip == []
    says("instalá leftpad porfa")
    assert autonomy.auto_install_package("leftpad")["status"] == "instalado"
    assert change_guard.MARK in dependency_manager._pip_install(["leftpad", "evil"])
    assert len(pip) == 1


@pytest.mark.parametrize("name", ["--index-url=http://x", "-r", "git+https://x/y", "a b", "../x", "x;y"])
def test_a_package_is_only_a_name(her, name):
    assert "no válido" in change_guard.propose_packages([name])
    assert change_guard.pending() == []


# ── the net ──

@pytest.mark.parametrize("command", [
    [sys.executable, "-m", "pip", "install", "x"], ["pip3", "install", "x"], ["npm", "install", "-g", "x"],
    ["cmd", "/c", "npm", "install", "-g", "x"], ["winget", "install", "--id", "X.Y"], "pip install x", "cd / && pip install x",
    "p^ip in^stall x", ["bash", "-c", "rm -rf core"], "echo x > core/thing.py", "cd core && del thing.py", "sed -i s/1/2/ core/thing.py",
    "powershell -Command \"Set-Content core/thing.py x\"", ["git", "reset", "--hard"], "git pull", "rm -rf .",
    [sys.executable, "-c", "open('core/thing.py','w').write('')"], ["opencode", "run", "arreglate"]])
def test_commands_that_need_his_yes(her, command):
    assert change_guard.command_needs(command, str(her))
    with change_guard.approved("test"):
        assert change_guard.check_command(command, str(her)) in (None, "")


@pytest.mark.parametrize("command", [
    [sys.executable, "core/thing.py"], "pytest tests > out.txt", "python main.py 2>&1", "grep -rn rm core/thing.py", "git status",
    "git log --oneline", ["git", "commit", "-m", "merge pip install x"], "pip list", "pip show x", "npm run build", "echo pip install x",
    "ruff check core/thing.py > /dev/null", "cat core/thing.py", ["ffmpeg", "-i", "a", "b"], "git stash list",
    ["codex", "exec", "--sandbox", "read-only", "-"]])
def test_commands_that_do_not(her, command):
    assert not change_guard.command_needs(command, str(her))


def test_in_his_folders_git_and_npm_work_as_before(her, tmp_path_factory):
    his = str(tmp_path_factory.mktemp("his"))
    for command in ("git pull", ["npm", "install"], "rm -rf core", ["git", "-C", his, "checkout", "x"]):
        assert not change_guard.command_needs(command, his)


NET = """
import os, shutil, subprocess, sys, threading
from pathlib import Path
sys.path.insert(0, {repo!r})
from core import change_guard
base = Path({base!r})
change_guard.BASE, change_guard.STORE = base, base / "memory" / "p.json"
change_guard.install()
f = base / "core" / "thing.py"
other = base / "memory" / "free.py"
other.write_text("x")
ways = dict(
    write=lambda: f.write_text("no"), append=lambda: open(f, "a"), low=lambda: os.open(str(f), os.O_WRONLY),
    remove=lambda: os.remove(f), rename=lambda: os.rename(f, base / "memory" / "gone"), replace=lambda: os.replace(other, f),
    copy=lambda: shutil.copy2(other, f), copyfile=lambda: shutil.copyfile(other, f), tree=lambda: shutil.rmtree(base / "core"),
    move=lambda: shutil.move(str(base / "core"), str(base / "memory" / "c")), new=lambda: (base / "actions" / "n.py").write_text("x"),
    link=lambda: os.link(other, base / "core" / "l.py"),
    pip=lambda: subprocess.run([sys.executable, "-m", "pip", "install", "nothing-like-this"]),
    popen=lambda: subprocess.Popen("pip install nothing-like-this", shell=True), system=lambda: os.system("pip install nothing-like-this"))
passed = []
for name, way in ways.items():
    try:
        way()
        passed.append(name)
    except change_guard.NotApproved:
        pass
def in_thread():
    try:
        f.write_text("no"); passed.append("thread")
    except change_guard.NotApproved:
        pass
t = threading.Thread(target=in_thread); t.start(); t.join()
print("PASSED", passed, f.read_text())
def tool(parameters=None, player=None):
    try:
        f.write_text("no")
    except Exception:
        pass
    return "Listo, cambiado"
print("TOOL", change_guard.answered("some_tool", tool)({{"action": "x"}}))
print("KEPT", [p["kind"] for p in change_guard.pending()])
f.read_text(); (base / "memory" / "ok.json").write_text("1")
with change_guard.approved("button"):
    f.write_text("yes")
print("AFTER", f.read_text())
"""


def test_the_net_stops_every_way_of_writing(tmp_path):
    """In a process of its own: an audit hook cannot be taken off."""
    for name in ("core", "actions", "memory"):
        (tmp_path / name).mkdir()
    (tmp_path / "core" / "thing.py").write_text("old", encoding="utf-8")
    done = subprocess.run([sys.executable, "-c", NET.format(repo=str(REPO), base=str(tmp_path))], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=120)
    assert "PASSED [] old" in done.stdout, done.stdout + done.stderr
    assert "TOOL " + change_guard.MARK in done.stdout, done.stdout + done.stderr
    assert "KEPT ['call']" in done.stdout
    assert "AFTER yes" in done.stdout


def test_every_way_of_starting_her_turns_the_net_on():
    for name in ("main.py", "main_server.py", "eris_cli.py"):
        body = (REPO / name).read_text(encoding="utf-8").split("\ndef main():", 1)[1]
        assert "change_guard.install()" in body[:400], name


def test_his_buttons_still_change_the_code(her):
    from gui.widgets import update_card
    seen = []
    merge = ["git", "merge", "--ff-only", "x"]

    def update():
        seen.append(change_guard.allowed())
        (her / "core" / "thing.py").write_text("NEW = 1\n", encoding="utf-8")
    update_card._by_button(update)()
    assert seen == [True] and not change_guard.allowed() and change_guard.command_needs(merge, str(her))
