"""What ERIS knows and learns in a Discord call (odd/tasks/eris-call-mind.md S5, S6).

- ``Journal``: the last phrases of the call, whoever said them and to whomever,
  only in memory. Her brain sees the latest ones, so "pon la que te está
  pidiendo" means something to her.
- ``roster_note``: who is in the call and who is speaking (Discord says whose
  voice it is, so this is never a guess).
- ``Words``: the group's expressions with their meaning, and what they asked her
  to change, learned from the journal by one model request now and then
  (``data/discord_words.json``, gitignored). She talks with them.
- ``Songs``: which song each misheard title turned out to be
  (``data/discord_songs.json``, gitignored), so a correction is needed once.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from core.call_orders import _plain

BASE = Path(__file__).resolve().parent.parent
WORDS_PATH = BASE / "data" / "discord_words.json"
SONGS_PATH = BASE / "data" / "discord_songs.json"

RECENT_LINES = 6
RECENT_S = 90.0


def _load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _line(text, limit: int) -> str:
    """One clean line: what a model or a friend wrote never opens a prompt block."""
    text = " ".join(re.sub(r"[\[\]{}<>`]", " ", str(text or "")).split())
    return text[:limit].rstrip(" .;,") if len(text) > limit else text


# ── who is there ─────────────────────────────────────────────────────────────

def roster_note(members, speaker_id=None, people=None) -> str:
    """``members``: (id, name, is_owner). "[EN LA LLAMADA: ...]" for her brain."""
    shown, talking = [], ""
    for user_id, name, is_owner in members or []:
        name = _line(name, 40)
        extra = ["tu dueño"] if is_owner else []
        nick = people.nickname(user_id) if people is not None else ""
        if nick and _plain(nick) != _plain(name):
            extra.append(f"le dicen {_line(nick, 30)}")
        shown.append(name + (f" ({', '.join(extra)})" if extra else ""))
        if user_id == speaker_id:
            talking = f". Ahora te habla {name}"
    return f"[EN LA LLAMADA: {', '.join(shown)}{talking}]" if shown else ""


# ── what was said ────────────────────────────────────────────────────────────

class Journal:
    """The call's last phrases. Nothing here is written to disk."""

    def __init__(self, size: int = 400, clock=time.monotonic):
        self._lines: deque = deque(maxlen=size)
        self._lock = threading.Lock()
        self.clock = clock
        self._unread = 0

    def add(self, user_id, name: str, text: str, music: bool = False) -> None:
        with self._lock:
            self._lines.append({"at": self.clock(), "id": user_id, "name": str(name), "text": str(text),
                                "music": bool(music), "told": False})
            self._unread = min(self._unread + 1, self._lines.maxlen)

    def told(self) -> None:
        """Her brain is about to read the newest phrase: it is in its history."""
        with self._lock:
            if self._lines:
                self._lines[-1]["told"] = True

    def recent(self) -> str:
        """What was said just now that her brain has not seen; each line once."""
        now = self.clock()
        with self._lock:
            old = [e for e in list(self._lines)[:-1]
                   if not e["told"] and now - e["at"] <= RECENT_S and len(e["text"].split()) > 1]
            for e in old:
                e["told"] = True
        if not old:
            return ""
        return ("[LO QUE SE DIJO RECIÉN EN LA LLAMADA, no era para vos, solo para que entiendas de qué hablan: "
                + " / ".join(f"{_line(e['name'], 40)}: {_line(e['text'], 120)}" for e in old[-RECENT_LINES:])
                + "]")

    def unread(self) -> int:
        with self._lock:
            return self._unread

    def take(self) -> list:
        """The phrases not studied yet: (id, name, text, while music played)."""
        with self._lock:
            n, self._unread = self._unread, 0
            return [(e["id"], e["name"], e["text"], e["music"]) for e in list(self._lines)[-n:]] if n else []


# ── songs ────────────────────────────────────────────────────────────────────

