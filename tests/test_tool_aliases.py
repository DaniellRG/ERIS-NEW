"""Duplicate tools merged behind aliases (eris-foundations S6).

`search_info` only re-sent its call to `web_search`, and `memory_search` ran
the memory consolidation tool, so a search answered with consolidation status.
Both names keep working, but the model is offered only the canonical tools and
the permission gate judges the tool that really runs.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import agent_architecture, tool_registry  # noqa: E402
from core.tool_aliases import ALIASES, resolve  # noqa: E402
from core.tool_declarations import TOOL_DECLARATIONS  # noqa: E402


class _Fake:
    def __init__(self, answer="ok"):
        self.calls, self.answer = [], answer

    def __call__(self, parameters=None, player=None):
        self.calls.append(dict(parameters or {}))
        return self.answer


@pytest.fixture
def fakes(monkeypatch):
    made = {name: _Fake(f"from {name}") for name in
            ("web_search", "memory_unified", "memory_consolidation")}
    for name, fake in made.items():
        monkeypatch.setitem(tool_registry._cache, name, fake)
    for old in ALIASES:
        monkeypatch.delitem(tool_registry._cache, old, raising=False)
    return made


def test_old_names_are_not_offered_to_the_model():
    declared = {d["name"] for d in TOOL_DECLARATIONS}
    names = set(tool_registry.get_all_tool_names())
    for old in ("search_info", "memory_search"):
        assert old not in declared and old not in names
    for canon in ("web_search", "memory_unified", "memory_consolidation"):
        assert canon in declared and canon in names


def test_search_info_runs_web_search_with_its_parameters(fakes):
    tool = tool_registry.get_tool("search_info")
    assert tool({"text": "clima", "action": "noticias", "count": "3"}) == "from web_search"
    assert fakes["web_search"].calls == [{"query": "clima", "action": "news", "num_results": 3}]


def test_memory_search_searches_the_memory(fakes):
    tool = tool_registry.get_tool("memory_search")
    assert tool({"action": "search", "query": "gustos"}) == "from memory_unified"
    assert fakes["memory_unified"].calls == [{"action": "search", "query": "gustos"}]
    assert fakes["memory_consolidation"].calls == []


def test_memory_search_still_consolidates(fakes):
    tool = tool_registry.get_tool("memory_search")
    assert tool({"action": "consolidate"}) == "from memory_consolidation"
    assert fakes["memory_consolidation"].calls == [{"action": "consolidate"}]


def test_an_unknown_name_is_left_alone():
    assert resolve("web_search", {"query": "x"}) == ("web_search", {"query": "x"})
    assert tool_registry.get_tool("no_such_tool_xyz") is None


def test_the_gate_judges_the_tool_that_really_runs(fakes, monkeypatch):
    judged = []
    monkeypatch.setattr(agent_architecture, "_permission_denied",
                        lambda name, params: judged.append((name, dict(params))) or None)
    out = agent_architecture._run_tool("search_info", {"query": "hola"})
    assert out == "from web_search"
    assert judged == [("web_search", {"query": "hola", "action": "search", "num_results": 5})]


def test_the_dispatcher_resolves_aliases_before_the_gate():
    src = (Path(tool_registry.__file__).parent / "tool_dispatcher.py").read_text(encoding="utf-8")
    head = src[src.index("async def execute(self, fc)"):]
    assert head.index("resolve_alias(") < head.index("get_permission_gate")
