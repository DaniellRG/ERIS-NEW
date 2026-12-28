"""What a tool offers the model is what its code knows how to do.

The model only sees the declarations: an action listed there that the code does not
know ends in "unknown action" and the owner's request is lost.
"""

import ast
import inspect
import re
import textwrap
from collections import Counter
from functools import lru_cache
from pathlib import Path

from core import tool_registry
from core.tool_declarations import TOOL_DECLARATIONS

ROOT = Path(__file__).resolve().parent.parent
_ACTION_NAMES = {"action", "accion", "act", "a", "act_", "sub", "sub_action", "subaction",
                 "op", "operation", "verb", "cmd", "mode", "_action", "raw_action", "act_low"}

# A tool that hands the call to another module is checked against that module too.
_ALSO = {
    "computer_use": ["core/permission_gate.py"],
    "pipecat_voice": ["core/tool_dispatcher.py"],
    "code_patcher": ["actions/code_analyzer.py", "actions/code_review.py", "actions/code_generator.py"],
    "sandbox_python": ["actions/sandbox_execution.py"],
    "agi_agent": ["actions/auto_agent.py"],
    "gmail_control": ["actions/email_manager.py"],
    "hermes_web_search": ["actions/web_search.py"],
    "memory_system": ["actions/db_memory.py"],
    "skill_system": ["actions/skill_marketplace.py", "actions/plugin_loader.py"],
}


def declared_actions(declaration: dict) -> list[str]:
    """The action names the model is offered, from the enum or the description's list."""
    prop = declaration["parameters"].get("properties", {}).get("action")
    if not prop:
        return []
    if prop.get("enum"):
        return list(prop["enum"])
    text = re.sub(r"\([^()]*\)", "", prop.get("description", ""))
    text = re.sub(r"^\s*(?:acci[oó]n(?:es)?|actions?)\s*:", "", text, flags=re.I)
    names = [part.strip(" .'\"") for part in re.split(r"[,|/]", text)]
    if len(names) < 2:
        return []
    return [n for n in names if re.fullmatch(r"[a-z][a-z0-9_]*", n)]


