"""What ERIS knows about her owner, in one place they can see, correct and delete.

Her notes are in ``memory/about_owner.json`` (per PC, never in git): short facts in
the third person, each with its kind, the day it was told and the words it comes
from. `core.owner_notes` writes them after a talk; ``[RECORDAR: ...]`` and
"acordate de que..." write here too. Older parts of ERIS keep facts in seven more
places (`_stores`): they are listed, corrected and deleted from here as well, and
reach her prompt by their own way. What is forgotten waits a week in the same file,
so "deshacé" brings it back. Idea: Capri desktop, ideas only.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, fields
from datetime import date, timedelta
from pathlib import Path

from core import safe_json
from core.program_ui import fold

BASE = Path(__file__).resolve().parent.parent
PATH = BASE / "memory" / "about_owner.json"
KINDS = {"quien": "Quién sos", "persona": "Tu gente", "gusto": "Lo que te gusta", "proyecto": "Tus proyectos", "plan": "Tus planes",
         "cosa": "Otras cosas", "momento": "Momentos", "pregunta": "Lo que te quiero preguntar"}
OWN = "own"
NAME = "trato:nombre"      # it can be corrected, never deleted: she needs a name to call
MAX_TEXT = 240
NOTE_CHARS = 1500          # what the note of a turn may hold
PLAN_DAYS = 30             # a plan without a date is old news after this
BIN_DAYS, BIN_MOST = 7, 50

_LOCK = threading.RLock()


@dataclass(frozen=True)
class Fact:
    id: str
    kind: str
    text: str
    day: str = ""          # when it was told, 2026-12-28
    said: str = ""         # the owner's own words
    until: str = ""        # the last day of a plan
    fixed: bool = False


# ── words ──

_EMPTY = frozenset("a al ante aun aún con de del desde el él ella en es esa ese eso esta está este esto ha hay la las le les lo los me mi mí mis "
                   "mucha mucho muy o para pero por porque que qué se si sí su sus tan te tu tú tus un una uno unos unas y yo vos the and of to "
                   "in is".split())      # with their accents: "té" is not "te"
_PLAIN = frozenset("gusta gustan encanta encantan llama llaman tiene vive trabaja estudia quiere quiero tengo vivo soy sos cosa cosas sobre "
                   "acerca dato algo".split())      # a verb alone does not say which fact it is
_NOT = frozenset("no nunca jamas ya tampoco dejo".split())
_SECRET = re.compile(r"\b(?:contrasen\w*|passwords?|claves?|pin|cvv|tokens?|api ?keys?)\b.*?(?:\b(?:es|son|era)\b|[:=])\s*\S", re.DOTALL)
_DATE = re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b|\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b")
_LONG_NUMBER = re.compile(r"\d(?:[ -]?\d){6,}")     # a card, a document, an account, a phone


def _line(text: str) -> str:
    """One line, never longer than a fact should be."""
    text = " ".join(str(text or "").split())
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT - 1].rsplit(" ", 1)[0] + "…"


def _words(text: str) -> list:
    return [fold(w) for w in re.findall(r"[^\W_]+", str(text or "").lower()) if w not in _EMPTY]


def _forms(word: str) -> set:
    """The word and its singulars: "cafes" is also "cafe", "canciones" is also "cancion"."""
    return {word, *(word[:-n] for n, end in ((1, "s"), (2, "es")) if word.endswith(end) and len(word) - n >= 3)}


def _alike(a: str, b: str) -> bool:
    return bool(_forms(a) & _forms(b))


def _secret(text: str) -> bool:
    from core.ai_watch import redact
    return bool("[REDACTED]" in redact(text) or _SECRET.search(fold(text)) or _LONG_NUMBER.search(_DATE.sub(" ", text)))


def _inside(short: list, long: list) -> bool:
    """Every word of `short` is in `long`, in the same order."""
    rest = iter(long)
    return all(any(_alike(word, other) for other in rest) for word in short)


def _compare(new: str, old: str) -> str:
    """"same" (nothing new), "more" (the old fact with more in it), "turned" (now the opposite) or ""."""
    fresh, known = _words(new), _words(old)
    if fresh == known:
        return "same"
    sign = [bool(_NOT & set(words)) for words in (fresh, known)]
    fresh, known = ([w for w in words if w not in _NOT] for words in (fresh, known))
    if not set(fresh) - _PLAIN or not set(known) - _PLAIN:
        return ""
    equal = set(fresh) == set(known)
    if sign[0] != sign[1]:
        return "turned" if equal else ""
    return "same" if equal or _inside(fresh, known) else "more" if _inside(known, fresh) else ""


# ── the file ──

def _load() -> dict:
    data = safe_json.load(PATH)
    return {"facts": [r for r in data.get("facts") or [] if isinstance(r, dict) and r.get("text")],
            "gone": [r for r in data.get("gone") or [] if isinstance(r, dict) and r.get("text")],
            "reading": data.get("reading") if isinstance(data.get("reading"), dict) else {}}


def _save(data: dict, now: float | None = None) -> None:
    now = time.time() if now is None else now
    data["gone"] = [g for g in data["gone"] if now - float(g.get("at") or 0) < BIN_DAYS * 86400][-BIN_MOST:]
    safe_json.save(PATH, data)


def _day(now: float | None) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(now))


def _fact(row: dict) -> Fact:
    known = {f.name for f in fields(Fact)} - {"id", "fixed"}
    return Fact(id=f"{OWN}:{row.get('id')}", **{k: str(v) for k, v in row.items() if k in known})


def reading(**changes) -> dict:
    """What `core.owner_notes` remembers between readings; `changes` are saved."""
    with _LOCK:
        data = _load()
        if changes:
            data["reading"].update(changes)
            _save(data)
        return dict(data["reading"])


def tidy(now: float | None = None) -> None:
    """Take out of the disk what was forgotten more than a week ago."""
    now = time.time() if now is None else now
    with _LOCK:
        data = _load()
        if any(now - float(g.get("at") or 0) >= BIN_DAYS * 86400 for g in data["gone"]):
            _save(data, now)


# ── what she knows ──

def everything() -> list[Fact]:
    """Every fact, the older stores first; one that fails is left out."""
    found = []
    for name, store in _OLD.items():
        try:
            found += [Fact(f"{name}:{key}", kind, text, day, fixed=f"{name}:{key}" == NAME) for key, kind, text, day in store.read()]
        except Exception as exc:
            print(f"[ERIS] Could not read what she keeps in {name}: {exc}")
    with _LOCK:
        return found + [_fact(row) for row in _load()["facts"]]


def get(fact_id: str) -> Fact | None:
    return next((f for f in everything() if f.id == fact_id), None)


def _known(text: str) -> Fact | None:
    return next((f for f in everything() if f.kind != "pregunta" and _compare(text, f.text) == "same"), None)


def refusal(text: str) -> str:
    """Why `add` or `change` did not keep it, in her words; "" when it would."""
    text = _line(text)
    if len(text) < 4:
        return "No entendí qué tengo que recordar."
    if _secret(text):
        return "Eso parece una clave o un número de tarjeta, de documento o de teléfono: esas cosas no las guardo."
    known = _known(text)
    return f"Eso ya lo tenía anotado: {known.text}" if known else ""


def add(text: str, kind: str = "cosa", said: str = "", until: str = "", now: float | None = None) -> Fact | None:
    """Keep one fact; None when it says nothing, is a secret or is known already.

    A fact that only says more than one of hers, or the opposite, takes its place.
    """
    text = _line(text)
    with _LOCK:
        if refusal(text):
            return None
        data = _load()
        row = next((r for r in data["facts"] if _compare(text, r["text"]) in ("more", "turned")), None)
        if row is None:
            row = {"id": uuid.uuid4().hex[:10]}
            data["facts"].append(row)
        row.update(kind=kind if kind in KINDS else "cosa", text=text, day=_day(now), said=_line(said), until=until)
        _save(data, now)
        return _fact(row)


def change(fact_id: str, text: str, kind: str = "", said: str = "", until: str = "", now: float | None = None) -> Fact | None:
    """The same fact with other words, kept where it was; None when it cannot be."""
    text, (name, _, key) = _line(text), str(fact_id).partition(":")
    if len(text) < 2 or _secret(text):
        return None
    with _LOCK:
        if name != OWN:
            before = get(fact_id)
            return get(f"{name}:{_OLD[name].write(key, text)}") if before else None
        data = _load()
        row = next((r for r in data["facts"] if r.get("id") == key), None)
        if row is None:
            return None
        row.update(kind=kind if kind in KINDS else row.get("kind", "cosa"), text=text, day=_day(now), said=_line(said), until=until or row.get("until", ""))
        _save(data, now)
        return _fact(row)


def rename(name: str) -> None:
    """How her owner is called, wherever the name is kept."""
    _Relationship().write("nombre", _line(name)[:40])


def forget(fact_id: str, now: float | None = None) -> Fact | None:
    """Take one fact out, wherever it is; it can come back for a week (`undo`)."""
    with _LOCK:
        fact = get(fact_id)
        if fact is None or fact.fixed:
            return None
        name, _, key = fact.id.partition(":")
        if name != OWN:
            _OLD[name].drop(key)
        data = _load()
        data["facts"] = [r for r in data["facts"] if f"{OWN}:{r.get('id')}" != fact.id]
        data["gone"].append({**asdict(fact), "at": time.time() if now is None else now})
        _save(data, now)
        return fact


def undo(now: float | None = None) -> Fact | None:
    """Bring back the last fact forgotten this week."""
    with _LOCK:
        data = _load()
        now = time.time() if now is None else now
        row = data["gone"].pop() if data["gone"] else None
        if row is None or now - float(row.get("at") or 0) >= BIN_DAYS * 86400:
            return None
        name, _, key = str(row.get("id")).partition(":")
        if name != OWN and name in _OLD:
            _save(data, now)
            return get(f"{name}:{_OLD[name].write(key, row['text'])}")
        row = {k: row.get(k, "") for k in ("kind", "text", "day", "said", "until")}
        data["facts"].append({"id": key, **row})
        _save(data, now)
        return _fact(data["facts"][-1])


def forget_all() -> int:
    """Everything but the name, for good: nothing waits in the bin and old talks are not read again."""
    with _LOCK:
        gone = [f for f in everything() if not f.fixed]
        for f in gone:
            name, _, key = f.id.partition(":")
            if name != OWN:
                _OLD[name].drop(key)
        from core import memory_tags
        memory_tags.drop()
        data = _load()
        data.update(facts=[], gone=[])
        data["reading"]["until"] = time.time()
        _save(data)
        return len(gone)


def find(words: str) -> list[Fact]:
    """The facts meant by the owner's words, the best matches only."""
    asked = _words(words)
    named = [w for w in asked if w not in _PLAIN and w not in _NOT] or asked
    scored = [(sum(any(_alike(a, b) for b in _words(f.text)) for a in named), f) for f in everything()]
    best = max((hits for hits, _ in scored), default=0)
    return [f for hits, f in scored if hits == best] if named and best * 2 >= len(named) else []


