import os
import json
import subprocess
import threading
import time
from datetime import datetime

from core.user_folders import folder as user_folder

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
LOG_FILE = os.path.join(DATA_DIR, "ransomware_log.json")

_monitoring = False
_monitor_thread = None
_RANSOM_EXTS = frozenset({".encrypted", ".locked", ".crypto", ".crypt", ".enc"})
_MASS_RENAME_THRESHOLD = 3
_watch_dirs = [
    str(user_folder("documents")),
    str(user_folder("desktop")),
    str(user_folder("pictures")),
    str(user_folder("downloads")),
]


def _load_log():
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r") as f:
            return json.load(f)
    return {
        "events": [],
        "quarantined": [],
        "whitelist": [],
        "monitoring": False,
        "stats": {"files_renamed": 0, "files_modified": 0, "alerts": 0}
    }


def _save_log(data):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(LOG_FILE, "w") as f:
        json.dump(data, f, indent=2)


def _record_event(event_type, details, severity="medium"):
    data = _load_log()
    event = {
        "type": event_type,
        "details": details,
        "severity": severity,
        "timestamp": datetime.now().isoformat()
    }
    data["events"].append(event)
    data["stats"]["alerts"] = data["stats"].get("alerts", 0) + 1
    if len(data["events"]) > 500:
        data["events"] = data["events"][-500:]
    _save_log(data)


def _run_ps(command):
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True, text=True, timeout=30
    )
    return result.stdout.strip(), result.stderr.strip(), result.returncode


def ransomware_shield(parameters: dict, player=None) -> str:
    action = parameters.get("action", "status").lower()

    if action == "status":
        return _protection_status()
    elif action == "scan":
        return _scan_system()
    elif action == "monitor":
        return _start_monitor(parameters)
    elif action == "stop":
        return _stop_monitor()
    elif action == "quarantine":
        return _quarantine(parameters)
    elif action == "log":
        return _detection_log(parameters)
    elif action == "whitelist":
        return _manage_whitelist(parameters)
    elif action in ("incidents", "incidentes"):
        from core import self_defense_watcher as sdw
        items = sdw.list_incidents(int(parameters.get("limit", 20)))
        if not items:
            return "No correlated self-defense incidents recorded."
        return "\n".join(
            f"  [{i['severity'].upper()}] {i['id']} ({i['outcome']}) {i['kind']}: {i['summary']}"
            for i in reversed(items)
        )
    elif action in ("lessons", "lecciones"):
        from core import self_defense_watcher as sdw
        lessons = sdw.list_lessons()
        if not lessons:
            return "No self-defense lessons recorded."
        return "\n".join(
            f"  - {l['pattern_key']} (count={l['count']}, undone={l['undone_count']}, suppress_auto={l['suppress_auto']})"
            for l in lessons
        )
    elif action == "undo":
        from core import self_defense_watcher as sdw
        res = sdw.undo_incident(str(parameters.get("id") or ""))
        if res.get("ok"):
            return f"Deshecho: {res['incident']['id']} ({len(res.get('results', []))} acción(es))."
        return f"No se pudo deshacer: {res.get('error', 'sin acciones reversibles')}"
    elif action in ("resume", "reanudar"):
        from core import self_defense_watcher as sdw
        tool = str(parameters.get("tool") or parameters.get("process") or "").strip()
        if sdw.resume_tool(tool):
            return f"Tool reanudada: {tool}"
        return f"La tool '{tool}' no estaba pausada."
    else:
        return f"Unknown action: {action}. Valid: status, scan, monitor, stop, quarantine, log, whitelist, incidents, lessons, undo, resume"


def _protection_status():
    data = _load_log()
    lines = [
        f"Ransomware Shield Status:",
        f"  Monitoring: {_monitoring}",
        f"  Total alerts: {data['stats'].get('alerts', 0)}",
        f"  Files renamed: {data['stats'].get('files_renamed', 0)}",
        f"  Files modified: {data['stats'].get('files_modified', 0)}",
        f"  Quarantined processes: {len(data.get('quarantined', []))}",
        f"  Whitelisted: {len(data.get('whitelist', []))}",
        f"  Watch directories: {len(_watch_dirs)}",
    ]
    last_event = data["events"][-1] if data["events"] else None
    if last_event:
        lines.append(f"  Last event: [{last_event['severity']}] {last_event['type']} at {last_event['timestamp']}")
    return "\n".join(lines)