def _strings(node) -> set[str]:
    return {n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def _is_action(node) -> bool:
    """`action`, `action.lower()`, `params.get("action")`: something holding the action."""
    if isinstance(node, ast.Name):
        return node.id in _ACTION_NAMES
    if isinstance(node, ast.Call):
        return "action" in _strings(node) or (isinstance(node.func, ast.Attribute) and _is_action(node.func.value))
    if isinstance(node, ast.Subscript):
        return "action" in _strings(node.slice)
    if isinstance(node, ast.BoolOp):
        return any(_is_action(v) for v in node.values)
    return False


def _looked_up(tree) -> set[str]:
    """Names of the tables searched with the action: `TABLE.get(action)`, `TABLE[action]`, `action in TABLE`."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get":
            if node.args and _is_action(node.args[0]) and isinstance(node.func.value, ast.Name):
                names.add(node.func.value.id)
        elif isinstance(node, ast.Subscript) and _is_action(node.slice) and isinstance(node.value, ast.Name):
            names.add(node.value.id)
        elif isinstance(node, ast.Compare) and _is_action(node.left):
            names |= {c.id for c in node.comparators if isinstance(c, ast.Name)}
    return names


def _keys(node) -> set[str]:
    if isinstance(node, ast.Dict):
        return {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
    return _strings(node)


def known_actions(source: str) -> set[str]:
    """Every action a module compares, dispatches from a table or takes by default."""
    tree, found = ast.parse(source), set()
    tables = _looked_up(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and _is_action(node.left):
            for right in node.comparators:
                found |= _strings(right)
        elif isinstance(node, ast.Match) and _is_action(node.subject):
            for case in node.cases:
                found |= _strings(case.pattern)
        elif isinstance(node, ast.Dict) and node.keys:
            if all(isinstance(v, (ast.Name, ast.Lambda, ast.Attribute, ast.Call, ast.Tuple)) for v in node.values):
                found |= {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in tables for t in node.targets):
            found |= _keys(node.value)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Dict):
            if node.args and _is_action(node.args[0]):
                found |= _keys(node.func.value)
        elif isinstance(node, ast.Call) and "action" in {a.value for a in node.args[:1] if isinstance(a, ast.Constant)}:
            found |= {a.value for a in node.args[1:] if isinstance(a, ast.Constant) and isinstance(a.value, str)}
        elif isinstance(node, ast.BoolOp) and _is_action(node):
            found |= {v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)}
    return found


def _function(name: str):
    return inspect.unwrap(tool_registry.get_tool(name))


def _loaded() -> list[dict]:
    """The declarations whose tool loads here (some need a library this machine may not have)."""
    return [d for d in TOOL_DECLARATIONS if tool_registry.get_tool(d["name"]) is not None]


@lru_cache(maxsize=1)
def _tools_per_file() -> Counter:
    return Counter(inspect.getsourcefile(_function(d["name"])) for d in _loaded())


def _sources(name: str) -> list[str]:
    """The tool's module, or only its function when the module holds several tools."""
    func = _function(name)
    own = inspect.getsourcefile(func)
    shared = _tools_per_file()[own] > 1
    first = textwrap.dedent(inspect.getsource(func)) if shared else Path(own).read_text(encoding="utf-8-sig")
    return [first] + [(ROOT / f).read_text(encoding="utf-8-sig") for f in _ALSO.get(name, ())]


def broken_promises() -> dict[str, list[str]]:
    broken = {}
    for declaration in _loaded():
        offered = declared_actions(declaration)
        if offered:
            known = set().union(*(known_actions(s) for s in _sources(declaration["name"])))
            missing = [a for a in offered if a not in known]
            if missing:
                broken[declaration["name"]] = missing
    return broken


def unread_parameters() -> dict[str, list[str]]:
    """Declared parameters whose name the tool's code never mentions."""
    unread = {}
    for declaration in _loaded():
        name = declaration["name"]
        files = [inspect.getsourcefile(_function(name))] + [ROOT / f for f in _ALSO.get(name, ())]
        words = set(inspect.signature(_function(name)).parameters)
        for file in files:
            words |= _strings(ast.parse(Path(file).read_text(encoding="utf-8-sig")))
        missing = [p for p in declaration["parameters"].get("properties", {}) if p not in words]
        if missing:
            unread[name] = missing
    return unread


def test_every_offered_action_exists_in_the_code():
    assert broken_promises() == {}


def test_every_offered_parameter_is_read_by_the_code():
    assert unread_parameters() == {}


def test_nearly_every_tool_is_checked():
    names = {d["name"] for d in TOOL_DECLARATIONS} - {d["name"] for d in _loaded()}
    assert len(names) <= 15, f"these tools do not load here: {sorted(names)}"


def test_a_tool_that_does_not_load_here_is_left_out(monkeypatch):
    load = tool_registry.get_tool
    monkeypatch.setattr(tool_registry, "get_tool", lambda name: None if name == "focus_mode" else load(name))
    _tools_per_file.cache_clear()
    try:
        assert "focus_mode" not in {d["name"] for d in _loaded()}
        assert broken_promises() == {} and unread_parameters() == {}
    finally:
        _tools_per_file.cache_clear()


def test_the_check_reads_every_way_of_choosing_an_action():
    source = """
TABLE = {"d": 1}
def tool(params):
    action = params.get("action", "a").lower()
    if action == "b" or action in ("c", "c2"):
        return other == "not_an_action"
    if action in TABLE:
        return TABLE[action]
    return {"e": run_e}.get(action)
"""
    assert known_actions(source) == {"a", "b", "c", "c2", "d", "e"}


def test_the_check_reads_the_offered_names():
    prop = {"description": "Acciones: list (ver, por nombre), add | remove"}
    assert declared_actions({"parameters": {"properties": {"action": prop}}}) == ["list", "add", "remove"]