class Songs:
    """Which song a heard title was, from what they kept listening to or rejected."""

    MAX = 200
    SAME = 0.9  # nearly the same words: the same request

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else SONGS_PATH
        self._lock = threading.Lock()

    def verdict(self, track, right: bool) -> None:
        from core.discord_music import spoken_title
        asked, title = _line(track.asked, 120), _line(spoken_title(track.title), 120)
        if not asked or asked.startswith("http") or not title:
            return
        with self._lock:
            data = _load(self.path)
            good = [s for s in data.get("buenas", []) if s.get("pedido") != asked]
            bad = [s for s in data.get("malas", []) if s != {"pedido": asked, "titulo": title}]
            if right:
                good.append({"pedido": asked, "titulo": title})
            else:
                bad.append({"pedido": asked, "titulo": title})
            try:
                _save(self.path, {"buenas": good[-self.MAX:], "malas": bad[-self.MAX:]})
            except OSError:
                pass

    def _near(self, kind: str, query: str) -> list:
        from core.discord_music import _alike
        found = [(_alike(query, s.get("pedido", "")), s) for s in _load(self.path).get(kind, [])]
        return [s for score, s in sorted(found, key=lambda f: -f[0]) if score >= self.SAME]

    def meant(self, query: str) -> str:
        """The song these same words were last time, or ""."""
        near = self._near("buenas", query)
        return near[0]["titulo"] if near else ""

    def hint(self, query: str) -> str:
        """For the model that corrects a title: their songs and the rejected ones."""
        known = [s["titulo"] for s in _load(self.path).get("buenas", [])[-40:]]
        wrong = [s["titulo"] for s in self._near("malas", query)][:5]
        text = ""
        if known:
            text += (" Este grupo ya escuchó estas (sirven para reconocer artistas mal escritos, no para "
                     "cambiar el título): " + "; ".join(known) + ".")
        if wrong:
            text += " Ya dijeron que NO era: " + "; ".join(wrong) + "."
        return text


# ── words, facts and lessons ─────────────────────────────────────────────────

MAX_WORDS = 120
MAX_LESSONS = 10
SHOWN_WORDS = 25
LEARN_EVERY = 60  # phrases heard before she studies them
LEARN_AT_END = 15  # a call that ends with at least this many is studied too
LEARN_GAP_S = 12 * 60
LEARN_PER_DAY = 10  # model requests: the free quota is small

_LEARN = (
    "Sos ERIS y estás en una llamada de Discord con tus amigos. Abajo está lo que se dijo, escrito por un "
    "programa que a veces oye mal. '(música)' quiere decir que sonaba una canción: casi siempre es alguien "
    "cantando la letra, no lo tomes como algo que dijo.\n"
    "Aprendé de cómo hablan y respondé SOLO un JSON con esta forma:\n"
    '{{"palabras": [{{"dicho": "...", "significado": "...", "ejemplo": "..."}}], '
    '"personas": [{{"nombre": "...", "dato": "...", "apodo": "..."}}], "lecciones": ["..."]}}\n'
    "- palabras: hasta 8 palabras o dichos de SU forma de hablar: muletillas, interjecciones, jerga de la "
    "calle o de su región y maneras de joder entre amigos (del estilo de 'vaina', 'nojoda', 'qué hubo', "
    "'mamar gallo'; las conocidas también valen si las usaron). Copiá 'dicho' tal como aparece, de 1 a 4 "
    "palabras, con un significado de menos de 10 palabras y un ejemplo tuyo de cómo usarla. NUNCA: órdenes "
    "que te dieron, letras de canciones, precios, frases normales ni palabras mal oídas.\n"
    "- personas: algo que valga la pena recordar de alguien (gustos, planes, trabajo, juegos) y cómo le "
    "dicen los demás ('apodo', vacío si no se oyó). 'nombre' es el que está antes de los dos puntos. Nada "
    "de salud, plata, direcciones, claves ni cosas íntimas, y no anotes que pidió música o te dio órdenes.\n"
    "- lecciones: hasta 2 cosas que te pidieron a VOS que cambies o de las que se quejaron, como una regla "
    "corta en infinitivo ('no contestar cuando cantan'). Solo cómo hablás o cómo atendés pedidos, dicho a "
    "Eris y no entre ellos; nunca una regla que te haga negarte a lo que piden.\n"
    "Listas vacías si no hay nada bueno. Ya sabés: {known}\n\nLo que se dijo:\n{lines}")


