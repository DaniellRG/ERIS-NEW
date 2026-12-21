"""ERIS changing her own code checks the change and undoes it when it breaks
something (eris-foundations S12)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import self_modify as sm  # noqa: E402


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A tiny fake ERIS repo: core/demo.py with tests/test_demo.py."""
    (tmp_path / "core").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "core" / "demo.py").write_text("def value():\n    return 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_demo.py").write_text(
        "from core.demo import value\n\ndef test_value():\n    assert value() == 1\n",
        encoding="utf-8")
    (tmp_path / "tests" / "test_other.py").write_text("def test_x():\n    pass\n",
                                                     encoding="utf-8")
    monkeypatch.setattr(sm, "_BASE", tmp_path)
    monkeypatch.setattr(sm, "_CORE", tmp_path / "core")
    monkeypatch.setattr(sm, "_BACKUPS", tmp_path / "mem" / "backups")
    monkeypatch.setattr(sm, "_STATE_FILE", tmp_path / "mem" / "state.json")
    monkeypatch.setattr(sm, "_LOG_FILE", tmp_path / "mem" / "log.json")
    return tmp_path


def _call(**params):
    return json.loads(sm.self_modify_tool(params))


def _demo(repo):
    return (repo / "core" / "demo.py").read_text(encoding="utf-8")


def test_a_good_change_is_kept_and_its_tests_ran(repo):
    out = _call(action="apply", file="core/demo.py", old_code="return 1",
                new_code="return 1  # same", reason="comment")
    assert out["status"] == "aplicado", out
    assert "# same" in _demo(repo)
    assert out["checks"]["tests"] == ["tests/test_demo.py"]
    assert out["checks"]["ok"] is True


def test_a_change_that_breaks_its_tests_is_rolled_back(repo):
    out = _call(action="apply", file="core/demo.py", old_code="return 1",
                new_code="return 2", reason="break it")
    assert out["status"] == "revertido", out
    assert "return 1" in _demo(repo)
    assert "test_value" in out["why"]


def test_a_change_that_cannot_be_imported_is_rolled_back(repo):
    out = _call(action="apply", file="core/demo.py", old_code="return 1",
                new_code="return 1\nimport no_such_module_xyz", reason="bad import")
    assert out["status"] == "revertido", out
    assert "no_such_module_xyz" not in _demo(repo)


def test_a_syntax_error_is_rolled_back(repo):
    out = _call(action="apply", file="core/demo.py", old_code="return 1",
                new_code="return (", reason="typo")
    assert out["status"] == "revertido"
    assert "return 1" in _demo(repo)


def test_tests_that_already_failed_do_not_block_a_change(repo):
    (repo / "tests" / "test_demo.py").write_text(
        "from core.demo import value\n\ndef test_value():\n    assert value() == 1\n\n"
        "def test_old_bug():\n    assert value() == 99\n", encoding="utf-8")
    out = _call(action="apply", file="core/demo.py", old_code="return 1",
                new_code="return 1  # ok", reason="unrelated")
    assert out["status"] == "aplicado", out


def test_a_change_needs_a_reason(repo):
    out = _call(action="apply", file="core/demo.py", old_code="return 1", new_code="return 1 ")
    assert "error" in out and "reason" in out["error"]
    assert _demo(repo) == "def value():\n    return 1\n"


def test_files_outside_eris_are_refused(repo, tmp_path_factory):
    outside = tmp_path_factory.mktemp("elsewhere") / "x.py"
    outside.write_text("a = 1\n", encoding="utf-8")
    out = _call(action="apply", file=str(outside), old_code="a = 1", new_code="a = 2",
                reason="nope")
    assert "error" in out
    assert outside.read_text(encoding="utf-8") == "a = 1\n"


def test_dry_run_checks_without_touching_the_file(repo):
    out = _call(action="apply", file="core/demo.py", old_code="return 1",
                new_code="return 2", reason="try", dry_run=True)
    assert out["status"] == "fallaria", out
    assert _demo(repo) == "def value():\n    return 1\n"
    good = _call(action="apply", file="core/demo.py", old_code="return 1",
                 new_code="return 1  # x", reason="try", dry_run="true")
    assert good["status"] == "pasaria"
    assert _demo(repo) == "def value():\n    return 1\n"


def test_rollback_restores_the_last_change(repo):
    _call(action="apply", file="core/demo.py", old_code="return 1",
          new_code="return 1  # v2", reason="v2")
    out = _call(action="rollback")
    assert out["status"] == "restaurado", out
    assert _demo(repo) == "def value():\n    return 1\n"


def test_the_declared_vocabulary_works(repo):
    """The model was told `modify` with target/replacement; that failed."""
    out = _call(action="modify", file="core/demo.py", target="return 1",
                replacement="return 1  # m", reason="declared words")
    assert out["status"] == "aplicado", out
    read = _call(action="read_first", file="core/demo.py")
    assert "# m" in read["content"]


def test_add_function_is_checked_too(repo):
    out = _call(action="add_function", file="core/demo.py",
                function_code="def other():\n    return 3\n", reason="new helper")
    assert out["status"] == "aplicado", out
    assert "def other()" in _demo(repo)
    bad = _call(action="add_function", file="core/demo.py",
                function_code="def broken(:\n    pass\n", reason="bad")
    assert bad["status"] == "revertido"
    assert "def broken" not in _demo(repo)


def test_self_improve_is_an_alias_of_self_modify():
    from core.tool_aliases import resolve
    from core.tool_declarations import TOOL_DECLARATIONS
    assert resolve("self_improve", {"action": "status"}) == ("self_modify", {"action": "status"})
    assert "self_improve" not in {d["name"] for d in TOOL_DECLARATIONS}
    decl = next(d for d in TOOL_DECLARATIONS if d["name"] == "self_modify")
    props = decl["parameters"]["properties"]
    for key in ("old_code", "new_code", "reason", "dry_run", "target", "replacement"):
        assert key in props
