"""
Tests for actions/vm_lab.py — contratos P5.
Corre con: .venv/Scripts/python.exe -m pytest tests/test_vm_lab.py -q --tb=short
"""
import subprocess

import pytest
from unittest.mock import MagicMock, patch


# ── 1. vm_status retorna dict con key "state" ────────────────────────────────


@pytest.fixture(autouse=True)
def _no_host_firewall_lookup(monkeypatch):
    """Never ask the real Windows firewall or VirtualBox network: both count as set."""
    import actions.vm_lab as vm_lab
    monkeypatch.setattr(vm_lab, "_host_firewall_ok", lambda: True)
    # Network protection has its own tests (test_vm_lab_isolation.py).
    monkeypatch.setattr(vm_lab, "_protect", lambda target, mode: "")
    monkeypatch.setattr(vm_lab, "_desktop_ready", lambda target, timeout=120: True)

def test_vm_status_returns_dict():
    """vm_status siempre retorna un dict con key 'state'."""
    import actions.vm_lab as vm_lab

    fake_result = MagicMock()
    fake_result.returncode = 0
    fake_result.stdout = 'VMState="running"\nVMStateChangeTime="2026-12-06T00:00:00"\n'
    fake_result.stderr = ""

    with patch.object(vm_lab, "_vbox", return_value=fake_result):
        result = vm_lab.vm_status({})

    assert isinstance(result, dict), "vm_status debe retornar un dict"
    assert "state" in result, "El dict debe tener key 'state'"
    assert result["state"] == "running"
    assert result["vrde_port"] == 3389
    # baseline_limpio kept the install media attached and could not boot: the lab uses eris_lab_limpio.
    assert result["snapshot"] == "eris_lab_limpio"


def test_vm_status_off_on_error():
    """vm_status retorna state='off' si VBoxManage falla."""
    import actions.vm_lab as vm_lab

    with patch.object(vm_lab, "_vbox", side_effect=FileNotFoundError("vboxmanage not found")):
        result = vm_lab.vm_status({})

    assert result["state"] == "off"


# ── 2. vm_screenshot crea el directorio ─────────────────────────────────────

def test_vm_screenshot_creates_directory(tmp_path):
    """vm_screenshot crea el directorio de screenshots si no existe."""
    import actions.vm_lab as vm_lab

    fake_screenshots = tmp_path / "screenshots"
    assert not fake_screenshots.exists()

    fake_result = MagicMock()
    fake_result.returncode = 0

    with patch.object(vm_lab, "_SCREENSHOTS_DIR", fake_screenshots):
        with patch.object(vm_lab, "_vbox", return_value=fake_result):
            with patch("pathlib.Path.exists", return_value=True):
                result = vm_lab.vm_screenshot({})

    assert fake_screenshots.exists(), "El directorio debe haberse creado"
    assert result["ok"] is True
    assert "screenshot_" in result["path"]


# ── 3. vm_exec: flags ANTES de '--' y stdout capturado ──────────────────────

def test_vm_exec_flags_before_separator():
    """--wait-stdout/--wait-stderr van ANTES de '--'; después solo args del proceso.
    VirtualBox 7.2 rejects --wait-exit ("Unknown option"): run always waits."""
    import actions.vm_lab as vm_lab

    captured = {}

    def fake_vbox(*args, timeout=60):
        captured["args"] = list(args)
        r = MagicMock()
        r.returncode = 0
        r.stdout = "hola"
        r.stderr = ""
        return r

    with patch.object(vm_lab, "_vbox", side_effect=fake_vbox):
        result = vm_lab.vm_exec({"cmd": "echo hola"})

    args = captured["args"]
    sep = args.index("--")
    assert "--wait-stdout" in args[:sep], "wait-stdout debe ir antes de '--'"
    assert "--wait-stderr" in args[:sep], "wait-stderr debe ir antes de '--'"
    assert "--wait-exit" not in args, "VirtualBox 7.2 rejects --wait-exit"
    assert "--wait-stdout" not in args[sep:], "después de '--' solo argumentos del proceso"
    assert args[sep + 1:sep + 3] == ["/c", "echo hola"]
    assert result["ok"] is True
    assert result["stdout"] == "hola"
    assert result["exit_code"] == 0


