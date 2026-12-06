# -*- coding: utf-8 -*-
"""Tests for actions.app_launch_wait.

Hermético: mockea psutil y pywinauto; no abre procesos reales.
"""
from __future__ import annotations

import sys
import time
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.app_launch_wait as alw


# ---------------------------------------------------------------------------
# Helpers para construir fakes de pywinauto
# ---------------------------------------------------------------------------

def _make_window(title: str, enabled: bool = True, pid: int = 42):
    """Retorna un objeto ventana falso compatible con _find_ready_window."""

    class _Info:
        enabled = True

    info = _Info()
    info.enabled = enabled

    win = MagicMock()
    win.window_text.return_value = title
    win.element_info = info
    win.process_id.return_value = pid
    return win


def _fake_desktop_cls(windows):
    """Retorna una clase Desktop falsa cuya instanciación devuelve las ventanas dadas."""

    class _FakeDesktop:
        def __init__(self, backend=None):
            pass

        def windows(self):
            return windows

    return _FakeDesktop


def _fake_proc(name: str):
    proc = MagicMock()
    proc.name.return_value = name
    return proc


# ---------------------------------------------------------------------------
# test 1: wait_for_app retorna ready=True cuando el proceso y ventana están listos
# ---------------------------------------------------------------------------

def test_wait_returns_ready_when_process_exists(monkeypatch):
    # Proceso existe
    monkeypatch.setattr(alw, "_process_exists", lambda name: True)
    monkeypatch.setattr(alw, "_IS_WINDOWS", True)

    win = _make_window("Mi App", enabled=True, pid=42)

    import psutil

    fake_proc = _fake_proc("myapp.exe")

    fake_pywinauto = types.ModuleType("pywinauto")
    fake_pywinauto.Desktop = _fake_desktop_cls([win])

    with patch.dict("sys.modules", {"pywinauto": fake_pywinauto}):
        with patch("psutil.Process", return_value=fake_proc):
            result = alw.wait_for_app(
                {"process_name": "myapp.exe", "timeout_seconds": 5}
            )

    assert result["ready"] is True
    assert "title" in result
    assert result["waited_seconds"] >= 0


# ---------------------------------------------------------------------------
# test 2: wait_for_app retorna timeout cuando la ventana nunca aparece
# ---------------------------------------------------------------------------

def test_wait_returns_timeout(monkeypatch):
    # Proceso existe pero _find_ready_window siempre retorna not found
    monkeypatch.setattr(alw, "_process_exists", lambda name: True)
    monkeypatch.setattr(alw, "_find_ready_window", lambda *a, **k: (False, False, ""))
    # Acortar el intervalo para que el test sea rápido
    monkeypatch.setattr(alw.time, "sleep", lambda s: None)

    result = alw.wait_for_app(
        {"process_name": "ghost.exe", "timeout_seconds": 0.05, "check_interval": 0.01}
    )

    assert result["ready"] is False
    assert result["reason"] == "timeout"
    assert "waited_seconds" in result


# ---------------------------------------------------------------------------
# test 3: is_app_ready retorna ready=False cuando el proceso no existe
# ---------------------------------------------------------------------------

def test_is_app_ready_false_when_no_process(monkeypatch):
    monkeypatch.setattr(alw, "_process_exists", lambda name: False)

    result = alw.is_app_ready({"process_name": "noexiste.exe"})

    assert result["ready"] is False
    assert result["reason"] == "no_process"


# ---------------------------------------------------------------------------
# test 4: loading screen (ventana disabled) -> sigue esperando -> enabled -> True
# ---------------------------------------------------------------------------

def test_wait_handles_loading_screen(monkeypatch):
    """Simula: 1ra llamada ventana disabled (loading), 2da enabled (listo)."""
    monkeypatch.setattr(alw, "_process_exists", lambda name: True)
    monkeypatch.setattr(alw.time, "sleep", lambda s: None)

    call_count = {"n": 0}

    def _fake_find(process_name, window_title_contains=""):
        call_count["n"] += 1
        if call_count["n"] <= 2:
            # Primeras 2 llamadas: loading screen (disabled)
            return True, False, "Cargando..."
        # Tercera llamada en adelante: listo
        return True, True, "Programa Listo"

    monkeypatch.setattr(alw, "_find_ready_window", _fake_find)

    result = alw.wait_for_app(
        {"process_name": "lento.exe", "timeout_seconds": 10, "check_interval": 0.01}
    )

    assert result["ready"] is True
    assert result["title"] == "Programa Listo"
    # Debe haber esperado al menos 2 rondas de loading
    assert call_count["n"] >= 3
