"""memory_manager.py — Long-term memory manager."""
import sys
import threading
from pathlib import Path

from core import safe_json

def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent

BASE_DIR = get_base_dir()
MEMORY_PATH = BASE_DIR / "memory" / "long_term.json"

MAX_VALUE_LENGTH = 500
MEMORY_MAX_CHARS = 4000     # of it in the prompt; the file keeps everything
_lock = threading.RLock()
_SERIAL_QUEUE = None
_pending_memory = None


def _empty_memory() -> dict:
    return {
        "notes": {},
        "habits": {},
        "preferences": {},
        "context": {}
    }


def _debounced_save(memory: dict) -> None:
    """Marcar el estado pendiente y despertar el hilo que hara el flush (coalesce)."""
    global _pending_memory
    _pending_memory = memory
    global _SERIAL_QUEUE
    if _SERIAL_QUEUE is None:
        _SERIAL_QUEUE = _SerialQueue()
    _SERIAL_QUEUE.push()


def _flush_pending() -> None:
    """Sincronico: vuelca el ultimo estado pendiente a disco (llamado bajo _lock)."""
    global _pending_memory
    memory = _pending_memory
    _pending_memory = None
    if memory is None:
        return
    try:
        safe_json.save(MEMORY_PATH, memory, indent=2)
    except Exception as e:
        print(f"[Memory] Error saving: {e}")


class _SerialQueue:
    """Hilo dedicado que ejecuta los flushes en orden y sin overlap."""

    def __init__(self):
        self._next = threading.Event()
        self._run = True
        self._thread = threading.Thread(target=self._loop, name="eris-memory-save", daemon=True)
        self._thread.start()

    def push(self):
        self._next.set()

    def _loop(self):
        while self._run:
            self._next.wait()
            self._next.clear()
            with _lock:
                _flush_pending()


def load_memory() -> dict:
    """The long-term memory; OSError when the file stays held, so nobody writes over it."""
    with _lock:
        if _pending_memory is not None:
            _flush_pending()      # no devolver estado viejo si hay uno pendiente
        return safe_json.load(MEMORY_PATH) or _empty_memory()

def save_memory(memory: dict) -> None:
    """Schedule a save to disk (atomic write, debounced, serialized)."""
    with _lock:
        _debounced_save(memory)

def _recursive_update(d: dict, u: dict) -> dict:
    for k, v in u.items():
        if isinstance(v, dict) and k in d and isinstance(d[k], dict):
            _recursive_update(d[k], v)
        else:
            d[k] = v
    return d

def _truncate_value(val: str) -> str:
    if len(val) > MAX_VALUE_LENGTH:
        return val[:MAX_VALUE_LENGTH] + "... [truncated]"
    return val

def _all_entries(mem: dict) -> list[tuple[str, str, str]]:
    entries = []
    for cat, keys in mem.items():
        if not isinstance(keys, dict):
            continue
        for k, v in keys.items():
            if isinstance(v, dict) and "value" in v:
                entries.append((cat, k, str(v["value"])))
            else:
                entries.append((cat, k, str(v)))
    return entries

def _what_fits(entries: list) -> list:
    """Who her owner is, then the newest entries, up to what the prompt may hold."""
    kept, room = set(), MEMORY_MAX_CHARS
    for i in sorted(range(len(entries)), key=lambda i: (entries[i][0] != "identity", -i)):
        room -= sum(map(len, entries[i])) + 6
        if room < 0:
            break
        kept.add(i)
    return [entry for i, entry in enumerate(entries) if i in kept]

def update_memory(updates: dict) -> None:
    """Recursively update the memory with updates; long values are cut, nothing is dropped."""
    mem = load_memory()
    # Apply truncation
    truncated_updates = {}
    for cat, items in updates.items():
        truncated_updates[cat] = {}
        if isinstance(items, dict):
            for k, val_info in items.items():
                if isinstance(val_info, dict) and "value" in val_info:
                    val_str = _truncate_value(str(val_info["value"]))
                    truncated_updates[cat][k] = {"value": val_str}
                else:
                    truncated_updates[cat][k] = _truncate_value(str(val_info))
        else:
            truncated_updates[cat] = items

    save_memory(_recursive_update(mem, truncated_updates))

def remember(category: str, key: str, value: str) -> None:
    """Store a single memory value."""
    update_memory({category: {key: {"value": value}}})

def forget(category: str, key: str) -> None:
    """Remove a single memory value."""
    mem = load_memory()
    if category in mem and key in mem[category]:
        del mem[category][key]
        save_memory(mem)

def forget_memory() -> None:
    """Clear all memory."""
    save_memory(_empty_memory())

def format_memory_for_prompt(memory: dict) -> str:
    """Format memory dict into a system prompt segment."""
    known = _all_entries(memory)
    if not known:
        return ""
    entries = _what_fits(known)

    lines = ["[LONG-TERM MEMORY & USER CONTEXT]"]
    current_cat = None
    for cat, k, v in sorted(entries, key=lambda x: x[0]):
        if cat != current_cat:
            lines.append(f"\n* {cat.upper()}:")
            current_cat = cat
        lines.append(f"  - {k}: {v}")
    if len(entries) < len(known):
        lines.append(f"\n(y {len(known) - len(entries)} cosas más guardadas)")
    return "\n".join(lines) + "\n"
