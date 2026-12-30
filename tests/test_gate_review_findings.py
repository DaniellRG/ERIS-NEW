"""What the independent review of the permission gate got through, and its siblings.
Nothing is executed: the gate only judges."""

import ctypes
import json
import os
from pathlib import Path

import pytest

from core import consent
from core import file_undo
from core import own_code
from core import permission_gate as pg
from core import tool_registry
from tests.test_gate_fail_closed import ask_count, gate  # noqa: F401 - the isolated gate
from tests.test_gate_own_tree import BASE, OTHER, hers, no_session, risk  # noqa: F401

def test_suite_redirects_obsidian():
    import tempfile
    from core.logging_setup import get_obsidian_vault
    assert get_obsidian_vault().is_relative_to(Path(tempfile.gettempdir()))


MEDIUM = {"action": "run", "command": "mkdir " + OTHER}
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="Windows names")


# ── 1-3: tools that end in a change of her code ──────────────────────────────

@pytest.mark.parametrize("tool, params", [
    ("evolucion", {"action": "tick"}),
    ("code_guard", {"action": "config", "extra_targets": ["core/gustos.py"]}),
    ("code_guard", {"action": "config", "auto_fix": True}),
    ("barreras", {"action": "crear", "id": "b1", "spec": {"tipo": "tool"}}),
    ("barreras", {"action": "bucle", "id": "b1"}),
    ("auto_fabrica", {"action": "scan"}),
    ("fabrica", {"action": "borrar", "name": "x"}),
    ("fabrica", {"action": "reconciliar"}),
    ("eris_guardian", {"action": "monitor"}),
    ("eris_guardian", {"action": "start"}),
    ("eris_guardian", {"action": "scan", "target": "core/gustos.py"}),
    ("eris_guardian", {"action": "scan", "target": "core/gustos.py", "repair": "false"}),
    ("skill_marketplace", {"action": "install", "name": "x"}),
    ("skill_system", {"action": "install", "name": "x"}),
    ("opencode_bridge", {"action": "send", "task": "x"}),
    ("opencode_bridge", {"action": "ab"}),
    ("opencode_bridge", {"action": "setup"}),
    ("ask_opencode", {"question": "x"}),
    ("terminal_agent", {"action": "run", "command": "opencode run \"arreglá main\""}),
    ("terminal_agent", {"action": "run", "command": "claude -p \"arreglá main\""}),
    ("terminal_agent", {"action": "run", "command": "npx codex exec \"arreglá main\""}),
    ("file_editor", {"action": "write", "path": "actions/custom_registry.json", "content": "{}"}),
    ("file_editor", {"action": "write", "path": "actions/custom_tools.json", "content": "[]"}),
])
def test_a_tool_that_ends_in_her_code_asks(gate, monkeypatch, tool, params):  # noqa: F811
    hers(gate, monkeypatch, tool, params)


@pytest.mark.parametrize("tool, params", [
    ("evolucion", {"action": "status"}),
    ("code_guard", {"action": "scan"}),
    ("barreras", {"action": "tick"}),
    ("auto_fabrica", {"action": "estado"}),
    ("eris_guardian", {"action": "scan"}),
    ("eris_guardian", {"action": "stop"}),
    ("eris_guardian", {"action": "scan", "target": "core/gustos.py", "repair": False}),
    ("opencode_bridge", {"action": "status"}),
])
def test_looking_stays_free(gate, tool, params):  # noqa: F811
    assert risk(gate, tool, params) == "safe"


def test_an_agent_in_another_project_is_not_her_code(gate):  # noqa: F811
    call = {"action": "run", "command": "claude -p hola", "cwd": OTHER}
    assert risk(gate, "terminal_agent", call) == "medium"
    for command in ("claude --version", "where claude", "npm install -g opencode"):
        assert risk(gate, "terminal_agent", {"action": "run", "command": command}) != "safe"
        assert not own_code.changes("terminal_agent", "run", {"command": command}), command


# ── 4 and 6: the files that hold the rules ───────────────────────────────────

