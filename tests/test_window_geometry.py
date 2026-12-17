"""Tests for the adaptive main-window geometry helpers in ui.py."""
import json

from PyQt6.QtCore import QRect


def test_landscape_uses_80_percent_and_centers():
    from ui import _default_window_geometry

    avail = QRect(0, 0, 1920, 1080)
    geom = _default_window_geometry(avail)
    assert (geom.width(), geom.height()) == (1536, 864)
    assert geom.center() == avail.center()


def test_portrait_uses_90_percent_width():
    from ui import _default_window_geometry

    geom = _default_window_geometry(QRect(0, 0, 1080, 1920))
    assert (geom.width(), geom.height()) == (972, 1536)


def test_tiny_screen_never_overflows():
    from ui import _default_window_geometry

    geom = _default_window_geometry(QRect(0, 0, 320, 240))
    assert (geom.width(), geom.height()) == (320, 240)


def test_offscreen_geometry_is_moved_back_inside():
    from ui import _clamp_window_geometry

    geom = _clamp_window_geometry(QRect(5000, 5000, 800, 600), QRect(0, 0, 1920, 1080))
    assert geom == QRect(1120, 480, 800, 600)


def test_oversized_geometry_is_shrunk_to_screen():
    from ui import _clamp_window_geometry

    geom = _clamp_window_geometry(QRect(-100, -50, 4000, 3000), QRect(0, 0, 1920, 1080))
    assert geom == QRect(0, 0, 1920, 1080)


def test_snap_none_when_window_is_centered():
    from ui import _snap_target_for_rect

    avail = QRect(0, 0, 1920, 1032)
    assert _snap_target_for_rect(QRect(560, 300, 800, 600), avail) is None


def test_snap_left_edge_tiles_left_half():
    from ui import _snap_target_for_rect

    avail = QRect(0, 0, 1920, 1032)
    target = _snap_target_for_rect(QRect(0, 300, 800, 600), avail)
    assert target == QRect(0, 0, 960, 1032)


def test_snap_right_edge_tiles_right_half():
    from ui import _snap_target_for_rect

    avail = QRect(0, 0, 1920, 1032)
    target = _snap_target_for_rect(QRect(1120, 300, 800, 600), avail)
    assert target == QRect(960, 0, 960, 1032)


def test_snap_top_edge_maximizes_to_usable_area():
    from ui import _snap_target_for_rect

    avail = QRect(0, 0, 1920, 1032)
    target = _snap_target_for_rect(QRect(560, 0, 800, 600), avail)
    assert target == QRect(0, 0, 1920, 1032)


def test_snap_top_left_corner_quarters():
    from ui import _snap_target_for_rect

    avail = QRect(0, 0, 1920, 1032)
    target = _snap_target_for_rect(QRect(0, 0, 800, 600), avail)
    assert target == QRect(0, 0, 960, 516)


def test_snap_top_right_corner_quarters():
    from ui import _snap_target_for_rect

    avail = QRect(0, 0, 1920, 1032)
    target = _snap_target_for_rect(QRect(1120, 0, 800, 600), avail)
    assert target == QRect(960, 0, 960, 516)


def test_snap_respects_nonzero_origin_taskbar_and_threshold():
    from ui import _snap_target_for_rect

    # Secondary screen sitting to the right, taskbar reserved 40px at bottom.
    avail = QRect(1920, 0, 1600, 860)
    target = _snap_target_for_rect(QRect(1920, 300, 700, 500), avail, threshold=10)
    assert target == QRect(1920, 0, 800, 860)


def test_patch_ui_config_preserves_existing_keys(tmp_path, monkeypatch):
    import ui
    from gui import window_geometry

    path = tmp_path / "api_keys.json"
    path.write_text(
        json.dumps({"gemini_api_key": "abc", "eris_theme": "gold"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(window_geometry, "_ui_config_path", lambda: path)

    assert ui._patch_ui_config({"window_geometry": {"x": 1, "y": 2, "w": 800, "h": 600}})

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["gemini_api_key"] == "abc"
    assert data["eris_theme"] == "gold"
    assert data["window_geometry"] == {"x": 1, "y": 2, "w": 800, "h": 600}


def test_patch_ui_config_never_clobbers_unreadable_file(tmp_path, monkeypatch):
    import ui
    from gui import window_geometry

    path = tmp_path / "api_keys.json"
    path.write_text("{ not valid json", encoding="utf-8")
    monkeypatch.setattr(window_geometry, "_ui_config_path", lambda: path)

    assert ui._patch_ui_config({"window_geometry": {"x": 1, "y": 2, "w": 800, "h": 600}}) is False
    assert path.read_text(encoding="utf-8") == "{ not valid json"