# ── the note of each turn ──

def _over(fact: Fact, today: date) -> bool:
    """A plan whose day passed, or without a date and told long ago."""
    if fact.kind != "plan":
        return False
    try:
        last = date.fromisoformat(fact.until) + timedelta(days=3) if fact.until else date.fromisoformat(fact.day) + timedelta(days=PLAN_DAYS)
    except ValueError:
        return False
    return today > last


def note(message: str = "", now: float | None = None) -> str:
    """``[LO QUE SABÉS DE ...]`` for the owner's own chats: her notes, what matters now first."""
    from core import owner
    today = date.fromisoformat(_day(now))
    with _LOCK:
        facts = [f for f in map(_fact, _load()["facts"]) if not _over(f, today)]
    if not facts:
        return ""
    named = [w for w in _words(message) if w not in _PLAIN]
    order = list(KINDS)

    def weight(i: int) -> tuple:
        f = facts[i]
        spoken_of = any(_alike(a, b) for a in named for b in _words(f.text))
        return (not spoken_of, order.index(f.kind) if f.kind in ("quien", "persona") else 2, -i)

    room, chosen = NOTE_CHARS, []
    for i in sorted(range(len(facts)), key=weight):
        f = facts[i]
        line = f"- {f.text}" + (f" (lo contó el {f.day[8:10]}/{f.day[5:7]})" if f.kind == "plan" and f.day else "")
        if len(line) < room:
            room -= len(line) + 1
            chosen.append((order.index(f.kind), i, line))
    return (f"[LO QUE SABÉS DE {owner.owner_label()}] Lo fuiste anotando de sus charlas. Usalo solo cuando venga al caso, con naturalidad y "
            "sin recitarlo; si ahora te dice otra cosa, vale lo de ahora.\n" + "\n".join(line for _, _, line in sorted(chosen)))