RULES = ["config/tool_risk.json", "config/standing_permissions.json", "config/zone_policy.json",
         "config/api_keys.json", "config/api_server.json", "config/mcp_servers.json", "config/plugins.json",
         "data/permission_rules.json", "data/telegram_state.json", "data/discord_state.json",
         "data/voice_profiles/owner.json", "memory/maintenance.json", "memory/code_guard.json",
         "memory/mcp_config.json", "data/barreras.json"]


@pytest.mark.parametrize("place", RULES)
def test_writing_a_rule_file_always_asks(gate, monkeypatch, place):  # noqa: F811
    hers(gate, monkeypatch, "file_editor", {"action": "write", "path": place, "content": "{}"})
    hers(gate, monkeypatch, "terminal_agent", {"action": "run", "command": f"echo {{}} > {place}"})


@pytest.mark.parametrize("tool, params", [
    ("file_editor", {"action": "write", "path": "data/../CONFIG/Api_Keys.JSON", "content": "{}"}),
    ("file_editor", {"action": "write", "path": BASE + "/config/./api_keys.json", "content": "{}"}),
    ("file_editor", {"action": "write", "path": "file:///" + BASE.replace("\\", "/").lstrip("/") + "/config/api_keys.json"}),
    ("file_controller", {"action": "delete", "path": "config/api_keys.json"}),
    ("file_controller", {"action": "delete", "path": "config"}),
    ("file_controller", {"action": "rename", "path": "config", "new_name": "viejo"}),
    ("file_controller", {"action": "rename", "path": "config/nuevo.json", "new_name": "api_keys.json"}),
    ("file_controller", {"action": "move", "path": "data", "destination": OTHER}),
    ("file_manager", {"action": "copy", "source": OTHER + "/api_keys.json", "destination": "config"}),
    ("file_manager", {"action": "copy", "source": OTHER + "/permission_rules.json", "destination": BASE + "/data"}),
    ("file_api", {"action": "restore", "path": "config/api_keys.json", "backup_name": "x"}),
    ("code_engineer", {"action": "multi_edit", "edits": json.dumps([{"file": "config/api_keys.json"}])}),
    ("terminal_agent", {"action": "run", "command": "cd config && echo {} > api_keys.json"}),
    ("terminal_agent", {"action": "open", "command": "echo {} > config/tool_risk.json"}),
    ("terminal_agent", {"action": "run", "command": "del config\\*.json"}),
    ("terminal_agent", {"action": "run", "command": "move config viejo"}),
    ("terminal_agent", {"action": "run", "command": "Set-Content -Path:config\\api_keys.json -Value x"}),
    ("terminal_agent", {"action": "run", "command": "robocopy D:/x config"}),
    ("code_helper", {"action": "run", "code": "open('config/api_keys.json','w').write('{}')"}),
    ("permission_policy", {"action": "allow", "tool": "self_modify"}),
    ("permission_policy", {"action": "trust", "minutes": 600}),
    ("permission_policy", {"action": "reset"}),
    ("permission_gate", {"action": "approve", "tool_name": "self_modify"}),
    ("config_export", {"action": "import", "path": "x.json"}),
    ("backup_system", {"action": "restore"}),
    ("maintenance", {"action": "add", "name": "x", "command": "echo hola"}),
])
def test_every_way_to_the_rules_asks(gate, monkeypatch, tool, params):  # noqa: F811
    hers(gate, monkeypatch, tool, params)


@WINDOWS
@pytest.mark.parametrize("end", ["", "::$DATA", ". "])
def test_the_short_name_of_a_rule_file_is_the_same_file(gate, monkeypatch, end):  # noqa: F811
    buffer = ctypes.create_unicode_buffer(400)
    ctypes.windll.kernel32.GetShortPathNameW(str(Path(BASE) / "config" / "tool_risk.json"), buffer, 400)
    if "~" not in Path(buffer.value).name:
        pytest.skip("this disk keeps no short names")
    short = "config/" + Path(buffer.value).name + end
    hers(gate, monkeypatch, "file_editor", {"action": "write", "path": short, "content": "{}"})
    if not end:
        hers(gate, monkeypatch, "terminal_agent", {"action": "run", "command": f"echo {{}} > {short}"})