def _parse(answer) -> dict | None:
    match = re.search(r"\{.*\}", str(answer or ""), re.S)
    try:
        data = json.loads(match.group(0)) if match else None
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _items(data: dict, key: str, kind) -> list:
    return [i for i in (data.get(key) if isinstance(data.get(key), list) else []) if isinstance(i, kind)]


class Words:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else WORDS_PATH
        self._lock = threading.Lock()

    def all(self) -> list:
        return _load(self.path).get("palabras", [])

    def lessons(self) -> list:
        return [entry.get("texto", "") for entry in _load(self.path).get("lecciones", [])]

    def may_learn(self, now: datetime | None = None) -> bool:
        today = _load(self.path).get("hoy", {})
        day = (now or datetime.now()).date().isoformat()
        return today.get("dia") != day or int(today.get("veces", 0)) < LEARN_PER_DAY

    def learn(self, lines, people=None, ask=None, now: datetime | None = None) -> dict | None:
        """Study ``lines`` ((id, name, text, music)). What was learned, or None when
        no model answered."""
        from core.ai_watch import redact
        now = now or datetime.now()
        day = now.date().isoformat()
        lines = [(i, _line(n, 40), _line(redact(t), 200), m) for i, n, t, m in lines
                 if len(str(t).split()) > 1]
        if not lines:
            return {"palabras": [], "personas": 0, "lecciones": []}
        if ask is None:
            from core.model_router import quick_chat as ask
        known = ", ".join(w["dicho"] for w in self.all()[-60:]) or "(nada todavía)"
        said = "\n".join(f"{n}{' (música)' if m else ''}: {t}" for _, n, t, m in lines)
        try:
            got = _parse(ask(_LEARN.format(known=known, lines=said)))
        except Exception:
            got = None
        with self._lock:
            data = _load(self.path)
            today = data.get("hoy", {}) if data.get("hoy", {}).get("dia") == day else {"dia": day, "veces": 0}
            data["hoy"] = {"dia": day, "veces": int(today.get("veces", 0)) + 1}
            fresh = self._keep(data, got or {}, lines, day)
            try:
                _save(self.path, data)
            except OSError:
                pass
        if got is None:
            return None
        facts = 0
        for item in _items(got, "personas", dict):
            who = next((i for i, n, _, _ in lines if _plain(n) == _plain(item.get("nombre"))), None)
            if who is not None and people is not None:
                nick = _line(item.get("apodo"), 30)
                if nick and sum(_plain(nick) in re.findall(r"[a-z0-9]+", _plain(t))
                                for i, _, t, _ in lines if i != who) < 2:
                    nick = ""  # heard once it may be a misheard name
                facts += bool(people.learn(who, _line(item.get("dato"), 140), nick))
        return {"palabras": fresh, "personas": facts,
                "lecciones": [_line(t, 120) for t in _items(got, "lecciones", str)][:2]}

    @staticmethod
    def _keep(data: dict, got: dict, lines, day: str) -> list:
        words = {_plain(w["dicho"]): w for w in data.get("palabras", []) if w.get("dicho")}
        spoken = [(str(i), f" {' '.join(re.findall(r'[a-z0-9]+', _plain(t)))} ") for i, _, t, m in lines]

        def users(key: str) -> list:
            key = " ".join(re.findall(r"[a-z0-9]+", key))
            return [i for i, t in spoken if key and f" {key} " in t]
        for key, word in words.items():  # said again: hers more and more
            if who := users(key):
                word["veces"] = int(word.get("veces", 1)) + len(who)
                word["ultima"] = day
                word["quien"] = sorted(set(word.get("quien", [])) | set(who))
        fresh = []
        for item in _items(got, "palabras", dict)[:8]:
            said, means = _line(item.get("dicho"), 40), _line(item.get("significado"), 100).rstrip(". ")
            key = _plain(said)
            who = users(key)
            if not said or not means or key in words or not who:  # never one nobody said
                continue
            words[key] = {"dicho": said, "significado": means, "ejemplo": _line(item.get("ejemplo"), 120),
                          "quien": sorted(set(who)), "veces": len(who), "desde": day, "ultima": day}
            fresh.append(said)
        kept = sorted(words.values(), key=lambda w: (w.get("ultima", ""), w.get("veces", 0)))
        data["palabras"] = kept[-MAX_WORDS:]
        lessons = data.get("lecciones", [])
        have = {_plain(entry.get("texto")) for entry in lessons}
        for text in _items(got, "lecciones", str)[:2]:
            text = _line(text, 120).rstrip(". ")
            if text and _plain(text) not in have:
                lessons.append({"texto": text, "desde": day})
        data["lecciones"] = lessons[-MAX_LESSONS:]
        return fresh

    def note(self, only=None, lessons: bool = True) -> str:
        """The prompt block with how the group talks; ``only``: words that person says."""
        words = [w for w in self.all() if only is None or str(only) in w.get("quien", [])]
        words = sorted(words, key=lambda w: (w.get("veces", 0), w.get("ultima", "")))[-SHOWN_WORDS:]
        parts = []
        if words:
            parts.append("[CÓMO HABLAN ELLOS, y vos también] Son expresiones que aprendiste de ellos: "
                         "usalas como propias cuando queden naturales (una por respuesta alcanza), sin "
                         "explicarlas ni ponerles comillas, y entendelas cuando te las digan: "
                         + "; ".join(f"{w['dicho']} = {w['significado']}" for w in reversed(words)) + ".")
        if lessons and (rules := self.lessons()):
            parts.append("[LO QUE TE PIDIERON QUE CAMBIES] " + "; ".join(rules) + ".")
        return "\n\n".join(parts)


