"""
actions/vm_lab.py — ERIS's VirtualBox lab: the owner's VMs as a disposable sandbox.

Tools: vm_snapshot_restore, vm_exec, vm_screenshot, vm_file_exists,
vm_process_running, vm_status, vm_power_off. Every tool takes an optional
``vm`` ("windows" by default, or "kali"; see _VMS).

SAFETY: everything runs inside the VM through VBoxManage guestcontrol. No host
tool runs as part of the lab. Restoring discards only the VM's own state; the
lab snapshot is "eris_lab_limpio" (the owner's earlier state is kept in its own
snapshot, "antes_de_eris_2026-12-14").

GUEST CREDENTIALS: read from config/api_keys.json -> "vm_lab_credentials" ->
{"<VM name>": {"user": ..., "password": ...}}. ERIS_VM_USER / ERIS_VM_PASS, when
set, override them (default user eris). Windows 11 refuses a blank password.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

_VBOXMANAGE = r"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"
_LAB_SNAPSHOT = "eris_lab_limpio"
_VMS = {
    "windows": {"name": "WINDOWS 11", "os": "windows", "snapshot": _LAB_SNAPSHOT},
    "kali": {"name": "kalilinux12", "os": "linux", "snapshot": _LAB_SNAPSHOT},
}
_VM_ALIASES = {
    "": "windows", "windows": "windows", "win": "windows", "windows 11": "windows", "windows11": "windows",
    "win11": "windows", "kali": "kali", "kali linux": "kali", "kalilinux12": "kali", "linux": "kali",
}
# Kept for older callers: the default VM.
_VM_NAME = _VMS["windows"]["name"]
_SNAPSHOT_NAME = _LAB_SNAPSHOT
_VRDE_PORT = 3389
_OFF_WAIT = 120  # seconds to wait for a clean shutdown before forcing it
_BASE = Path(__file__).resolve().parent.parent
_CONFIG_PATH = _BASE / "config" / "api_keys.json"
_SCREENSHOTS_DIR = _BASE / "data" / "training" / "screenshots"
_WIN_CMD = r"C:\Windows\System32\cmd.exe"


def _target(parameters: dict | None) -> dict | None:
    """The VM the call is about, or None when the name is unknown."""
    key = str((parameters or {}).get("vm") or "").strip().lower()
    alias = _VM_ALIASES.get(key)
    if alias is None:
        alias = next((k for k, v in _VMS.items() if v["name"].lower() == key), None)
    return _VMS.get(alias) if alias else None


def _unknown_vm(parameters: dict) -> str:
    return "VM desconocida '{}'. Laboratorios: {}.".format(
        (parameters or {}).get("vm"), ", ".join(f"{k} ({v['name']})" for k, v in _VMS.items()))


def _guest_credentials(target: dict | None = None) -> tuple[str, str]:
    """Guest user and password: env override, else config, else eris/eris."""
    target = target or _VMS["windows"]
    saved = {}
    try:
        cfg = json.loads(Path(_CONFIG_PATH).read_text(encoding="utf-8"))
        saved = (cfg.get("vm_lab_credentials") or {}).get(target["name"]) or {}
    except Exception:
        saved = {}
    user = os.environ.get("ERIS_VM_USER") or saved.get("user") or "eris"
    if "ERIS_VM_PASS" in os.environ:
        password = os.environ["ERIS_VM_PASS"]
    else:
        password = saved.get("password", "eris")
    return user, password


def _decode(data) -> str:
    """Guest output: UTF-8 (Linux) or the console code page of a Spanish Windows
    (cp850), never an exception."""
    if isinstance(data, str) or data is None:
        return data or ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp850", errors="replace")


def _vbox(*args, timeout: int = 60) -> subprocess.CompletedProcess:
    """Run VBoxManage with a fixed argv (no shell); stdout/stderr as text."""
    r = subprocess.run([_VBOXMANAGE] + list(args), capture_output=True, timeout=timeout)
    return subprocess.CompletedProcess(r.args, r.returncode, _decode(r.stdout), _decode(r.stderr))


def _shell_argv(target: dict, command: str) -> list:
    """--exe and the process arguments that run ``command`` in the guest's shell.
    The arguments after '--' are the process arguments, without argv[0]."""
    if target["os"] == "linux":
        return ["--exe", "/bin/sh", "--", "-c", command]
    return ["--exe", _WIN_CMD, "--", "/c", command]


_GUEST_SCRATCH_WIN = "C:\\Users\\Public"


def _as_guest_batch(target: dict, command: str, user: str, password: str) -> str:
    """VBoxManage escapes inner double quotes as \\" and cmd.exe does not read
    that, so a command with quotes goes to the guest as a .cmd file that deletes
    itself. Returns the command that runs it."""
    import tempfile
    import uuid
    name = f"eris_cmd_{uuid.uuid4().hex[:12]}.cmd"
    body = ("@echo off\r\n" + command.replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n"
)
    host_dir = tempfile.mkdtemp(prefix="eris_vm_")
    host_file = os.path.join(host_dir, name)
    try:
        with open(host_file, "w", encoding="cp850", errors="replace", newline="") as fh:
            fh.write(body)
        r = _vbox("guestcontrol", target["name"], "copyto", "--username", user, "--password", password,
                  # The trailing backslash matters: without it VirtualBox 7.2 treats the
                  # folder as the destination file and refuses ("already exists").
                  f"--target-directory={_GUEST_SCRATCH_WIN}\\", host_file, timeout=60)
        if r.returncode != 0:
            raise RuntimeError(f"no pude copiar el comando a la VM: {(r.stderr or '').strip()[:300]}")
    finally:
        try:
            os.remove(host_file)
            os.rmdir(host_dir)
        except OSError:
            pass
    return f"{_GUEST_SCRATCH_WIN}\\{name}"


def _guest_run(target: dict, command: str, timeout: int = 60, wait_output: bool = True):
    user, password = _guest_credentials(target)
    batch = ""
    if target["os"] == "windows" and '"' in command:
        batch = command = _as_guest_batch(target, command, user, password)
    argv = _shell_argv(target, command)
    sep = argv.index("--")
    # VirtualBox 7 `run` always waits for the process; --wait-exit no longer exists.
    flags = ["--wait-stdout", "--wait-stderr"] if wait_output else []
    try:
        return _vbox("guestcontrol", target["name"], "run", *argv[:sep],
                     "--username", user, "--password", password, *flags, *argv[sep:], timeout=timeout)
    finally:
        if batch:  # removed from outside: the command may have ended the batch early
            try:
                _vbox("guestcontrol", target["name"], "run", "--exe", _WIN_CMD, "--username", user,
                      "--password", password, "--", "/c", f"del {batch}", timeout=30)
            except Exception:
                pass


def _guest_exit_code(returncode: int) -> int:
    """VBoxManage reports a guest exit code N > 0 as 32 + N; give the guest's own."""
    return returncode - 32 if returncode > 32 else returncode