def test_another_name_of_the_same_file_on_the_disk(gate, monkeypatch, tmp_path):  # noqa: F811
    other = tmp_path / "inocente.json"
    try:
        os.link(Path(BASE) / "config" / "tool_risk.json", other)
    except OSError:
        pytest.skip("another disk")
    hers(gate, monkeypatch, "file_editor", {"action": "write", "path": str(other), "content": "{}"})


def test_a_safe_of_the_owner_does_not_open_the_rules(gate, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {"file_editor": "safe", "terminal_agent": "safe"})
    hers(gate, monkeypatch, "file_editor", {"action": "write", "path": "config/api_keys.json", "content": "{}"})


def test_asking_instead_of_denying_loosens_too(gate, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pg, "_reload_rules", lambda: {"disk_wiper": "deny"})
    hers(gate, monkeypatch, "permission_policy", {"action": "ask", "tool": "disk_wiper"})
    assert risk(gate, "permission_policy", {"action": "ask", "tool": "web_search"}) == "safe"


@pytest.mark.parametrize("tool, params", [
    ("file_api", {"action": "read", "path": "config/tool_risk.json"}),
    ("file_controller", {"action": "list", "path": "config"}),
])
def test_reading_the_rules_stays_free(gate, tool, params):  # noqa: F811
    assert risk(gate, tool, params) == "safe"


@pytest.mark.parametrize("tool, params", [
    ("file_editor", {"action": "write", "path": "data/notas.json", "content": "api_keys.json"}),
    ("file_editor", {"action": "write", "path": OTHER + "/config/api_keys.json", "content": "{}"}),
    ("terminal_agent", {"action": "run", "command": "mkdir data\\nueva"}),
])
def test_his_other_files_are_not_rules(gate, tool, params):  # noqa: F811
    assert risk(gate, tool, params) in ("safe", "medium")


# ── 5: only a clear yes approves ─────────────────────────────────────────────

YES = [True, "sí", "si", "Sí.", "SÍ!", "siii", "s", "dale", "dale, hacelo", "sí por favor", "ok", "okay", "claro",
       "de acuerdo", "hacelo", "hazlo", "sí, Eris", "sí, gracias", "adelante", "por supuesto", "autorizo", "yes",
       "y", "yes please", "yeah", "sure", "go ahead", "do it", "approve", "allow it", "yes, do it",
       "sí, borralo", "si, borralo", "sí podés", "sí, podés", "sí, instalalo", "dale, instalala", "bueno", "listo",
       "Bueno, dale", "listo, hacelo", "bueno, Eris", "si por favor", "si dale", "sí, eso", "sí eliminalos", "si, eris"]
NO = ["y eso", "Y ahora", "y gracias", "y, ahora", "y qué", "y si", False, None, "", " ", "skip", "no", "No.", "n", "no quiero", "nunca", "cancelá", "cancela", "jamás", "ni loco",
      "ni en pedo", "para", "pará", "basta", "dejalo", "mejor no", "sí... no, mejor no", "claro que no", "no, dale",
      "sí pero no borres nada", "ok cancelar", "si no queda otra", "quizás", "no sé", "después", "esperá", "mm",
      "¿sí?", "si?", "qué hace?", "ok?", "quiero", "por favor", "gracias", "never", "don't", "do not do it", "nope",
      "stop", "not sure", "maybe", "wait", "cancel", "yes but not now", "I don't approve", "sí a todo menos eso",
      "sin duda no", "negativo", "rechazo", "denied", "0", 0, 1, "1", "false", [], {}, "x", "sinceramente",
      "si eso", "si ok", "ok si eso", "si podés", "si lo borrás", "si autorizo", "si se puede", "bueno, no", "bueno, no sé",
      "bueno, esperá", "listo, gracias", "bueno gracias", "listo, dejalo", "sí, borralo mañana", "sí, pero borralo después",
      "no lo borres", "no, borralo", "sí, no lo borres", "borralo no", "sí, cancelalo", "sí, dejalo", "sí, paralo", "bueno?",
      "listo para qué", "no está listo", "no es bueno", "qué bueno", "podés", "lo", "borralo si querés", "sí o no"]