def test_vm_exec_uses_env_credentials():
    """El usuario/password salen de ERIS_VM_USER/ERIS_VM_PASS (default eris/eris)."""
    import actions.vm_lab as vm_lab

    captured = {}

    def fake_vbox(*args, timeout=60):
        captured["args"] = list(args)
        r = MagicMock()
        r.returncode = 0
        r.stdout = ""
        r.stderr = ""
        return r

    with patch.object(vm_lab, "_vbox", side_effect=fake_vbox):
        with patch.dict("os.environ", {"ERIS_VM_USER": "labuser", "ERIS_VM_PASS": "labpass"}, clear=False):
            vm_lab.vm_exec({"cmd": "ver"})

    args = captured["args"]
    assert args[args.index("--username") + 1] == "labuser"
    assert args[args.index("--password") + 1] == "labpass"


def test_vm_exec_blank_password_fails():
    """Password vacío no autentica en Win11: fail con mensaje, sin llamar VBoxManage."""
    import actions.vm_lab as vm_lab

    called = {"n": 0}

    def fake_vbox(*args, timeout=60):
        called["n"] += 1
        return MagicMock(returncode=0, stdout="", stderr="")

    with patch.object(vm_lab, "_vbox", side_effect=fake_vbox):
        with patch.dict("os.environ", {"ERIS_VM_PASS": ""}, clear=False):
            result = vm_lab.vm_exec({"cmd": "ver"})

    assert result["ok"] is False
    assert called["n"] == 0, "No debe intentar guestcontrol con password en blanco"
    assert "password" in result["stderr"].lower()


def test_vm_exec_no_vboxapi_fallback():
    """Si guestcontrol lanza una excepción, retorna FAIL (nada de ok sin datos)."""
    import actions.vm_lab as vm_lab

    with patch.dict("os.environ", {"ERIS_VM_USER": "eris", "ERIS_VM_PASS": "eris"}, clear=False):
        with patch.object(vm_lab, "_vbox", side_effect=RuntimeError("guestcontrol boom")):
            result = vm_lab.vm_exec({"cmd": "ver"})

    assert result["ok"] is False
    assert result["exit_code"] == -1
    assert "guestcontrol" in result["stderr"].lower()


def test_vm_exec_timeout():
    """vm_exec retorna ok=False y exit_code=-1 cuando VBoxManage hace timeout."""
    import actions.vm_lab as vm_lab

    with patch.object(vm_lab, "_vbox", side_effect=subprocess.TimeoutExpired(cmd="VBoxManage", timeout=5)):
        result = vm_lab.vm_exec({"cmd": "dir C:\\", "timeout": 5})

    assert result["ok"] is False
    assert result["exit_code"] == -1
    assert "Timeout" in result["stderr"] or result["stderr"] != ""


def test_vm_exec_missing_cmd():
    """vm_exec retorna error si no se pasa 'cmd'."""
    import actions.vm_lab as vm_lab

    result = vm_lab.vm_exec({})
    assert result["ok"] is False
    assert "requerido" in result["stderr"].lower() or result["exit_code"] == -1


# ── 4. vm_file_exists parsea output de guestcontrol ─────────────────────────

def test_vm_file_exists_found():
    """vm_file_exists retorna exists=True cuando guestcontrol retorna 0."""
    import actions.vm_lab as vm_lab

    fake_result = MagicMock()
    fake_result.returncode = 0
    fake_result.stdout = "File or directory 'C:\\test\\archivo.txt' exists"
    fake_result.stderr = ""

    with patch.object(vm_lab, "_vbox", return_value=fake_result):
        result = vm_lab.vm_file_exists({"path": r"C:\test\archivo.txt"})

    assert result == {"exists": True}


def test_vm_file_exists_not_found():
    """vm_file_exists retorna exists=False cuando guestcontrol retorna != 0."""
    import actions.vm_lab as vm_lab

    fake_result = MagicMock()
    fake_result.returncode = 1
    fake_result.stdout = ""
    fake_result.stderr = "No such file or directory"

    with patch.object(vm_lab, "_vbox", return_value=fake_result):
        result = vm_lab.vm_file_exists({"path": r"C:\test\noexiste.txt"})

    assert result == {"exists": False}


def test_vm_file_exists_empty_path():
    """vm_file_exists retorna exists=False si no se pasa 'path'."""
    import actions.vm_lab as vm_lab

    result = vm_lab.vm_file_exists({})
    assert result["exists"] is False


# ── 5. vm_process_running: idioma español e inglés ─────────────────────────