# ── the older stores ──

def _mark(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:10]


def _value(text: str, label: str) -> str:
    """What follows the label a store shows: "color: azul" is "azul"."""
    return text[len(label):].strip() if fold(text).startswith(fold(label)) else text


class _LongTerm:
    """memory/long_term.json: {category: {key: {"value": ...}}}."""
    KIND = {"identity": "quien", "habits": "quien", "preferences": "gusto", "relationships": "persona", "projects": "proyecto", "wishes": "plan"}

    def read(self):
        from memory import memory_manager as mm
        return [(f"{cat}/{key}", self.KIND.get(cat, "cosa"), f"{key.replace('_', ' ')}: {value}", "")
                for cat, key, value in mm._all_entries(mm.load_memory()) if (cat, key) != ("identity", "name") and value.strip()]

    def write(self, key, text):
        from memory import memory_manager as mm
        cat, _, name = key.partition("/")
        mm.remember(cat, name, _value(text, name.replace("_", " ") + ":"))
        mm.load_memory()        # what is waiting to be saved goes to the disk now
        return key

    def drop(self, key):
        from memory import memory_manager as mm
        mm.forget(*key.split("/", 1))
        mm.load_memory()


class _Relationship:
    """data/relationship.json: the name, how to call them, notes and moments."""
    SAYS = {"nombre": ("user_name", "Se llama "), "apodo": ("apodo", "Le gusta que le digas "), "trato": ("formato_trato", "Prefiere que le hables así: ")}

    def read(self):
        from actions import relationship
        from core import owner
        state = relationship._load()
        rows = [(key, "quien", says + value, "") for key, (field, says) in self.SAYS.items()
                if (value := owner.owner_name() if key == "nombre" else str(state.get(field) or "").strip())]
        rows += [(f"nota/{k}", "cosa", f"{k}: {v}", "") for k, v in (state.get("notes") or {}).items() if v]
        return rows + [(f"momento/{_mark(m['text'])}", "momento", m["text"], str(m.get("timestamp") or "")[:10])
                       for m in state.get("important_moments") or [] if m.get("text")]

    def write(self, key, text):
        from actions import relationship
        with relationship._LOCK:
            state = relationship._load()
            part, _, rest = key.partition("/")
            if part in self.SAYS:
                field, says = self.SAYS[part]
                state[field] = _value(text, says)
                if part == "nombre":
                    self._name(state[field])
            elif part == "nota":
                state.setdefault("notes", {})[rest] = _value(text, rest + ":")
            else:
                moments = state.setdefault("important_moments", [])
                old = next((m for m in moments if _mark(m.get("text", "")) == rest), None)
                if old is None:
                    moments.append({"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"), "text": text})
                else:
                    old["text"] = text
                key = f"momento/{_mark(text)}"
            relationship._save(state)
        return key

    @staticmethod
    def _name(name):
        from memory import memory_manager as mm
        mm.remember("identity", "name", name)
        mm.load_memory()

    def drop(self, key):
        from actions import relationship
        with relationship._LOCK:
            state = relationship._load()
            part, _, rest = key.partition("/")
            if part in self.SAYS:
                state[self.SAYS[part][0]] = ""
            elif part == "nota":
                (state.get("notes") or {}).pop(rest, None)
            else:
                state["important_moments"] = [m for m in state.get("important_moments") or [] if _mark(m.get("text", "")) != rest]
            relationship._save(state)