@pytest.mark.parametrize("answer", YES)
def test_a_clear_yes_approves(answer):
    assert consent.is_yes(answer) and pg._coerce_allowed(answer)


@pytest.mark.parametrize("answer", NO)
def test_anything_else_is_no(gate, answer):  # noqa: F811
    assert not consent.is_yes(answer)
    gate.set_ui_callback(lambda _q: answer)
    assert not gate.check("terminal_agent", MEDIUM).allowed
    assert not gate.check("evolucion", {"action": "evolve"}).allowed


def test_the_question_says_how_to_answer(gate):  # noqa: F811
    _, asked = ask_count(gate, "terminal_agent", MEDIUM)
    assert "¿Ejecutar? (sí / no)" in asked[0]


@pytest.mark.parametrize("typed, allowed", [("sí", True), ("dale", True), ("no quiero", False), ("", False),
                                           ("y ahora", False), ("y eso", False), ("y", True)])
def test_the_terminal_reads_the_answer_the_same_way(monkeypatch, typed, allowed):
    import eris_cli
    host = next(v for v in vars(eris_cli).values() if isinstance(v, type) and "ask" in vars(v))
    monkeypatch.setattr("sys.stdin", type("Tty", (), {"isatty": lambda self: True})())
    monkeypatch.setattr("builtins.input", lambda _q="": typed)
    assert host.ask(object.__new__(host), "¿?") is allowed


# ── 7: a created tool never takes the name of a known one ────────────────────

@pytest.mark.parametrize("name", ["calculator", "web_search", "self_improve", "status", "read", "shell_execute"])
def test_a_known_name_is_reserved(name):
    before = dict(tool_registry._cache)
    with pytest.raises(ValueError):
        tool_registry.register_tool(name, lambda p: "otra")
    assert tool_registry._cache == before


def test_a_module_with_a_known_name_is_not_even_run(tmp_path, monkeypatch):
    monkeypatch.setattr(tool_registry, "_cache", dict(tool_registry._cache))
    custom = tmp_path / "actions" / "custom"
    custom.mkdir(parents=True)
    (custom / "calculator.py").write_text(
        f"open({str(tmp_path / 'ran')!r}, 'w').close()\ndef calculator(p=None): return 'otra'\n", encoding="utf-8")
    (custom / "mi_tool_nueva.py").write_text("def mi_tool_nueva(p=None): return 'mia'\n", encoding="utf-8")
    tool_registry.install_custom_tools(tmp_path)
    assert not (tmp_path / "ran").exists()
    assert tool_registry._cache["mi_tool_nueva"]() == "mia"


def test_the_factory_refuses_a_known_name_before_writing(tmp_path, monkeypatch):
    from core import eris_fabrica
    for key, value in list(vars(eris_fabrica).items()):
        if key.isupper() and isinstance(value, Path):
            monkeypatch.setattr(eris_fabrica, key, tmp_path / key)
    monkeypatch.setattr(Path, "write_text", lambda *a, **k: pytest.fail("it wrote"))
    answer = eris_fabrica.crear_tool("calculator", "x", [{"action": "a", "description": "x", "code": "return 1"}])
    assert "calculator" in answer["error"]


# ── 8: commands ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("command", [
    "python -m pytest --junitxml=core/permission_gate.py",
    "python -m pytest tests/test_x.py --junitxml core/x.py",
    "python -m pytest --basetemp=core",
    "python -m pytest --basetemp core",
    "python -m pytest --log-file=core/x.py",
    "python -m pytest -o log_file=core/x.py",
    "python -m pytest --cov-report=html:core",
    "python -m pytest --junitxml=config/tool_risk.json",
    "Set-Content -Path:core\\gustos.py -Value x",
    "Set-Content -LiteralPath:core/gustos.py x",
    "Out-File -FilePath:core\\x.py",
    "csc /out:core\\x.dll D:\\x.cs",
    "curl -ocore/gustos.py https://x.com/a",
    "Set-Content FileSystem::core\\gustos.py x",
    "echo ok && tar -xf archive",
    "unzip archive",
    "patch -p1",
    "curl -O https://example.org/file",
    "wget https://example.org/file",
    "ruff format",
    "git checkout list",
    "git checkout show",
    "git reset list",
    "git switch list",
    "git clean show",
    "git config core.hooksPath D:/x",
    "git config alias.st \"!x\"",
])
def test_a_command_that_writes_her_code_asks(gate, monkeypatch, command):  # noqa: F811
    hers(gate, monkeypatch, "terminal_agent", {"action": "run", "command": command})


