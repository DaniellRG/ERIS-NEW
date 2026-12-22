"""Adaptive window geometry and UI config persistence helpers."""
from __future__ import annotations

import json
import os
from pathlib import Path

from PyQt6.QtCore import QRect

from gui.styles import _base_dir


def _ui_config_path() -> Path:
    """Path to the config file shared with the rest of the app."""
    try:
        from core.logging_setup import API_CONFIG_PATH
        return Path(API_CONFIG_PATH)
    except Exception:
        return _base_dir() / "config" / "api_keys.json"


def _read_ui_config() -> dict:
    """Read config/api_keys.json. Returns {} when missing or unreadable."""
    try:
        path = _ui_config_path()
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _patch_ui_config(patch: dict) -> bool:
    """Merge keys into config/api_keys.json atomically (UTF-8, no BOM).

    Returns False (and writes nothing) when the current file exists but
    cannot be parsed, so a transient read failure can never clobber the
    user's configuration.
    """
    path = _ui_config_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return False
        if not isinstance(data, dict):
            return False
    else:
        data = {}
    data.update(patch)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def _default_window_geometry(avail: QRect) -> QRect:
    """Window rect sized for the given screen: 80% (90% wide if portrait)."""
    aw, ah = avail.width(), avail.height()
    portrait = ah > aw
    tw = int(aw * (0.90 if portrait else 0.80))
    th = int(ah * 0.80)
    tw = max(min(480, aw), min(tw, aw))
    th = max(min(360, ah), min(th, ah))
    x = avail.x() + (aw - tw) // 2
    y = avail.y() + (ah - th) // 2
    return QRect(x, y, tw, th)


def _clamp_window_geometry(rect: QRect, avail: QRect) -> QRect:
    """Shrink/move a window rect so it fits inside the usable screen area."""
    w = min(rect.width(), avail.width())
    h = min(rect.height(), avail.height())
    x = min(max(rect.x(), avail.x()), avail.right() - w + 1)
    y = min(max(rect.y(), avail.y()), avail.bottom() - h + 1)
    return QRect(x, y, w, h)


def _snap_target_for_rect(rect: QRect, avail: QRect, threshold: int = 24):
    """Aero-Snap-like tiling target for a dragged window, or None."""
    if avail.width() <= 0 or avail.height() <= 0:
        return None
    near_left = rect.left() <= avail.left() + threshold
    near_right = rect.right() >= avail.right() - threshold
    near_top = rect.top() <= avail.top() + threshold
    both_sides = near_left and near_right
    half_w = avail.width() // 2
    half_h = avail.height() // 2
    left = avail.left()
    top = avail.top()
    if near_top and near_left and not both_sides:
        return QRect(left, top, half_w, half_h)
    if near_top and near_right and not both_sides:
        return QRect(left + half_w, top, avail.width() - half_w, half_h)
    if near_top or both_sides:
        return QRect(left, top, avail.width(), avail.height())
    if near_left:
        return QRect(left, top, half_w, avail.height())
    if near_right:
        return QRect(left + half_w, top, avail.width() - half_w, avail.height())
    return None