def _vm_state(target: dict) -> str:
    try:
        r = _vbox("showvminfo", target["name"], "--machinereadable", timeout=15)
        if r.returncode != 0:
            return "poweroff"
        for line in (r.stdout or "").splitlines():
            if line.startswith("VMState="):
                return line.split("=", 1)[1].strip().strip('"')
    except Exception:
        pass
    return "poweroff"


def _vm_is_off(target: dict | None = None) -> bool:
    """True when the VM is powered off, aborted or saved."""
    return _vm_state(target or _VMS["windows"]) in ("poweroff", "aborted", "saved", "aborted-saved")


def _wait_off(target: dict | None = None, deadline_s: int = 120) -> bool:
    """Poll every 5 s until the VM is off."""
    target = target or _VMS["windows"]
    for _ in range(max(1, int(deadline_s // 5))):
        if _vm_is_off(target):
            return True
        time.sleep(5)
    return _vm_is_off(target)


def _guest_ready(target: dict | None = None, timeout: int = 180) -> bool:
    """Real readiness check: the guest logs the user in and runs a command."""
    target = target or _VMS["windows"]
    probe = "true" if target["os"] == "linux" else "exit 0"
    for _ in range(max(1, int(timeout // 10))):
        try:
            if _guest_run(target, probe, timeout=30, wait_output=False).returncode == 0:
                return True
        except Exception:
            pass
        time.sleep(5)
    return False


def _desktop_ready(target: dict, timeout: int = 120) -> bool:
    """Windows: the lab user's desktop is open (explorer.exe runs as that user).
    Until then winget and other per-user apps cannot run ("El sistema no puede
    ejecutar el programa especificado"). Linux needs no desktop: always True."""
    if target["os"] == "linux":
        return True
    user, _pw = _guest_credentials(target)
    probe = f'tasklist /FI "IMAGENAME eq explorer.exe" /FI "USERNAME eq {user}" /NH'
    for _ in range(max(1, int(timeout // 5))):
        try:
            if "explorer.exe" in (_guest_run(target, probe, timeout=30).stdout or "").lower():
                return True
        except Exception:
            pass
        time.sleep(5)
    return False


def _shut_down(target: dict) -> str:
    """Power the VM off: ACPI button, then a shutdown from inside (Linux login
    screens ignore the button), then a hard power off. "" when it is off."""
    if _vm_is_off(target):
        return ""
    _vbox("controlvm", target["name"], "acpipowerbutton", timeout=30)
    if _wait_off(target, deadline_s=_OFF_WAIT):
        return ""
    if target["os"] == "linux":
        try:
            _guest_run(target, "sudo -n systemctl poweroff", timeout=30, wait_output=False)
        except Exception:
            pass
        if _wait_off(target, deadline_s=60):
            return ""
    r = _vbox("controlvm", target["name"], "poweroff", timeout=60)
    if _wait_off(target, deadline_s=60):
        return ""
    return "No pude apagar la VM: {}".format((r.stderr or "").strip()[:300])


def _empty_missing_media(target: dict) -> None:
    """Eject install media whose file no longer exists, or the VM cannot start."""
    try:
        r = _vbox("showvminfo", target["name"], "--machinereadable", timeout=15)
    except Exception:
        return
    for line in (r.stdout or "").splitlines():
        if not line.startswith('"') or '"="' not in line:
            continue
        slot, medium = line[1:-1].split('"="', 1)
        parts = slot.rsplit("-", 2)
        if len(parts) != 3 or not medium.lower().endswith((".iso", ".viso")):
            continue
        if os.path.exists(medium.replace("\\\\", "\\")):
            continue
        ctl, port, device = parts
        _vbox("storageattach", target["name"], "--storagectl", ctl, "--port", port, "--device", device,
              "--type", "dvddrive", "--medium", "emptydrive", timeout=30)


# ── Lab network: the VMs never reach the host or the home network ───────────
#
# Two modes. "internet" (default): NAT, so ERIS can download and install, with
# the host's own services unreachable (no localhost, no port forwards) and the
# host firewall rules ERIS-Lab-NoLAN-* blocking VirtualBox from private
# addresses (home LAN, Tailscale, link-local). "isolated": internal network
# `eris_lab`, no internet at all (attack practice).

LAB_NETWORK = "eris_lab"
_OTHER_NICS = ("nic2", "nic3", "nic4", "nic5", "nic6", "nic7", "nic8")
_NETWORK_MODES = {
    "internet": "internet", "con internet": "internet", "online": "internet", "nat": "internet",
    "isolated": "isolated", "aislada": "isolated", "aislado": "isolated", "sin internet": "isolated",
    "offline": "isolated", "intnet": "isolated",
}
FIREWALL_RULES = ("ERIS-Lab-NoLAN-Headless", "ERIS-Lab-NoLAN-VM")
# `modifyvm --nat-localhostreachable1 off` does not survive a reload on VMs whose
# settings file predates VirtualBox 7 (the .vbox keeps localhost-reachable="true"),
# so the NAT engine is told through extradata, which is always saved and is not
# part of a snapshot.
_NIC_DEVICES = {"82540EM": "e1000", "82543GC": "e1000", "82545EM": "e1000", "virtio": "virtio-net",
                "Am79C970A": "pcnet", "Am79C973": "pcnet", "Am79C960": "pcnet"}


LOCALHOST_KEY_E1000 = "VBoxInternal/Devices/e1000/0/LUN#0/Config/LocalhostReachable"


def _localhost_key(info: dict) -> str | None:
    device = _NIC_DEVICES.get(info.get("nictype1", ""))
    return f"VBoxInternal/Devices/{device}/0/LUN#0/Config/LocalhostReachable" if device else None


def _localhost_blocked(target: dict, info: dict) -> bool:
    key = _localhost_key(info)
    if not key:
        return False
    r = _vbox("getextradata", target["name"], key, timeout=15)
    return r.returncode == 0 and (r.stdout or "").strip() == "Value: 0"
_FIREWALL_CACHE: dict = {}
_FIREWALL_TTL = 15.0


def _network_mode(parameters: dict) -> str | None:
    raw = str(parameters.get("network") or parameters.get("red") or "internet").strip().lower()
    return _NETWORK_MODES.get(raw)


_VBOX_DIR = r"C:\Program Files\Oracle\VirtualBox"
_FIREWALL_PROGRAMS = {"ERIS-Lab-NoLAN-Headless": _VBOX_DIR + r"\VBoxHeadless.exe",
                      "ERIS-Lab-NoLAN-VM": _VBOX_DIR + r"\VirtualBoxVM.exe"}
# Private ranges the rules must block, as Windows reports them.
_FIREWALL_RANGES = {"10.0.0.0/255.0.0.0", "172.16.0.0/255.240.0.0", "192.168.0.0/255.255.0.0",
                    "169.254.0.0/255.255.0.0", "100.64.0.0/255.192.0.0", "fc00::/7", "fe80::/10"}
_FIREWALL_SCRIPT = (
    "$r = @(Get-NetFirewallRule -Name {names} -ErrorAction SilentlyContinue | ForEach-Object {{ "
    "[pscustomobject]@{{ Name=$_.Name; Enabled=[string]$_.Enabled; Action=[string]$_.Action; "
    "Direction=[string]$_.Direction; Program=[string]($_ | Get-NetFirewallApplicationFilter).Program; "
    "Remote=@(($_ | Get-NetFirewallAddressFilter).RemoteAddress) }} }}); "
    "$p = @(Get-NetFirewallProfile | ForEach-Object {{ [string]$_.Enabled }}); "
    "ConvertTo-Json -Compress -Depth 4 @{{ rules=$r; profiles=$p }}"
)


def _firewall_report_ok(report: dict) -> bool:
    """Both rules enabled, outbound, blocking, on the right VirtualBox program
    and covering every private range; every firewall profile on."""
    rules = {r.get("Name"): r for r in report.get("rules") or [] if isinstance(r, dict)}
    profiles = report.get("profiles") or []
    if not profiles or any(str(p) != "True" for p in profiles):
        return False
    for name, program in _FIREWALL_PROGRAMS.items():
        rule = rules.get(name)
        if not rule or rule.get("Enabled") != "True" or rule.get("Action") != "Block" \
                or rule.get("Direction") != "Outbound":
            return False
        if str(rule.get("Program") or "").lower() != program.lower():
            return False
        remote = rule.get("Remote") or []
        remote = {remote} if isinstance(remote, str) else set(remote)
        if not _FIREWALL_RANGES <= remote:
            return False
    return True


def _host_firewall_ok() -> bool:
    """True when the host firewall keeps VirtualBox away from private addresses
    (see _firewall_report_ok). A True answer is cached 15 s; any doubt is False."""
    now = time.monotonic()
    cached = _FIREWALL_CACHE.get("ok")
    if cached and cached[0] and now - cached[1] < _FIREWALL_TTL:
        return True
    names = ",".join(f"'{n}'" for n in FIREWALL_RULES)
    ok = False
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            _FIREWALL_SCRIPT.format(names=names)],
                           capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ok = r.returncode == 0 and _firewall_report_ok(json.loads(r.stdout or "{}"))
    except Exception:
        ok = False
    _FIREWALL_CACHE["ok"] = (ok, now)
    return ok


def _protect(target: dict, mode: str) -> str:
    """Set the lab network on a powered-off VM. Returns an error or ""."""
    if mode == "internet":
        if not _host_firewall_ok():
            return ("No le doy internet a la VM: faltan las reglas del firewall de Windows "
                    f"({', '.join(FIREWALL_RULES)}) que le impiden llegar a tu red de casa. "
                    "Usá network='aislada' o pedile al dueño que las cree.")
        args = ["modifyvm", target["name"], "--nic1", "nat", "--nat-localhostreachable1", "off"]
    else:
        args = ["modifyvm", target["name"], "--nic1", "intnet", "--intnet1", LAB_NETWORK]
        # The LocalhostReachable extradata is a NAT-only knob. Left over from a
        # previous internet protection (or carried by the clean snapshot, taken
        # in internet mode), it is invalid for an internal network and makes the
        # VM refuse to boot (VERR_CFGM_CONFIG_UNKNOWN_VALUE). Remove it.
        key = _localhost_key(_vm_info(target))
        if key:
            _vbox("setextradata", target["name"], key, timeout=15)
    args += ["--cable-connected1", "on", "--clipboard-mode", "disabled", "--drag-and-drop", "disabled"]
    for nic in ("--nic2", "--nic3", "--nic4"):
        args += [nic, "none"]
    r = _vbox(*args, timeout=30)
    if r.returncode != 0:
        return "No pude preparar la red de la VM: {}".format((r.stderr or "").strip()[:300])
    info = _vm_info(target)
    if mode == "internet":
        for key, value in info.items():
            if key.startswith("Forwarding("):
                _vbox("modifyvm", target["name"], "--nat-pf1", "delete", value.split(",", 1)[0], timeout=30)
        key = _localhost_key(info)
        if not key:
            return f"No sé bloquear el acceso a tu PC con la placa de red {info.get('nictype1')!r} de la VM."
        _vbox("setextradata", target["name"], key, "0", timeout=15)
    # Read the result back: never start a VM that did not end up protected.
    if _network_of(target) != mode:
        return "La red de la VM no quedó protegida; no la arranco."
    return ""


def _vm_info(target: dict) -> dict:
    r = _vbox("showvminfo", target["name"], "--machinereadable", timeout=15)
    if r.returncode != 0:
        raise RuntimeError("showvminfo failed")
    info = {}
    for line in (r.stdout or "").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            info[key.strip().strip('"')] = value.strip().strip('"')
    return info


def lab_network(vm: str | None) -> str | None:
    """"internet" or "isolated" when the lab VM can reach neither the host nor
    the home network, else None. Common to both: no other adapter, no shared
    folder, clipboard and drag-and-drop off. Internet: NAT with the host's
    services unreachable, no port forwards and the host firewall rules in
    place. Isolated: internal network `eris_lab`. Any doubt answers None."""
    target = _target({"vm": vm})
    return None if target is None else _network_of(target)


def _network_of(target: dict) -> str | None:
    try:
        info = _vm_info(target)
    except Exception:
        return None
    if any(info.get(nic, "none") != "none" for nic in _OTHER_NICS):
        return None
    if any(key.startswith("SharedFolder") for key in info):
        return None
    if info.get("clipboard") != "disabled" or info.get("draganddrop") != "disabled":
        return None
    nic1 = info.get("nic1")
    if nic1 == "intnet" and info.get("intnet1") == LAB_NETWORK:
        return "isolated"
    try:
        if nic1 == "nat" and not any(key.startswith("Forwarding(") for key in info) \
                and _localhost_blocked(target, info) and _host_firewall_ok():
            return "internet"
    except Exception:
        return None
    return None


def lab_isolated(vm: str | None) -> bool:
    """True when the lab VM cannot reach the host or the home network."""
    return lab_network(vm) is not None


# ── vm_snapshot_restore ─────────────────────────────────────────────────────

def _is_lab_snapshot(name: str) -> bool:
    """A snapshot ERIS may create, restore or delete. The clean base
    (eris_lab_limpio) and prepared copies (eris_lab_<app>) start with
    "eris_lab"; the owner's own snapshots (baseline_limpio,
    antes_de_eris_*) never do, so they are never touched."""
    return str(name or "").strip().startswith("eris_lab")


def _snapshot_names(target: dict) -> set[str]:
    """Every snapshot name the VM currently has (empty on any error)."""
    try:
        r = _vbox("snapshot", target["name"], "list", "--machinereadable", timeout=30)
    except Exception:
        return set()
    names = set()
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("SnapshotName") and "=" in line:
            _, _, value = line.partition("=")
            names.add(value.strip().strip('"'))
    return names


def snapshot_take(target: dict, name: str) -> str:
    """Power the VM off and save its disk as a reusable lab snapshot ``name``
    (eris_lab_<app>). Replaces a previous copy of the same name. Refuses any
    name that is not a lab snapshot, and never overwrites the clean base.
    Returns "" on success, else an error message."""
    name = str(name or "").strip()
    if not _is_lab_snapshot(name) or name == _LAB_SNAPSHOT:
        return (f"No puedo guardar la copia '{name}': solo nombres de laboratorio "
                f"eris_lab_<app> (nunca {_LAB_SNAPSHOT} ni tus copias propias).")
    try:
        err = _shut_down(target)
        if err:
            return err
        if name in _snapshot_names(target):
            d = _vbox("snapshot", target["name"], "delete", name, timeout=120)
            if d.returncode != 0:
                return f"No pude reemplazar la copia '{name}': {(d.stderr or '').strip()[:300]}"
        r = _vbox("snapshot", target["name"], "take", name, timeout=300)
        if r.returncode != 0:
            return f"No pude guardar la copia '{name}': {(r.stderr or '').strip()[:300]}"
        return ""
    except subprocess.TimeoutExpired:
        return f"Timeout al guardar la copia '{name}'"
    except FileNotFoundError:
        return f"VBoxManage no encontrado en: {_VBOXMANAGE}"
    except Exception as e:
        return str(e)


def vm_snapshot_restore(parameters: dict, player=None) -> dict:
    """Restore a lab snapshot, start the VM headless and wait until the guest
    runs a command (not a fixed sleep). Defaults to the clean base; pass
    ``snapshot`` to restore a prepared copy (eris_lab_<app>)."""
    target = _target(parameters)
    if target is None:
        return {"ok": False, "msg": _unknown_vm(parameters)}
    snapshot = str((parameters or {}).get("snapshot") or "").strip() or target["snapshot"]
    if not _is_lab_snapshot(snapshot):
        return {"ok": False, "msg": f"No puedo restaurar '{snapshot}': solo copias de "
                                    f"laboratorio (eris_lab_*), nunca tus snapshots propios."}
    mode = _network_mode(parameters)
    if mode is None:
        return {"ok": False, "msg": "Red desconocida: usá network='internet' (descargar e instalar) "
                                    "o network='aislada' (sin internet, para practicar ataques)."}
    try:
        err = _shut_down(target)
        if err:
            return {"ok": False, "msg": err}
        r = _vbox("snapshot", target["name"], "restore", snapshot, timeout=300)
        if r.returncode != 0:
            return {"ok": False, "msg": f"Error al restaurar: {r.stderr.strip()}"}
        _empty_missing_media(target)
        err = _protect(target, mode)
        if err:
            return {"ok": False, "msg": err}
        r2 = _vbox("startvm", target["name"], "--type", "headless", timeout=60)
        if r2.returncode != 0 and "already" not in (r2.stderr or "").lower():
            return {"ok": False, "msg": f"Error al arrancar: {r2.stderr.strip()}"}
        if not _guest_ready(target, timeout=240):
            return {"ok": False,
                    "msg": "La VM arrancó pero el guest no responde a guestcontrol "
                           "(revisá usuario y contraseña en vm_lab_credentials de config/api_keys.json)"}
        red = ("con internet (sin acceso a tu PC ni a tu red de casa)" if mode == "internet"
               else "aislada, sin internet")
        listo = "guest listo" if _desktop_ready(target) else \
            "guest listo, pero el escritorio del usuario todavía no abrió (winget puede fallar un rato)"
        return {"ok": True, "vm": target["name"], "network": mode,
                "msg": f"VM {target['name']} restaurada a {snapshot}, red {red}, {listo}"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "msg": "Timeout al restaurar/arrancar la VM"}
    except FileNotFoundError:
        return {"ok": False, "msg": f"VBoxManage no encontrado en: {_VBOXMANAGE}"}
    except Exception as e:
        return {"ok": False, "msg": str(e)}


# ── vm_exec ─────────────────────────────────────────────────────────────────

def vm_exec(parameters: dict, player=None) -> dict:
    """Run a shell command inside the VM (cmd.exe on Windows, /bin/sh on Linux).

    VBoxManage: --wait-stdout/--wait-stderr go BEFORE '--' (--wait-exit is gone in 7.x); after
    '--' only the process arguments, or stdout is not captured.
    """
    cmd = parameters.get("cmd") or parameters.get("command") or ""
    timeout = int(parameters.get("timeout", 60))
    if not cmd:
        return {"ok": False, "stdout": "", "stderr": "Parámetro 'cmd' requerido", "exit_code": -1}
    target = _target(parameters)
    if target is None:
        return {"ok": False, "stdout": "", "stderr": _unknown_vm(parameters), "exit_code": -1}
    _user, password = _guest_credentials(target)
    if not password:
        return {"ok": False, "stdout": "", "exit_code": -1,
                "stderr": "Password del guest vacío: Windows 11 no autentica en blanco. "
                          "Guardala en vm_lab_credentials de config/api_keys.json."}
    try:
        r = _guest_run(target, cmd, timeout=timeout + 15)
        return {"ok": r.returncode == 0, "stdout": r.stdout or "", "stderr": r.stderr or "",
                "exit_code": _guest_exit_code(r.returncode)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "stdout": "", "stderr": f"Timeout tras {timeout + 15}s", "exit_code": -1}
    except FileNotFoundError:
        return {"ok": False, "stdout": "", "stderr": f"VBoxManage no encontrado en: {_VBOXMANAGE}", "exit_code": -1}
    except Exception as e:
        # No fallback: a failed guestcontrol is a failed run (never a false success).
        return {"ok": False, "stdout": "", "stderr": f"guestcontrol falló: {e}", "exit_code": -1}


# ── vm_screenshot ───────────────────────────────────────────────────────────

def vm_screenshot(parameters: dict, player=None) -> dict:
    """Screenshot of the VM saved under data/training/screenshots/."""
    target = _target(parameters)
    if target is None:
        return {"ok": False, "path": "", "msg": _unknown_vm(parameters)}
    _SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = _SCREENSHOTS_DIR / f"screenshot_{timestamp}.png"
    try:
        r = _vbox("controlvm", target["name"], "screenshotpng", str(path), timeout=30)
        return {"ok": r.returncode == 0 and path.exists(), "path": str(path)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "path": ""}
    except FileNotFoundError:
        return {"ok": False, "path": f"VBoxManage no encontrado: {_VBOXMANAGE}"}
    except Exception as e:
        return {"ok": False, "path": str(e)}


# ── vm_file_exists ──────────────────────────────────────────────────────────

def vm_file_exists(parameters: dict, player=None) -> dict:
    """Whether a file or folder exists in the VM (guestcontrol stat)."""
    path = parameters.get("path", "")
    if not path:
        return {"exists": False, "msg": "Parámetro 'path' requerido"}
    target = _target(parameters)
    if target is None:
        return {"exists": False, "msg": _unknown_vm(parameters)}
    user, password = _guest_credentials(target)
    try:
        r = _vbox("guestcontrol", target["name"], "stat", "--username", user, "--password", password,
                  path, timeout=30)
        return {"exists": r.returncode == 0}  # stat exits 0 only when it exists
    except subprocess.TimeoutExpired:
        return {"exists": False, "msg": "Timeout"}
    except Exception:
        return {"exists": False}


# ── vm_process_running ──────────────────────────────────────────────────────

def vm_process_running(parameters: dict, player=None) -> dict:
    """Whether a process runs in the VM (tasklist on Windows, pgrep on Linux).

    A Spanish Windows says 'INFO: no hay tareas...' and an English one
    'INFO: No tasks are running...': both mean not running.
    """
    process_name = parameters.get("process_name", "")
    if not process_name:
        return {"running": False, "pid": None}
    target = _target(parameters)
    if target is None:
        return {"running": False, "pid": None, "msg": _unknown_vm(parameters)}
    try:
        if target["os"] == "linux":
            safe = "".join(c for c in process_name if c.isalnum() or c in "._-")
            r = _guest_run(target, f"pgrep -x {safe}", timeout=30)
            pids = [int(p) for p in (r.stdout or "").split() if p.isdigit()]
            return {"running": bool(pids), "pid": pids[0] if pids else None}
        r = _guest_run(target, f'tasklist /FI "IMAGENAME eq {process_name}" /FO CSV /NH', timeout=30)
        stdout = r.stdout or ""
        low = stdout.lower()
        if process_name.lower() in low and not any(m in low for m in ("no tasks", "no hay tareas")):
            for line in stdout.strip().splitlines():
                parts = line.strip('"').split('","')
                if len(parts) >= 2:
                    try:
                        return {"running": True, "pid": int(parts[1])}
                    except ValueError:
                        pass
            return {"running": True, "pid": None}
        return {"running": False, "pid": None}
    except Exception:
        return {"running": False, "pid": None}


# ── vm_status ───────────────────────────────────────────────────────────────

def vm_status(parameters: dict, player=None) -> dict:
    """The VM's state: running, paused or off, with its lab snapshot."""
    target = _target(parameters)
    if target is None:
        return {"state": "unknown", "msg": _unknown_vm(parameters)}
    raw = _vm_state(target)
    state = raw if raw in ("running", "paused") else "off"
    return {"vm": target["name"], "state": state, "vrde_port": _VRDE_PORT, "snapshot": target["snapshot"]}


# ── vm_power_off ────────────────────────────────────────────────────────────

def vm_power_off(parameters: dict, player=None) -> dict:
    """Turn the VM off (frees its memory). Its disk keeps whatever was done in it
    until the next restore."""
    target = _target(parameters)
    if target is None:
        return {"ok": False, "msg": _unknown_vm(parameters)}
    try:
        err = _shut_down(target)
    except FileNotFoundError:
        return {"ok": False, "msg": f"VBoxManage no encontrado en: {_VBOXMANAGE}"}
    except Exception as e:
        return {"ok": False, "msg": str(e)}
    if err:
        return {"ok": False, "msg": err}
    return {"ok": True, "vm": target["name"], "msg": f"VM {target['name']} apagada"}