class _Tastes:
    """data/gustos.json, "usuario": {category: [taste, ...]}."""

    @staticmethod
    def _says(cat):
        return f"Le gusta ({cat.replace('_', ' ')}): "

    def read(self):
        from actions import gustos
        return [(f"{cat}/{item}", "gusto", self._says(cat) + str(item), "") for cat, items in gustos._load().get("usuario", {}).items()
                for item in (items if isinstance(items, list) else [items]) if item]

    def write(self, key, text):
        cat, _, item = key.partition("/")
        value = _value(text, self._says(cat))
        self._put(cat, item, [value])
        return f"{cat}/{value}"

    def drop(self, key):
        cat, _, item = key.partition("/")
        self._put(cat, item, [])

    @staticmethod
    def _put(cat, item, new):
        from actions import gustos
        data = gustos._load()
        items = data["usuario"].get(cat) or []
        items = items if isinstance(items, list) else [items]
        at = items.index(item) if item in items else len(items)
        items[at:at + 1] = new
        data["usuario"][cat] = items
        if not items:
            del data["usuario"][cat]
        gustos._save(data)


class _Statements:
    """memory/facts.json: [{"statement": ...}]."""

    def read(self):
        from core import memory_unified as mu
        return [(_mark(f["statement"]), "cosa", f["statement"], str(f.get("time") or "")[:10]) for f in mu._load_facts() if f.get("statement")]

    def write(self, key, text):
        self._put(key, text)
        return _mark(text)

    def drop(self, key):
        self._put(key, "")

    @staticmethod
    def _put(key, text):
        from core import memory_unified as mu
        with mu._lock:
            rows = mu._load_facts()
            old = next((f for f in rows if _mark(f.get("statement", "")) == key), None)
            if old is None and text:
                rows.append({"statement": text, "source": "owner", "confidence": 1.0, "time": time.strftime("%Y-%m-%d %H:%M:%S")})
            elif text:
                old["statement"] = text
            elif old is not None:
                rows.remove(old)
            mu._save_facts(rows)