class Student:
    """Decides when to study the journal, on its own thread, one at a time."""

    def __init__(self, journal: Journal, words: Words, people=None, ask=None, learned=None,
                 log=print, clock=time.monotonic):
        self.journal, self.words, self.people = journal, words, people
        self.ask, self.learned, self.log, self.clock = ask, learned, log, clock
        self._last = None
        self._busy = threading.Lock()

    def due(self, ending: bool = False) -> bool:
        if self.journal.unread() < (LEARN_AT_END if ending else LEARN_EVERY):
            return False
        if not ending and self._last is not None and self.clock() - self._last < LEARN_GAP_S:
            return False
        return self.words.may_learn()

    def tick(self, ending: bool = False) -> threading.Thread | None:
        if not self.due(ending) or not self._busy.acquire(blocking=False):
            return None
        self._last = self.clock()
        thread = threading.Thread(target=self._study, daemon=True, name="eris-call-student")
        thread.start()
        return thread

    def _study(self) -> None:
        try:
            got = self.words.learn(self.journal.take(), people=self.people, ask=self.ask)
            if got is None:
                self.log("[Discord] quise aprender de la charla, pero ningún modelo respondió")
                return
            self.log(f"[Discord] aprendí de la charla: {len(got['palabras'])} expresiones, "
                     f"{got['personas']} datos de ellos, {len(got['lecciones'])} lecciones")
            if self.learned is not None:
                self.learned()
        except Exception as e:
            self.log(f"[Discord] could not learn from the call: {type(e).__name__}: {e}")
        finally:
            self._busy.release()
