"""A remote channel (Telegram) asks its own owner for permission without
taking over the desktop's dialog (odd/tasks/eris-telegram.md S6, T1)."""
import asyncio
import types as _pytypes

import pytest

import core.permission_gate as pg


@pytest.fixture
def cfg(monkeypatch):
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "load_api_keys", lambda: {"ask_user_enabled": True})
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: None)
    monkeypatch.setattr(pg.PermissionGate, "_log_decision", lambda *a, **k: None)
    monkeypatch.setattr(pg, "_lab_vm_network", lambda params: None)


def _desktop(question):
    raise AssertionError(f"the desktop must not be asked: {question}")


def test_a_call_with_its_own_asker_never_reaches_the_desktop_dialog(cfg):
    gate = pg.PermissionGate()
    gate.set_ui_callback(_desktop)
    asked = []
    r = gate.check("write", {"path": "x.txt"}, ask=lambda q: asked.append(q) or True)
    assert r.allowed and asked and "write" in asked[0]


def test_the_own_asker_can_refuse(cfg):
    gate = pg.PermissionGate()
    gate.set_ui_callback(_desktop)
    assert not gate.check("write", {"path": "x.txt"}, ask=lambda q: False).allowed


def test_the_own_asker_also_answers_for_protected_zones(cfg, monkeypatch):
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: "Documentos del dueño")
    gate = pg.PermissionGate()
    gate.set_ui_callback(_desktop)
    asked = []
    r = gate.check("read_file", {"path": "x"}, ask=lambda q: asked.append(q) or False)
    assert not r.allowed and "ZONA PROTEGIDA" in asked[0]


def test_without_an_own_asker_the_desktop_is_asked_as_before(cfg):
    gate = pg.PermissionGate()
    asked = []
    gate.set_ui_callback(lambda q: asked.append(q) or True)
    assert gate.check("write", {"path": "x.txt"}).allowed and asked


def _dispatcher(monkeypatch, gate, ui):
    import core.tool_dispatcher as td
    monkeypatch.setattr(pg, "get_permission_gate", lambda: gate)

    class _Res:
        def register_task(self, *a, **k): pass
        def task_completed(self, *a, **k): pass
    monkeypatch.setattr(td, "get_manager", lambda: _Res())
    ran = []
    monkeypatch.setattr(td, "get_tool", lambda name: (lambda **kw: ran.append(kw) or "done"))
    return td.ToolDispatcher(_pytypes.SimpleNamespace(ui=ui)), ran


class _RemoteUI:
    gate_global = False  # a remote channel: never bind the desktop dialog

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def set_state(self, *a): pass
    def write_log(self, *a): pass
    muted = True

    def ask(self, q):
        self.asked.append(q)
        return self.answer


def test_a_remote_dispatcher_asks_its_owner_and_leaves_the_desktop_callback(cfg, monkeypatch):
    gate = pg.PermissionGate()
    gate.set_ui_callback(_desktop)
    ui = _RemoteUI(True)
    disp, ran = _dispatcher(monkeypatch, gate, ui)
    fc = _pytypes.SimpleNamespace(name="write", args={"path": "x.txt"}, id="1")
    resp = asyncio.run(disp.execute(fc))
    assert ui.asked and ran
    assert gate._ui_callback is _desktop
    assert "denegado" not in str(resp.response["result"]).lower()


def test_a_remote_refusal_runs_nothing(cfg, monkeypatch):
    gate = pg.PermissionGate()
    gate.set_ui_callback(_desktop)
    disp, ran = _dispatcher(monkeypatch, gate, _RemoteUI(False))
    fc = _pytypes.SimpleNamespace(name="write", args={"path": "x.txt"}, id="1")
    resp = asyncio.run(disp.execute(fc))
    assert not ran and "denegado" in str(resp.response["result"]).lower()


def test_the_desktop_dispatcher_still_binds_its_dialog(cfg, monkeypatch):
    gate = pg.PermissionGate()
    ui = _RemoteUI(True)
    ui.gate_global = True
    disp, ran = _dispatcher(monkeypatch, gate, ui)
    asyncio.run(disp.execute(_pytypes.SimpleNamespace(name="write", args={"path": "x.txt"}, id="1")))
    assert gate._ui_callback == ui.ask and ran
