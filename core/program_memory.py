"""What ERIS knows about each program: how it is laid out and the jobs that already worked.

One JSON file per program in ``data/programs/`` (each PC keeps its own). A job is kept with
its real steps, so the same request again, also with another text, needs no model; one that
stops working is dropped. See odd/tasks/eris-programs.md.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "data" / "programs"
_LOCK = threading.RLock()
_MAX_JOBS, _MAX_LESSONS, _MAX_KEYS = 40, 12, 80
_NOISE = re.compile(r"\b(eris|porfa|por favor|please|gracias|dale|che|ahora|podes|puedes|podrias|quiero que|necesito que)\b")
_SAID = {"press": "apretar", "open": "abrir", "write": "escribir", "add": "agregar", "keys": "teclas", "down": "bajar",
         "up": "subir", "wait": "esperar"}


def slug(program: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", str(program).lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60] or "programa"


def _path(program: str) -> Path:
    return DIR / f"{slug(program)}.json"


def load(program: str) -> dict:
    """What she knows about a program; an unreadable guide is kept aside as ``.broken``."""
    path = _path(program)
    with _LOCK:
        try:
            guide = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(guide, dict):
                return guide
            raise ValueError("not a guide")
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            try:
                os.replace(path, path.with_suffix(".broken"))
            except OSError:
                pass
    return {"name": program}


def save(guide: dict) -> None:
    path = _path(guide["name"])
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(guide, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)


def everything() -> list:
    try:
        paths = sorted(DIR.glob("*.json"))
    except OSError:
        return []
    guides = []
    for path in paths:
        try:
            guide = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(guide, dict) and guide.get("name"):
                guides.append(guide)
        except (ValueError, OSError):
            continue
    return guides


def forget(program: str, job: str = "") -> bool:
    """Drop one job of a program, or everything she knows about it."""
    with _LOCK:
        if not job:
            try:
                _path(program).unlink()
                return True
            except OSError:
                return False
        guide = load(program)
        kept = [k for k in guide.get("known", []) if not (stems(job) & stems(k["goal"]))]
        if len(kept) == len(guide.get("known", [])):
            return False
        guide["known"] = kept
        save(guide)
        return True


# ── jobs: a request with holes, and the steps that did it ────────────────────

def _flat(text: str) -> str:
    """Lowercase without accents, one character per character, so positions still match."""
    return "".join((unicodedata.normalize("NFKD", c)[:1] or c).lower()[:1] or c for c in str(text))


def stems(text: str) -> set:
    return {w[:5] for w in re.findall(r"[a-z0-9]{3,}", _flat(text))}


def _bare(text: str) -> str:
    """The request without courtesy words and end marks."""
    text = re.sub(r"\s+", " ", str(text)).strip()
    flat = _flat(text)
    keep = [True] * len(text)
    for m in _NOISE.finditer(flat):
        keep[m.start():m.end()] = [False] * (m.end() - m.start())
    text = "".join(c for c, k in zip(text, keep) if k)
    return re.sub(r"\s+", " ", text).strip(" ,.;:!¡?¿")


def _holes(goal: str, steps: list) -> tuple:
    """(goal, steps) with every text that came from the request replaced by {1}, {2}…"""
    goal, steps, n = _bare(goal), [dict(s) for s in steps], 0
    for step in steps:
        text = str(step.get("text") or "").strip()
        at = _flat(goal).find(_flat(text)) if len(text) > 1 else -1
        if at < 0 or step["do"] not in ("write", "add"):
            continue
        n += 1
        goal = f"{goal[:at]}{{{n}}}{goal[at + len(text):]}"
        step["text"] = step["text"].replace(text, f"{{{n}}}", 1)  # its line breaks stay
    return goal, steps


def _values(template: str, goal: str) -> dict | None:
    """The texts of ``goal`` that fill the holes of ``template``, or None when it is another request."""
    goal, pattern = _bare(goal), ""
    for part in re.split(r"(\{\d+\})", template):
        pattern += f"(?P<h{part[1:-1]}>.+?)" if re.fullmatch(r"\{\d+\}", part) else re.escape(_flat(part))
    m = re.fullmatch(pattern, _flat(goal))
    if not m:
        return None
    return {name[1:]: goal[m.start(name):m.end(name)].strip(" \"'«»“”") for name in m.groupdict()}


def remember(program: str, goal: str, steps: list, proof: list) -> None:
    """Keep the steps that reached ``goal``; the newest way to do the same job wins."""
    if not steps:
        return
    goal, steps = _holes(goal, steps)
    with _LOCK:
        guide = load(program)
        known = [k for k in guide.get("known", []) if _flat(k["goal"]) != _flat(goal)]
        known.append({"goal": goal, "steps": steps, "proof": proof[:4], "times": 1, "fails": 0,
                      "last": time.strftime("%Y-%m-%d")})
        guide["known"] = known[-_MAX_JOBS:]
        save(guide)


def recall(guide: dict, goal: str) -> dict | None:
    """The job that is this same request, with its texts filled in, or None."""
    for job in reversed(guide.get("known", [])):
        values = _values(job["goal"], goal)
        if values is None or any(not v for v in values.values()):
            continue
        steps = [dict(s, text=re.sub(r"\{(\d+)\}", lambda m: values.get(m.group(1), m.group(0)), s.get("text") or ""))
                 for s in job["steps"]]
        return {**job, "steps": steps}
    return None


def score(program: str, goal: str, worked: bool) -> None:
    """A remembered job ran again: count it, and drop it after failing twice in a row."""
    with _LOCK:
        guide = load(program)
        for job in guide.get("known", []):
            if job["goal"] == goal:
                job["times"] += worked
                job["fails"] = 0 if worked else job.get("fails", 0) + 1
                job["last"] = time.strftime("%Y-%m-%d")
        guide["known"] = [j for j in guide.get("known", []) if j.get("fails", 0) < 2]
        save(guide)


def keep_keys(program: str, shown: dict) -> None:
    """The shortcuts the program itself shows in its menus, by the name of what they do."""
    with _LOCK:
        guide = load(program)
        keys = {**guide.get("keys", {}), **shown}
        if keys != guide.get("keys", {}):
            guide["keys"] = dict(list(keys.items())[-_MAX_KEYS:])
            save(guide)


def keep_menu(program: str, menu: str, options: list) -> None:
    """What a menu holds, seen while working: the next time its option is found without looking first."""
    with _LOCK:
        guide = load(program)
        if options and guide.get("menus", {}).get(menu) != options:
            guide["menus"] = {**guide.get("menus", {}), menu: options}
            save(guide)


def lesson(program: str, text: str) -> None:
    """Something she found out the hard way; the newest few are kept."""
    text = " ".join(str(text).split())[:200]
    with _LOCK:
        guide = load(program)
        if text and text not in guide.get("lessons", []):
            guide["lessons"] = [*guide.get("lessons", []), text][-_MAX_LESSONS:]
            save(guide)


# ── in words ─────────────────────────────────────────────────────────────────

def step_words(step: dict) -> str:
    verb, name, text = _SAID.get(step["do"], step["do"]), step.get("name") or "", step.get("text") or ""
    if step["do"] == "keys":
        return f"teclas {step.get('keys')}"
    if step["do"] in ("write", "add"):
        return f"{verb} «{text[:60]}» en «{name}»"
    return f"{verb} «{name}»" if name else verb


def _keys_words(keys: dict, wanted: set = frozenset()) -> str:
    """Name = shortcut, the ones the goal names first."""
    best = sorted(keys, key=lambda name: not (wanted & stems(name)))[:20]
    return "; ".join(f"{name} = {keys[name]}" for name in best)


def _job_words(job: dict) -> str:
    return f"«{job['goal']}»: " + " → ".join(step_words(s) for s in job["steps"])


def brief(guide: dict, goal: str) -> str:
    """What the model needs from the guide for this goal, in a few lines."""
    lines = []
    if guide.get("about"):
        lines.append(f"Qué es: {guide['about'][:200]}")
    wanted = stems(goal)
    jobs = sorted(guide.get("known", []), key=lambda j: -len(wanted & stems(j["goal"])))
    lines += [f"Ya te salió {_job_words(j)}"[:400] for j in jobs[:3] if wanted & stems(j["goal"])]
    how = sorted(guide.get("how", []), key=lambda h: -len(wanted & stems(h["tarea"])))
    lines += [f"Para {h['tarea']}: {h['pasos']}"[:300] for h in how[:5]]
    if guide.get("keys"):
        lines.append("Atajos que muestra el programa: " + _keys_words(guide["keys"], wanted))
    for label, key, most in (("Partes", "parts", 8), ("Otros atajos", "shortcuts", 15), ("Ojo", "lessons", 6)):
        if guide.get(key):
            lines.append(f"{label}: " + "; ".join(str(x)[:120] for x in guide[key][-most:]))
    menus = [f"{m} > {', '.join(items[:14])}" for m, items in (guide.get("menus") or {}).items()]
    if menus:
        lines.append("Menús: " + " | ".join(menus)[:900])
    return "\n".join(lines)


def tell(guide: dict) -> str:
    """The guide for the owner, or for her to talk about the program."""
    lines = [f"{guide['name']}: {guide.get('about') or 'todavía no lo estudié entero'}"]
    if guide.get("parts"):
        lines.append("Partes: " + "; ".join(guide["parts"]))
    if guide.get("menus"):
        lines.append("Menús: " + ", ".join(guide["menus"]))
    if guide.get("known"):
        lines.append("Ya lo hice y me sale: " + "; ".join(_job_words(j) for j in guide["known"][-10:]))
    if guide.get("how"):
        lines.append("Sé cómo se hace (todavía sin probar): " + "; ".join(h["tarea"] for h in guide["how"]))
    shortcuts = [*([_keys_words(guide["keys"])] if guide.get("keys") else []), *guide.get("shortcuts", [])]
    if shortcuts:
        lines.append("Atajos: " + "; ".join(shortcuts))
    if guide.get("lessons"):
        lines.append("Aprendí: " + "; ".join(guide["lessons"]))
    return "\n".join(lines)
