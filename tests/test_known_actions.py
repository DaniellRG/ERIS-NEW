"""Every tool ERIS declares, and every action it offers, is classified on purpose."""

import pytest

from core import known_actions as known
from core.tool_declarations import TOOL_DECLARATIONS
from tests.test_tool_promises import declared_actions


def test_every_declared_tool_and_action_is_classified():
    missing = []
    for declaration in TOOL_DECLARATIONS:
        tool = declaration["name"]
        if tool not in known.KNOWN:
            missing.append(tool)
            continue
        missing += [f"{tool} {action}" for action in declared_actions(declaration)
                    if known.level_of(tool, {"action": action}) == known.UNKNOWN]
    assert not missing, f"classify them in core/known_actions.py (safe / ask / high): {missing}"


def test_nothing_is_classified_that_is_not_a_tool():
    assert sorted(set(known.KNOWN) - {d["name"] for d in TOOL_DECLARATIONS}) == []


@pytest.mark.parametrize("tool,params,level", [
    ("goals", {"action": " LIST "}, known.SAFE),
    ("pc_control", {"command": "apagar wifi"}, known.ASK),
    ("weather_report", {"action": "whatever"}, known.SAFE),  # it has no actions
    ("goals", {"action": "nope"}, known.UNKNOWN),
    ("nope", {}, known.UNKNOWN),
    ("credential_recovery", {}, known.HIGH),
])
def test_the_level_of_a_call(tool, params, level):
    assert known.level_of(tool, params) == level


def test_a_tool_written_twice_is_an_error():
    with pytest.raises(ValueError):
        known._parse("a: x\na: y")
    with pytest.raises(ValueError):
        known._parse("a: x / x")