def _scan_system():
    findings = []

    ps_cmd = (
        "Get-WmiObject Win32_Process | "
        "Select-Object ProcessId, Name, CommandLine, CreationDate | "
        "ConvertTo-Json -Compress"
    )
    out, err, rc = _run_ps(ps_cmd)
    if rc == 0 and out:
        try:
            procs = json.loads(out)
            if isinstance(procs, dict):
                procs = [procs]

            sus_keywords = [
                "vssadmin delete shadows", "bcdedit /set",
                "wmic shadowcopy delete", "cipher /w",
                "icacls", "attrib -h -r -s",
                "del /f /q", "cipher /s:"
            ]

            for p in procs:
                cmdline = (p.get("CommandLine") or "").lower()
                name = (p.get("Name") or "").lower()
                for kw in sus_keywords:
                    if kw in cmdline:
                        findings.append(
                            f"SUSPICIOUS PROCESS: {p.get('Name')} (PID: {p.get('ProcessId')}) "
                            f"CMD: {cmdline[:100]}"
                        )
                        _record_event("suspicious_process",
                            f"{p.get('Name')} PID:{p.get('ProcessId')} - {kw}",
                            "high")
                        break
                ransom_exts = [".encrypted", ".locked", ".crypto", ".crypt", ".enc"]
                for ext in ransom_exts:
                    if ext in name:
                        findings.append(f"RANSOMWARE-LIKE PROCESS: {p.get('Name')} (PID: {p.get('ProcessId')})")
                        _record_event("ransomware_process",
                            f"{p.get('Name')} PID:{p.get('ProcessId')}", "critical")
        except json.JSONDecodeError:
            pass

    ps_shadow = "vssadmin list shadows 2>&1"
    out2, err2, rc2 = _run_ps(ps_shadow)
    if "deleted" in (out2 + err2).lower():
        findings.append("WARNING: Volume Shadow Copies may have been deleted!")
        _record_event("shadow_delete", "Shadow copies deleted", "critical")

    ps_ransom = (
        "Get-ChildItem -Path $env:USERPROFILE -Recurse -Include "
        "*.encrypted,*.locked,*.crypto,*.crypt,*.enc -ErrorAction SilentlyContinue | "
        "Select-Object FullName, LastWriteTime | "
        "ConvertTo-Json -Compress"
    )
    out3, err3, rc3 = _run_ps(ps_ransom)
    if rc3 == 0 and out3:
        try:
            rfiles = json.loads(out3)
            if isinstance(rfiles, dict):
                rfiles = [rfiles]
            if rfiles:
                findings.append(f"RANSOMWARE-ENCRYPTED FILES FOUND ({len(rfiles)}):")
                for rf in rfiles[:10]:
                    findings.append(f"  - {rf.get('FullName')} ({rf.get('LastWriteTime')})")
                _record_event("encrypted_files", f"{len(rfiles)} encrypted files found", "critical")
        except json.JSONDecodeError:
            pass

    if findings:
        return f"SCAN RESULTS - {len(findings)} issue(s):\n" + "\n".join(findings)
    return "Scan complete. No ransomware indicators detected."