class _Database:
    """The table `memory` of ERIS's database: key and value."""

    def read(self):
        from actions import eris_db
        return [(row["key"], "cosa", f"{row['key']}: {row['value']}", str(row.get("updated_at") or "")[:10]) for row in eris_db.memory_all(500) or []]

    def write(self, key, text):
        from actions import eris_db
        eris_db.memory_set(key, _value(text, key + ":"))
        return key

    def drop(self, key):
        from actions import eris_db
        eris_db.memory_delete(key)


class _Vault:
    """Recuerdos/<date>.md in the owner's vault: "- 21:30 fact"."""
    LINE = re.compile(r"^(- \d\d:\d\d )(.+)$")

    def read(self):
        from core import memory_tags
        return [(f"{path.name}/{_mark(m[2])}", "cosa", m[2], path.stem) for path in sorted((memory_tags._vault_dir() / "Recuerdos").glob("20*.md"))
                for line in path.read_text(encoding="utf-8").splitlines() if (m := self.LINE.match(line))]

    def write(self, key, text):
        self._put(key, text)
        return f"{key.partition('/')[0]}/{_mark(text)}"

    def drop(self, key):
        self._put(key, "")

    def _put(self, key, text):
        from core import memory_tags
        name, _, mark = key.partition("/")
        path = memory_tags._vault_dir() / "Recuerdos" / name
        lines, found = path.read_text(encoding="utf-8").splitlines(), False
        for i, line in enumerate(lines):
            m = self.LINE.match(line)
            if m and _mark(m[2]) == mark:
                lines[i:i + 1], found = [m[1] + text] if text else [], True
                break
        if text and not found:
            lines.append(f"- {time.strftime('%H:%M')} {text}")
        tmp = path.with_suffix(".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, path)


class _Questions:
    """memory/followups.json: what she wants to ask later."""

    def read(self):
        from core import memory_tags
        return [(q["id"], "pregunta", q["text"], _day(float(q.get("created") or 0))) for q in memory_tags._load() if q.get("state") == "open" and q.get("text")]

    def write(self, key, text):
        from core import memory_tags
        return memory_tags.put(key, text)

    def drop(self, key):
        from core import memory_tags
        memory_tags.drop(key)


def _stores() -> dict:
    return {"trato": _Relationship(), "largo": _LongTerm(), "gustos": _Tastes(), "hechos": _Statements(), "base": _Database(),
            "vault": _Vault(), "pregunta": _Questions()}


_OLD = _stores()