def _tasklist_vbox(stdout):
    def fake_vbox(*args, timeout=60):
        r = MagicMock()
        r.returncode = 0
        r.stdout = stdout
        r.stderr = ""
        return r
    return fake_vbox


def test_vm_process_running_found():
    """tasklist con el proceso: running=True y pid parseado del CSV."""
    import actions.vm_lab as vm_lab

    stdout = '"notepad.exe","1234","Console","1","1.234 K"\n'
    with patch.dict("os.environ", {"ERIS_VM_USER": "eris", "ERIS_VM_PASS": "eris"}, clear=False):
        with patch.object(vm_lab, "_vbox", side_effect=_tasklist_vbox(stdout)):
            result = vm_lab.vm_process_running({"process_name": "notepad.exe"})

    assert result == {"running": True, "pid": 1234}


def test_vm_process_running_spanish_no_tasks():
    """Windows en español: 'INFO: no hay tareas...' => running=False."""
    import actions.vm_lab as vm_lab

    stdout = "INFO: no hay tareas ejecutándose que coincidan con los criterios especificados.\n"
    with patch.dict("os.environ", {"ERIS_VM_USER": "eris", "ERIS_VM_PASS": "eris"}, clear=False):
        with patch.object(vm_lab, "_vbox", side_effect=_tasklist_vbox(stdout)):
            result = vm_lab.vm_process_running({"process_name": "notepad.exe"})

    assert result["running"] is False


def test_vm_process_running_english_no_tasks():
    """Windows en inglés: 'INFO: No tasks are running...' => running=False."""
    import actions.vm_lab as vm_lab

    stdout = "INFO: No tasks are running which match the specified criteria.\n"
    with patch.dict("os.environ", {"ERIS_VM_USER": "eris", "ERIS_VM_PASS": "eris"}, clear=False):
        with patch.object(vm_lab, "_vbox", side_effect=_tasklist_vbox(stdout)):
            result = vm_lab.vm_process_running({"process_name": "notepad.exe"})

    assert result["running"] is False


# ── 6. vm_snapshot_restore: apaga antes de restaurar ────────────────────────

def test_snapshot_restore_powers_off_before_restore():
    """Si la VM corre: acpipowerbutton + poweroff; el restore va con la VM off."""
    import actions.vm_lab as vm_lab

    calls = []
    state = {"off": False}

    def fake_vbox(*args, timeout=60):
        calls.append(" ".join(args[:3]))
        if args[0] == "showvminfo":
            r = MagicMock()
            r.returncode = 0
            r.stdout = 'VMState="poweroff"\n' if state["off"] else 'VMState="running"\n'
            r.stderr = ""
            return r
        r = MagicMock()
        r.returncode = 0
        r.stdout = ""
        r.stderr = ""
        if args[0] == "controlvm" and args[2] == "acpipowerbutton":
            state["off"] = True  # el ACPI apaga al primer poll
        return r

    with patch.object(vm_lab, "_vbox", side_effect=fake_vbox):
        with patch.object(vm_lab, "_guest_ready", return_value=True):
            result = vm_lab.vm_snapshot_restore({})

    assert result["ok"] is True, result
    # Se apagó con acpipowerbutton (VM estaba corriendo)
    assert any("acpipowerbutton" in c for c in calls)
    # El restore se pidió con la VM ya apagada
    acpi_idx = next(i for i, c in enumerate(calls) if "acpipowerbutton" in c)
    restore_idx = next(i for i, c in enumerate(calls) if c.startswith("snapshot"))
    assert acpi_idx < restore_idx
    assert any(c.startswith("startvm") for c in calls)


def test_snapshot_restore_fails_if_guest_not_ready():
    """Guest que nunca responde a guestcontrol => ok=False con mensaje de credenciales."""
    import actions.vm_lab as vm_lab

    state = {"off": True}

    def fake_vbox(*args, timeout=60):
        if args[0] == "showvminfo":
            r = MagicMock()
            r.returncode = 0
            r.stdout = 'VMState="poweroff"\n'
            r.stderr = ""
            return r
        r = MagicMock()
        r.returncode = 0
        r.stdout = ""
        r.stderr = ""
        return r

    with patch.object(vm_lab, "_vbox", side_effect=fake_vbox):
        with patch.object(vm_lab, "_guest_ready", return_value=False):
            result = vm_lab.vm_snapshot_restore({})

    assert result["ok"] is False
    assert "guest" in result["msg"].lower()