def _scan_watch_dir(watch_dir: str, prev: dict) -> tuple[dict, dict]:
    """Snapshot a directory and detect modifications, renames, and ransomware extensions."""
    current_files = {}
    for root, _dirs, files in os.walk(watch_dir):
        for name in files:
            fp = os.path.join(root, name)
            try:
                stat = os.stat(fp)
                current_files[fp] = {
                    "mtime": stat.st_mtime,
                    "size": stat.st_size,
                    "ino": getattr(stat, "st_ino", 0),
                    "dev": getattr(stat, "st_dev", 0),
                }
            except OSError:
                pass

    modifications = 0
    rename_events = []
    suspicious_new = []

    if prev:
        disappeared = {fp: info for fp, info in prev.items() if fp not in current_files}
        appeared = {fp: info for fp, info in current_files.items() if fp not in prev}

        # Match renames by OS file identity (dev, ino) first.
        by_id: dict[tuple[int, int], list[str]] = {}
        for old_fp, info in disappeared.items():
            ino = info.get("ino", 0)
            if ino:
                by_id.setdefault((info.get("dev", 0), ino), []).append(old_fp)

        matched_old = set()
        matched_new = set()
        for new_fp, info in appeared.items():
            ino = info.get("ino", 0)
            if not ino:
                continue
            candidates = [p for p in by_id.get((info.get("dev", 0), ino), []) if p not in matched_old]
            if candidates:
                old_fp = candidates[0]
                matched_old.add(old_fp)
                matched_new.add(new_fp)
                ext = os.path.splitext(new_fp)[1].lower()
                rename_events.append({
                    "event": "rename",
                    "old_path": old_fp,
                    "new_path": new_fp,
                    "suspicious_ext": ext in _RANSOM_EXTS,
                })

        # Fallback for filesystems without stable inode numbers: match exact (size, mtime).
        by_meta: dict[tuple[int, float], list[str]] = {}
        for old_fp, info in disappeared.items():
            if old_fp not in matched_old:
                by_meta.setdefault((info.get("size", -1), info.get("mtime", -1.0)), []).append(old_fp)

        for new_fp, info in appeared.items():
            if new_fp in matched_new:
                continue
            candidates = [p for p in by_meta.get((info.get("size", -1), info.get("mtime", -1.0)), []) if p not in matched_old]
            if candidates:
                old_fp = candidates[0]
                matched_old.add(old_fp)
                matched_new.add(new_fp)
                ext = os.path.splitext(new_fp)[1].lower()
                rename_events.append({
                    "event": "rename",
                    "old_path": old_fp,
                    "new_path": new_fp,
                    "suspicious_ext": ext in _RANSOM_EXTS,
                })

        for fp, info in current_files.items():
            if fp in prev:
                if info["mtime"] != prev[fp]["mtime"]:
                    modifications += 1
            elif fp not in matched_new:
                ext = os.path.splitext(fp)[1].lower()
                if ext in _RANSOM_EXTS:
                    suspicious_new.append(fp)
                    _record_event("new_encrypted_file", fp, "critical")

    renames = len(rename_events)
    if prev and (renames or modifications):
        data = _load_log()
        data["stats"]["files_renamed"] = data["stats"].get("files_renamed", 0) + renames
        data["stats"]["files_modified"] = data["stats"].get("files_modified", 0) + modifications
        _save_log(data)

    for ev in rename_events:
        _record_event(
            "file_renamed",
            f"{ev['old_path']} -> {ev['new_path']}",
            "high" if ev["suspicious_ext"] else "low",
        )

    suspicious_renames = [e for e in rename_events if e["suspicious_ext"]]
    if suspicious_renames or renames >= _MASS_RENAME_THRESHOLD or suspicious_new:
        from core import self_defense_watcher as sdw
        kind = "ransomware_extension" if (suspicious_renames or suspicious_new) else "mass_rename"
        severity = "critical" if (suspicious_renames and renames >= _MASS_RENAME_THRESHOLD) else "high"
        evidence = list(rename_events) + [{"event": "new_encrypted_file", "path": p} for p in suspicious_new]
        sdw.handle_detection(
            kind=kind,
            severity=severity,
            pattern_key=f"{kind}:{watch_dir}",
            summary=f"{renames} rename(s) and {len(suspicious_new)} encrypted file(s) detected in {watch_dir}",
            evidence=evidence,
            responses=[],
        )

    return current_files, {
        "renames": renames,
        "modifications": modifications,
        "rename_events": rename_events,
        "suspicious_new": suspicious_new,
    }


