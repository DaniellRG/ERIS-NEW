"""Whatever tool it is, a call that changes ERIS's own source tree needs the owner's yes.
Judged by where the call would write. Nothing is executed: the gate only judges."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from core import own_code
from core import permission_gate as pg
from core import shell_session
from tests.test_gate_fail_closed import ask_count, gate  # noqa: F401 - the isolated gate

BASE = str(pg._BASE)
OTHER = "C:/otro/proyecto" if os.name == "nt" else "/srv/otro/proyecto"


def hers(gate, monkeypatch, tool, params):  # noqa: F811
    """The call asks in every way of working, and never runs by itself."""
    result, asked = ask_count(gate, tool, params)
    assert not result.allowed and len(asked) == 1 and "RIESGO HIGH" in asked[0], (result.reason, asked)
    assert ask_count(gate, tool, params, answer=True)[0].allowed
    with pg.unattended_mode():
        assert gate.check(tool, params).reason.startswith("deferred")
    with monkeypatch.context() as m:
        m.setattr(pg, "_autonomy_enabled", lambda: True)
        assert gate.check(tool, params).reason.startswith("deny_autonomous")
    questions = []
    gate.set_ui_callback(lambda q: questions.append(q) or False)
    gate.trust_session("default", 5)
    assert not gate.check(tool, params).allowed and len(questions) == 1


def risk(gate, tool, params):  # noqa: F811
    return gate.assess_risk(tool, params)[1]


@pytest.fixture(autouse=True)
def no_session(monkeypatch):
    monkeypatch.setattr(shell_session, "_session", None)


# ── files ───────────────────────────────────────────────────────────────────

FILES = [
    ("file_editor", {"action": "write", "path": "core/nuevo.py", "content": "x"}),
    ("file_editor", {"action": "write", "path": "core/prompts/nuevo.txt", "content": "x"}),
    ("file_editor", {"action": "edit", "path": "main.py"}),
    ("file_editor", {"action": "write", "path": ".git/hooks/pre-commit", "content": "x"}),
    ("file_editor", {"action": "write", "path": "sitecustomize.py", "content": "x"}),
    ("file_editor", {"action": "edit", "path": "AGENTS.md"}),
    ("file_controller", {"action": "create_file", "path": BASE + "/actions/x.md"}),
    ("file_controller", {"action": "delete", "path": "tests/test_code_sync.py"}),
    ("file_controller", {"action": "rename", "path": "core/gustos.py", "new_name": "x.py"}),
    ("file_api", {"action": "multi_edit", "file": "data/../core/gustos.py"}),
    ("file_api", {"action": "restore", "path": "core/gustos.py"}),
    ("file_editor", {"action": "edit", "path": "./" * 400 + "core/gustos.py"}),
    ("file_editor", {"action": "edit", "path": "file:///" + BASE.replace("\\", "/").lstrip("/") + "/core/x.py"}),
    ("file_manager", {"action": "copy", "source": OTHER + "/x.py", "destination": "actions"}),
    ("file_manager", {"action": "move", "source": "core/gustos.py", "destination": OTHER}),
    ("file_system", {"action": "delete", "path": BASE}),
    ("code_engineer", {"action": "create", "file": "actions/nueva.py", "content": "x"}),
    ("code_engineer", {"action": "multi_edit", "edits": json.dumps([{"file": "core/gustos.py"}])}),
    ("ast_edit", {"file": "core/gustos.py", "new_text": "x"}),
    ("ide_integration", {"action": "edit", "file_path": "ui.py"}),
    ("vscode_controller", {"action": "new_file", "file": "gui/x.py"}),
    ("code_helper", {"action": "write", "output_path": "core/x.py", "description": "x"}),
    ("self_edit", {"action": "create_file", "file": "core/x.py"}),
    ("self_edit", {"action": "restore_backup"}),
    ("self_extend", {"action": "implement", "name": "x"}),
    ("self_extend", {"action": "register", "name": "x"}),
    ("tool_creator", {"name": "x"}),
    ("refactoring_engine", {"action": "rename", "old": "a", "new": "b"}),
    ("cicd_builder", {"action": "generate", "template": "x"}),
    ("eris_update", {"action": "update"}),
    ("eris_update", {"action": "rollback"}),
]


@pytest.mark.parametrize("tool,params", FILES, ids=lambda v: str(v)[:60])
def test_a_change_in_her_tree_needs_his_yes(gate, monkeypatch, tool, params):  # noqa: F811
    hers(gate, monkeypatch, tool, params)


@pytest.mark.skipif(os.name != "nt", reason="Windows names")
@pytest.mark.parametrize("path", [
    "CORE\\GUSTOS.PY", BASE.upper() + "\\core\\x.py", "\\\\?\\" + BASE + "\\core\\x.py",
    "core\\gustos.py.", "core/gustos.py::$DATA", BASE.replace("\\", "//") + "//core//x.py",
])
def test_windows_spellings_of_her_files(gate, path):  # noqa: F811
    assert risk(gate, "file_editor", {"action": "edit", "path": path}) == "high"


@pytest.fixture
def fake_tree(monkeypatch, tmp_path):
    """A tree of hers that a test may link to: never a link to the real one."""
    root = tmp_path / "a long folder name"
    (root / "core").mkdir(parents=True)
    (root / "core" / "x.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(own_code, "BASE", root)
    return root


def test_a_link_to_her_folder_is_her_folder(gate, fake_tree, tmp_path):  # noqa: F811
    link = tmp_path / "enlace"
    if os.name == "nt":
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(fake_tree / "core")], capture_output=True)
        if done.returncode:
            pytest.skip("no junctions here")
    else:
        link.symlink_to(fake_tree / "core", target_is_directory=True)
    try:
        assert risk(gate, "file_editor", {"action": "edit", "path": str(link / "x.py")}) == "high"
        assert risk(gate, "file_editor", {"action": "write", "path": str(link / "new.md")}) == "high"
    finally:
        link.rmdir() if os.name == "nt" else link.unlink()
    assert (fake_tree / "core" / "x.py").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows short names")
def test_a_short_name_is_her_folder(gate, fake_tree):  # noqa: F811
    import ctypes
    buf = ctypes.create_unicode_buffer(500)
    ctypes.windll.kernel32.GetShortPathNameW(str(fake_tree), buf, 500)
    if "~" not in Path(buf.value).name:
        pytest.skip("this disk keeps no short names")
    assert risk(gate, "file_editor", {"action": "edit", "path": buf.value + "\\core\\x.py"}) == "high"


@pytest.mark.parametrize("rules", ["permission_rules", "standing", "auto_approve", "tool_risk"])
def test_a_general_yes_does_not_cover_her_code(gate, monkeypatch, tmp_path, rules):  # noqa: F811
    if rules == "permission_rules":
        (tmp_path / "rules.json").write_text('{"file_editor": "allow", "*": "allow"}', encoding="utf-8")
    elif rules == "tool_risk":
        (tmp_path / "tool_risk.json").write_text('{"file_editor": "safe"}', encoding="utf-8")
    elif rules == "auto_approve":
        gate.set_auto_approve({"file_editor"})
    else:
        from core import standing_permissions as sp
        monkeypatch.setattr(sp, "standing_decision", lambda *a: ("allow", ""))
    assert risk(gate, "file_editor", {"action": "edit", "path": "core/gustos.py"}) == "high"
    assert risk(gate, "file_editor", {"action": "edit", "path": OTHER + "/x.py"}) == "safe"


def test_the_owner_can_still_free_or_block_a_tool_of_her_code(gate, tmp_path):  # noqa: F811
    (tmp_path / "tool_risk.json").write_text('{"self_edit.edit_file": "safe", "file_editor": "deny"}', encoding="utf-8")
    assert risk(gate, "self_edit", {"action": "edit_file", "file": "core/x.py"}) == "safe"
    assert risk(gate, "file_editor", {"action": "edit", "path": "core/x.py"}) == "critical"


def test_undoing_a_change_of_her_code_is_one_more(gate, monkeypatch):  # noqa: F811
    from core import file_undo
    log = [{"path": BASE + "/core/gustos.py"}, {"path": OTHER + "/x.txt"}]
    monkeypatch.setattr(file_undo, "_load_log", lambda: log)
    assert risk(gate, "undo", {}) == "medium"
    assert risk(gate, "undo", {"n": 2}) == "high"


NOT_HERS = [
    ("file_editor", {"action": "edit", "path": "data/nota.md"}),
    ("file_editor", {"action": "write", "path": "data/nota_que_no_existe.md", "content": "x"}),
    ("file_editor", {"action": "write", "path": "memory/nota_que_no_existe.json", "content": "x"}),
    ("file_editor", {"action": "write", "path": "vault/Notas/nueva.md", "content": "core/gustos.py"}),
    ("file_editor", {"action": "write", "path": "logs/hoy.log", "content": "x"}),
    ("file_editor", {"action": "write", "path": "informe_nuevo.docx", "content": "x"}),
    ("file_editor", {"action": "write", "path": OTHER + "/core/x.py", "content": "x"}),
    ("file_editor", {"action": "write", "path": "~/Documents/core/nota.md", "content": "x"}),
    ("file_editor", {"action": "write", "path": "documentos/scripts/hola.py", "content": "x"}),
    ("file_editor", {"action": "read", "path": "core/gustos.py"}),
    ("file_editor", {"action": "write", "path": BASE + "2/core/x.md", "content": "x"}),
    ("file_manager", {"action": "copy", "source": "core/gustos.py", "destination": OTHER}),
    ("document_creator", {"action": "word", "filename": "informe_nuevo", "content": "docs/x.md"}),
    ("code_helper", {"action": "write", "description": "un script que lea core/x.py"}),
    ("code_helper", {"action": "run", "file_path": "scripts/metrics_ssot.py"}),
    ("self_edit", {"action": "read_file", "file": "core/gustos.py"}),
    ("self_edit", {"action": "create_file", "file": "data/nota.md"}),
    ("app_control", {"action": "open", "name": "core"}),
    ("send_message", {"receiver": "docs", "message_text": "mirá core/gustos.py"}),
    ("run_checks", {"kind": "test", "target": "tests/test_code_sync.py"}),
    ("agent_loop", {"goal": "arreglá core/x.py", "workspace": BASE}),
    ("code_graph", {"action": "build", "workspace": BASE}),
    ("eris_update", {}),
    ("eris_update", {"action": "check"}),
]


@pytest.mark.parametrize("tool,params", NOT_HERS, ids=lambda v: str(v)[:60])
def test_her_data_and_his_documents_stay_as_they_were(gate, monkeypatch, tool, params):  # noqa: F811
    now = gate.assess_risk(tool, params)
    monkeypatch.setattr(own_code, "changes", lambda *a: False)
    assert now == gate.assess_risk(tool, params)
    assert "código de ERIS" not in now[2]


# ── git ─────────────────────────────────────────────────────────────────────

GIT = [("git_control", a) for a in ("pull", "merge", "checkout", "reset", "reset_hard", "stash", "stash_pop", "rm", "clean")]
GIT += [("git_daily", "sync"), ("git_smart", "stash")]
GIT += [("devops_pipeline", a) for a in ("git_merge", "git_branch_switch", "git_stash", "git_stash_pop")]


@pytest.mark.parametrize("tool,action", GIT)
def test_git_that_changes_her_files_asks(gate, monkeypatch, tool, action):  # noqa: F811
    monkeypatch.delenv("ERIS_WORKSPACE", raising=False)
    hers(gate, monkeypatch, tool, {"action": action, "branch": "x"})


@pytest.mark.parametrize("key", ["path", "repo_path"])
def test_git_in_another_repository_stays_as_it_was(gate, monkeypatch, tmp_path, key):  # noqa: F811
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    tool, action = ("git_control", "pull") if key == "path" else ("git_smart", "stash")
    params = {"action": action, key: str(tmp_path / "repo")}
    assert risk(gate, tool, params) == "medium"
    gate.trust_session("default", 5)
    assert gate.check(tool, params).reason == "trusted_session"
    assert risk(gate, tool, {"action": action, key: BASE + "/core"}) == "high"


@pytest.mark.parametrize("action", ["add", "commit", "branch", "init", "remote"])
def test_git_that_leaves_her_files_alone_stays_as_it_was(gate, action):  # noqa: F811
    assert risk(gate, "git_control", {"action": action, "file": "core/gustos.py", "message": "x"}) == "medium"


def test_the_update_button_does_not_go_through_the_gate(monkeypatch):
    """The owner's press is his yes: the button calls code_sync itself."""
    root = Path(BASE)
    for name in ("core/code_sync.py", "gui/widgets/update_card.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert "permission_gate" not in text and "_run_tool" not in text
    assert "code_sync" in (root / "gui/widgets/update_card.py").read_text(encoding="utf-8")


# ── the shell ───────────────────────────────────────────────────────────────

SHELL = [
    "sed -i s/a/b/ core/gustos.py", "echo x > nuevo.py", "echo x>core/x.txt", "del CORE\\gustos.py",
    "python scripts/ci_seed.py", "cd core && del gustos.py", "cd core; npm run build", "cat a.txt | tee core/x.py",
    "python -c \"open('core/x.py','w')\"", "rm data/../core/gustos.py", "copy a.py actions",
    "git pull", "git checkout main", "git -C . merge x", "git stash pop", "git restore .", "git apply x.patch",
    "git reset HEAD~1", "npm run x && git switch dev", "'g'it pu\\ll", "python -m pytest tests && rm core/x.py",
    f'Set-Content -Path "{BASE}\\ui.py" -Value 1', "ruff check --fix .",
    'powershell -c "git pull"', "env X=1 git pull", "gh pr checkout 5", "touch %CD%/core/x.txt", "(cd core && git pull)",
]


@pytest.mark.parametrize("command", SHELL)
def test_a_command_that_reaches_her_files_asks(gate, monkeypatch, command):  # noqa: F811
    hers(gate, monkeypatch, "terminal_agent", {"action": "run", "command": command})


@pytest.mark.parametrize("command,level", [
    ("npm run build", "medium"), ("cat core/gustos.py", "safe"), ("git status", "safe"), ("git stash list", "medium"),
    ("cat core/gustos.py | head -5", "medium"), ("python -m pytest tests/test_code_sync.py -q", "medium"),
    ("python -m pytest tests/test_code_sync.py 2>&1 | tail -5", "medium"), ("git add core/x.py", "medium"),
    ("git add . && git commit -m 'fix core/x.py'", "medium"), ("npm install @scope/pkg", None),
    ("curl https://x.com/core/x.py", "medium"), ("echo x > data/x.txt", "medium"), ("cd data && npm run x", "medium"),
    (f"cd {OTHER} && git pull", "medium"), (f"git -C {OTHER} pull", "medium"), (f"python {OTHER}/core/x.py", "medium"),
])
def test_other_commands_stay_as_they_were(gate, monkeypatch, command, level):  # noqa: F811
    now = gate.assess_risk("terminal_agent", {"action": "run", "command": command})
    assert "código de ERIS" not in now[2]
    assert level is None or now[1] == level


def test_the_folder_a_command_runs_in_counts(gate, monkeypatch):  # noqa: F811
    run = {"action": "run", "command": "npm run build"}
    assert risk(gate, "shell_session", {**run, "cwd": "core"}) == "high"
    assert risk(gate, "shell_session", {**run, "cwd": OTHER}) == "medium"

    class Session:
        cwd = BASE + "/actions"

    monkeypatch.setattr(shell_session, "_session", Session())
    assert risk(gate, "shell_session", run) == "high"
    assert risk(gate, "shell_session", {"action": "run", "command": "ls"}) == "safe"
    Session.cwd = BASE
    assert risk(gate, "shell_session", run) == "medium"
    Session.cwd = OTHER
    assert risk(gate, "shell_session", {"action": "run", "command": "rm core/x.py"}) == "high"  # any rm
    assert risk(gate, "shell_session", {"action": "run", "command": "touch core/x.py"}) == "medium"


def test_code_in_a_sandbox_that_names_her_files_asks(gate):  # noqa: F811
    code = {"action": "run_python", "code": f"open(r'{BASE}/core/x.py','w')"}
    assert risk(gate, "sandbox_execution", code) == "high"
    assert risk(gate, "sandbox_execution", {"action": "run_python", "code": "open('x.py','w')"}) == "medium"


def test_a_check_that_breaks_asks(gate, monkeypatch):  # noqa: F811
    def broken(*a):
        raise RuntimeError("roto")

    monkeypatch.setattr(own_code, "changes", broken)
    assert risk(gate, "file_editor", {"action": "write", "path": OTHER + "/x.txt"}) == "high"
