"""Deterministic test for the Windows single-instance mutex helper.

RED before core/single_instance.py exists (ImportError).
GREEN once the helper creates a named Win32 mutex and reports the second
call as already-existing.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.single_instance import acquire_single_instance  # noqa: E402


_TEST_MUTEX = "ERIS_TEST_SINGLE_INSTANCE_MUTEX_v1"


def test_non_windows_is_noop() -> None:
    if os.name == "nt":
        return
    handle, already = acquire_single_instance(_TEST_MUTEX)
    assert handle is None
    assert already is False


def test_second_acquire_reports_already_running() -> None:
    if os.name != "nt":
        return
    handle1, already1 = acquire_single_instance(_TEST_MUTEX)
    assert handle1, "first acquire must return a handle"
    assert already1 is False, "first acquire must not report an existing instance"

    handle2, already2 = acquire_single_instance(_TEST_MUTEX)
    assert already2 is True, "second acquire must report ERROR_ALREADY_EXISTS"