def _start_monitor(parameters: dict):
    global _monitoring, _monitor_thread
    if _monitoring:
        return "Monitor is already running."

    _monitoring = True
    interval = parameters.get("interval", 30)

    def _monitor_loop():
        file_snapshots = {}
        while _monitoring:
            for watch_dir in _watch_dirs:
                if not os.path.exists(watch_dir):
                    continue
                try:
                    prev = file_snapshots.get(watch_dir, {})
                    current_files, _ = _scan_watch_dir(watch_dir, prev)
                    file_snapshots[watch_dir] = current_files
                except Exception:
                    pass
            time.sleep(interval)

    _monitor_thread = threading.Thread(target=_monitor_loop, daemon=True)
    _monitor_thread.start()

    data = _load_log()
    data["monitoring"] = True
    _save_log(data)

    return (
        f"Ransomware monitoring started (interval: {interval}s).\n"
        f"Watching {len(_watch_dirs)} directories."
    )


def _stop_monitor():
    global _monitoring
    _monitoring = False
    data = _load_log()
    data["monitoring"] = False
    _save_log(data)
    return "Ransomware monitoring stopped."


def _quarantine(parameters: dict):
    """Apply reversible file quarantine, or request owner approval for process termination."""
    path = parameters.get("path", "")
    pid = parameters.get("pid", "")

    if path and not pid:
        from actions import security_scanner as ss
        result = ss.quarantine_file(str(path), reason="ransomware_shield")
        if result.get("ok"):
            _record_event("quarantine_file", f"{path} -> {result['quarantine_path']}", "high")
            return f"Archivo movido a cuarentena reversible ({result['id']}): {result['quarantine_path']}"
        return f"Error moviendo a cuarentena: {result.get('error', 'desconocido')}"

    if not pid:
        return "'path' or 'pid' parameter required."
    if not str(pid).strip().isdigit():
        return "Error: 'pid' tiene que ser un número."
    pid = int(pid)

    # Owner policy: never terminate processes autonomously; record a pending approval request.
    from core import self_defense_watcher as sdw
    incident = sdw.handle_detection(
        kind="process_termination_request",
        severity="high",
        pattern_key=f"kill_process:{pid}",
        summary=f"Solicitud de terminar el proceso {pid}; requiere aprobación explícita del dueño",
        evidence=[{"event": "process_quarantine_request", "pid": pid}],
        responses=[{"kind": "kill_process", "target": str(pid)}],
    )

    data = _load_log()
    data["quarantined"].append({
        "pid": pid,
        "timestamp": datetime.now().isoformat(),
        "result": "awaiting_owner_approval",
        "incident_id": incident["id"],
    })
    _save_log(data)

    _record_event("quarantine_requested", f"Process {pid} termination awaiting owner approval ({incident['id']})", "high")
    return (
        f"No terminé el proceso {pid}: terminar procesos requiere aprobación explícita del dueño "
        f"(incidente {incident['id']}). Usá contención reversible (quarantine con path, bloquear conexión o pausar tool) "
        f"mientras esperás su confirmación."
    )


def _detection_log(parameters: dict):
    data = _load_log()
    events = data.get("events", [])
    limit = parameters.get("limit", 20)
    if not events:
        return "No ransomware events detected."

    recent = events[-limit:]
    lines = [f"Detection Log ({len(recent)} of {len(events)}):"]
    for e in reversed(recent):
        lines.append(f"  [{e['severity'].upper()}] {e['timestamp']} - {e['type']}: {e['details']}")
    return "\n".join(lines)


def _manage_whitelist(parameters: dict):
    sub_action = parameters.get("sub_action", "list")
    data = _load_log()

    if sub_action == "add":
        process = parameters.get("process", "")
        if not process:
            return "'process' parameter required."
        data["whitelist"].append({
            "process": process,
            "added": datetime.now().isoformat()
        })
        _save_log(data)
        return f"Whitelisted: {process}"

    elif sub_action == "remove":
        process = parameters.get("process", "")
        data["whitelist"] = [w for w in data["whitelist"] if w.get("process") != process]
        _save_log(data)
        return f"Removed from whitelist: {process}"

    elif sub_action == "list":
        wl = data.get("whitelist", [])
        if not wl:
            return "Whitelist is empty."
        lines = [f"Whitelist ({len(wl)}):"]
        for w in wl:
            lines.append(f"  - {w['process']} (added: {w.get('added', 'N/A')})")
        return "\n".join(lines)

    return "Unknown sub_action. Use: add, remove, list"
