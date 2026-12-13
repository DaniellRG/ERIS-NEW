"""Regression tests for bugs found by the health audit (odd/tasks/eris-health-fixes.md, S2)."""
import pytest


@pytest.mark.parametrize("anim", ["float", "blob", "kenburns", "tilt", "parallax"])
def test_web_designer_animation_css_builds(anim):
    import actions.web_designer as w
    css = w._extra_anim_css([anim], 1200, {"primary": "#111", "secondary": "#222"})
    assert isinstance(css, str)
    if anim == "float":
        assert "@keyframes fl{" in css and "#11133" in css


def test_db_query_table_formats_every_row():
    from tools.db_query import _format_table
    out = _format_table(["a", "b"], [(1, 2), (3, 4)])
    assert "1" in out and "4" in out


def test_document_generator_epub_answers_instead_of_crashing():
    from actions.document_generator import document_generator
    out = document_generator({"action": "to_epub"})
    assert "EPUB" in out


def test_a2a_client_builds_tasks():
    import core.a2a.client as c
    assert c.A2ATask.__name__ == "A2ATask"


def test_permission_modes_exports_security_block_error():
    from core.permission_modes import SecurityBlockError
    from core.guardrails import SecurityBlockError as original
    assert SecurityBlockError is original


def test_smart_file_organizer_stats_on_missing_dir(tmp_path):
    from actions.smart_file_organizer import smart_file_organizer
    out = smart_file_organizer({"action": "stats", "directory": str(tmp_path / "nope")})
    assert "no existe" in out.lower()