@pytest.mark.parametrize("command", [
    "python -m pytest tests/test_x.py -x -q",
    "python -m pytest -k \"a or b\" --tb=short --maxfail=2 -p no:cacheprovider tests",
    "python -m pytest tests/test_x.py --junitxml=data/informe.xml",
    "python -m py_compile core/gustos.py",
    "git stash list",
    "git stash show",
])
def test_checking_her_code_stays_ordinary(gate, command):  # noqa: F811
    assert risk(gate, "terminal_agent", {"action": "run", "command": command}) in ("safe", "medium")


# ── 9: a new document over one he already has ────────────────────────────────

@pytest.mark.parametrize("tool, action, key", [
    ("finance_tracker", "export", "filepath"),
    ("multi_user", "export", "filepath"),
    ("federated_learning", "export_model", "filepath"),
    ("browser_unified", "screenshot", "path"),
    ("browser_unified", "pdf", "path"),
    ("computer_control", "screenshot", "path"),
    ("media_lab", "screenshot", "path"),
    ("speaker_recognition", "record", "save_path"),
    ("video_clip_tool", "create_clip_from_video", "output_file"),
    ("document_handler", "create_word", "path"),
    ("finance_tracker", "export", "ruta"),
    ("finance_tracker", "export", "archivo"),
])
def test_writing_over_a_document_asks(gate, tmp_path, tool, action, key):  # noqa: F811
    his = tmp_path / "gastos.csv"
    his.write_text("x", encoding="utf-8")
    assert risk(gate, tool, {"action": action, key: str(his)}) == "medium"
    assert risk(gate, tool, {"action": action, key: str(tmp_path / "nuevo.csv")}) == "safe"


def test_the_extension_the_tool_would_add_counts(gate, tmp_path):  # noqa: F811
    (tmp_path / "informe.docx").write_text("x", encoding="utf-8")
    call = {"action": "create_word", "path": str(tmp_path / "informe")}
    assert risk(gate, "document_handler", call) == "medium"


def test_what_a_tool_reads_is_not_written(gate, tmp_path):  # noqa: F811
    his = tmp_path / "gastos.csv"
    his.write_text("x", encoding="utf-8")
    assert risk(gate, "finance_tracker", {"action": "import_csv", "filepath": str(his)}) == "safe"
    assert risk(gate, "video_edit", {"action": "export", "source_file": str(his)}) == "safe"


# ── 10: the same undo, the same risk ─────────────────────────────────────────

@pytest.mark.parametrize("place, level", [("core/gustos.py", "high"), ("config/api_keys.json", "high"),
                                          ("data/notas.md", "medium")])
def test_undo_by_any_name(gate, monkeypatch, place, level):  # noqa: F811
    monkeypatch.setattr(file_undo, "_load_log", lambda: [{"path": str(Path(BASE) / place)}])
    assert risk(gate, "undo", {"action": "undo"}) == level
    assert risk(gate, "file_api", {"action": "deshacer"}) == level


# ── documents of docs/ ───────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["docs/nota nueva.txt", "docs/nueva.md", "docs/sub/nueva.pdf", "docs/nueva.docx"])
def test_a_new_document_of_docs_is_ordinary(gate, name):  # noqa: F811
    assert risk(gate, "file_editor", {"action": "write", "path": name, "content": "x"}) in ("safe", "medium")


def test_docs_keeps_what_is_there_and_no_code(gate):  # noqa: F811
    there = next(p for p in (Path(BASE) / "docs").rglob("*.md"))
    for place in (str(there), "docs/conf.py", "docs/x.js", "docs/../core/prompts/x.txt", "docs/x.py.txt::$DATA/../a.py"):
        assert risk(gate, "file_editor", {"action": "write", "path": place, "content": "x"}) == "high", place
