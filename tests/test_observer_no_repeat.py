# -*- coding: utf-8 -*-
"""tests/test_observer_no_repeat.py — Filtro anti-repetición del observer.

Tres casos:
  1. mismo hash de contexto -> should_voice retorna False la segunda vez
  2. hash distinto         -> should_voice retorna True
  3. tarea activa          -> puede comentar aunque el hash sea el mismo
"""
import sys
import os
import time
import importlib

import pytest

# ── asegurar que el root del repo está en el path ──────────────────────────
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# ── helpers ────────────────────────────────────────────────────────────────

def _reset_observer():
    """Recarga observer limpiando su estado en memoria (_said_about, _cache)."""
    import core.observer as obs
    obs._said_about.clear()
    obs._cache.update(mtime=0.0, data=None)
    return obs


def _patch_foreground(monkeypatch, proc: str, title: str):
    """Reemplaza get_foreground en observer para devolver un foco fijo."""
    import core.observer as obs
    monkeypatch.setattr(obs, "get_foreground",
                        lambda: {"proc": proc, "title": title, "pid": 0, "class": ""})


def _patch_audio_enabled(monkeypatch, enabled: bool = True):
    """Desactiva el kill-switch de audio para que no tape los resultados."""
    import core.observer as obs

    class _FakeCfg:
        def get(self, key, default=None):
            if key == "proactive_voice_enabled":
                return enabled
            return default

    try:
        import core.audio_config as ac
        monkeypatch.setattr(ac, "get_config", lambda: _FakeCfg())
    except Exception:
        pass


def _mock_observer_state(monkeypatch):
    """Parchea _load para que devuelva un estado mínimo sin tocar disco."""
    import core.observer as obs

    state = {
        "voice": {"count_hour": 0, "hour_start": 0.0},
        "comment": {"last": 0.0, "text": "", "id": "", "injected": True,
                    "awaiting_reply": False},
        "config": {
            "cooldown_voice_min": 0,
            "max_voice_hour": 100,
        },
        "today": "2099-01-01",
    }
    monkeypatch.setattr(obs, "_load", lambda: state)


# ── tests ──────────────────────────────────────────────────────────────────

def test_same_context_not_voiced_twice(monkeypatch):
    """Mismo hash -> segunda llamada a should_voice devuelve False."""
    obs = _reset_observer()
    _patch_foreground(monkeypatch, proc="code.exe", title="project.py — VS Code")
    _patch_audio_enabled(monkeypatch, enabled=True)
    _mock_observer_state(monkeypatch)

    # Primera vez: el contexto es nuevo -> debe poder comentar
    result1 = obs.should_voice(cooldown_min=0, max_hour=100)
    assert result1 is not False, "Primera vez con contexto nuevo debe poder comentar"

    # Registramos que ya comentó (como haría main.py después de hablar)
    obs.record_comment("hola", voice=False)

    # Segunda vez: mismo contexto -> debe bloquearse
    result2 = obs.should_voice(cooldown_min=0, max_hour=100)
    assert result2 is False, (
        f"Segunda vez con mismo contexto debe devolver False, devolvió {result2!r}"
    )


def test_different_context_is_voiced(monkeypatch):
    """Contexto distinto -> should_voice devuelve True (puede comentar)."""
    obs = _reset_observer()
    _patch_audio_enabled(monkeypatch, enabled=True)
    _mock_observer_state(monkeypatch)

    # Primer contexto: VS Code
    _patch_foreground(monkeypatch, proc="code.exe", title="main.py — VS Code")
    obs.record_comment("laburando en main.py", voice=False)

    # Segundo contexto distinto: Chrome
    _patch_foreground(monkeypatch, proc="chrome.exe", title="Stack Overflow")
    result = obs.should_voice(cooldown_min=0, max_hour=100)
    assert result is not False, (
        f"Contexto distinto debe permitir comentar, devolvió {result!r}"
    )


def test_active_work_bypasses_filter(monkeypatch):
    """Con tarea activa en shared_context, puede comentar aunque el hash sea el mismo."""
    from core.shared_context import reset_shared_context
    ctx = reset_shared_context()

    obs = _reset_observer()
    _patch_foreground(monkeypatch, proc="code.exe", title="bug.py — VS Code")
    _patch_audio_enabled(monkeypatch, enabled=True)
    _mock_observer_state(monkeypatch)

    # Registrar que ya comentó este contexto
    obs.record_comment("mirando bug.py", voice=False)

    # Sin tarea activa: bloqueado
    result_blocked = obs.should_voice(cooldown_min=0, max_hour=100)
    assert result_blocked is False, "Sin tarea activa debe estar bloqueado"

    # Activar tarea
    ctx.set_active_task("debugueando bug.py")

    # Con tarea activa: debe pasar el filtro
    result_active = obs.should_voice(cooldown_min=0, max_hour=100)
    assert result_active is not False, (
        f"Con tarea activa debe pasar el filtro, devolvió {result_active!r}"
    )

    # Limpiar
    ctx.set_active_task(None)
    reset_shared_context()
