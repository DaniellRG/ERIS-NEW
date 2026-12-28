"""After a talk she writes down what she learned about her owner (`core.owner_facts`).

Asking the model to tag what is worth remembering in the middle of an answer did not
work: in 74 real replies the light models never wrote one tag. So one thread looks at
the learning log once a minute and, ten minutes after the last word of a talk, gives
it to one light model in one request (at most `MOST_A_DAY`). Code decides what stays:
each note must quote words the owner really said, secrets are refused, nothing is
noted twice, the name is never touched, and what she takes out waits a week in the
bin. Only the owner's own chats are in that log, never Discord servers or calls.
``owner_notes_enabled: false`` turns it off; without the learning log there is
nothing to read. ``eris.log`` gets how many, never what.
"""
from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from datetime import date

from core import learning_log, owner_facts
from core.program_ui import fold

LOOK_S = 60.0
QUIET_S = 600.0            # the talk is over after this long without a word
RETRY_S = 1800.0           # no model answered: later
FIRST_DAYS = 3             # what the first reading looks at
MOST_A_DAY = 8             # requests: the free quota is small
MOST_CHARS = 9000          # of a talk in one request
LEAST_WORDS = 5            # a phrase shorter than this is an order or a greeting
HER_CHARS = 160            # her own lines only say what the talk was about
TRIES = 2                  # answers that could not be read before the talk is left

_ASK = """Abajo está una charla entre {who} (la persona con la que vivís en esta PC) y vos, Eris. Tomá nota de lo que valga la pena recordar de {who} dentro de un mes.
Respondé SOLO un JSON con esta forma:
{{"nuevo": [{{"tipo": "gusto", "dato": "...", "cita": "...", "hasta": ""}}], "cambia": [{{"antes": "...", "dato": "...", "cita": "..."}}], "ya_no": [{{"antes": "...", "cita": "..."}}], "preguntar": [{{"pregunta": "...", "cita": "...", "dia": ""}}]}}
- nuevo: quién es (a qué se dedica, qué estudia, dónde vive, su edad), lo que le gusta o no le gusta, su gente y sus mascotas, sus proyectos y sus planes con fecha. Cada dato es una frase corta en tercera persona y sin su nombre: "Estudia enfermería", "Su hermana se llama Laura", "Le gusta el café sin azúcar". tipo: quien, persona, gusto, proyecto, plan o cosa. hasta: el último día de un plan (2027-01-20), o vacío.
- cambia: un dato de la lista de abajo que ahora es distinto; "antes" es ese dato copiado tal cual. ya_no: un dato de la lista que dejó de ser verdad.
- preguntar: hasta 2 preguntas cortas para hacerle otro día sobre algo que le quedó pendiente ("¿Cómo te fue en el examen?"). dia: el día en que eso pasa (2027-01-20), o vacío si no tiene fecha.
- cita: las palabras de {who} que lo dicen, copiadas tal cual de UNA sola línea suya. Sin cita no vale.
- NUNCA anotes: lo que te pidió que hicieras o que pusieras (pedir una canción no es un gusto), lo que te preguntó, chistes, enojos del momento, lo que dijiste vos, lo que suponés, letras de canciones, fallas tuyas o del programa, claves, números de documentos o tarjetas, plata, salud, religión, política ni cosas íntimas.
- Las fechas van completas: hoy es {today}, y cada línea dice qué día fue. "Mañana" dicho el 27/12 es "el 28 de diciembre de 2026".
- Casi siempre hay poco o nada: listas vacías y listo.

Lo que ya sabés de {who}:
{known}

La charla:
{talk}"""
_MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
_WEEK = "lunes martes miércoles jueves viernes sábado domingo".split()

_done: tuple | None = None      # the log as it was when everything in it had been read
_not_before = 0.0
_failed = 0
_reader: _Reader | None = None


def reset() -> None:
    global _done, _not_before, _failed
    _done, _not_before, _failed = None, 0.0, 0


def _config() -> dict:
    return learning_log._config()


def enabled() -> bool:
    return _config().get("owner_notes_enabled", True) is not False


def turn(on: bool) -> None:
    """Note by herself, or only what the owner asks to keep."""
    from memory.config_manager import load_api_keys, save_api_keys
    config = load_api_keys() or {}
    config["owner_notes_enabled"] = bool(on)
    save_api_keys(config)


# ── what was said ──

def _line(text: str, most: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most - 1] + "…"


def _tells(event: dict) -> bool:
    return len(str(event.get("user_text") or "").split()) >= LEAST_WORDS


def _piece(since: float) -> tuple[list, bool]:
    """The replies after `since` that fit in one request, and whether there are more."""
    rows, room = [], MOST_CHARS
    for event in learning_log.read_events():
        if event.get("type") != "decision" or float(event.get("ts") or 0) <= since:
            continue
        size = len(str(event.get("user_text") or "")) + min(HER_CHARS, len(str(event.get("reply_text") or ""))) + 40
        if rows and size > room:
            return rows, True
        room -= size
        rows.append(event)
    return rows, False


def _around(rows: list) -> list:
    """The lines that tell something, with the one before and the one after them."""
    keep = {j for i, row in enumerate(rows) if _tells(row) for j in (i - 1, i, i + 1)}
    return [row for i, row in enumerate(rows) if i in keep and (row.get("user_text") or row.get("reply_text"))]


def _talk(rows: list, who: str) -> str:
    lines = []
    for row in rows:
        when = time.strftime("%d/%m %H:%M", time.localtime(float(row["ts"])))
        lines += [f"[{when}] {name}: {text}" for name, text in ((who, _line(row.get("user_text"), 500)), ("Eris", _line(row.get("reply_text"), HER_CHARS))) if text]
    return "\n".join(lines)


def _today(now: float) -> str:
    day = time.localtime(now)
    return f"{_WEEK[day.tm_wday]} {day.tm_mday} de {_MONTHS[day.tm_mon - 1]} de {day.tm_year}"


# ── what stays ──

def _plain(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", fold(text)))


def _said(quote: str, rows: list) -> dict | None:
    """The reply where the owner said exactly those words, or None."""
    quote = _plain(quote)
    for row in rows:
        line = _plain(row.get("user_text"))
        if quote and f" {quote} " in f" {line} " and (" " in quote or quote == line):
            return row
    return None


def _until(value) -> str:
    try:
        return date.fromisoformat(str(value or "").strip()).isoformat()
    except ValueError:
        return ""


def _keep(got: dict, rows: list) -> dict:
    """Write what the answer says and the owner's words prove; how many of each."""
    from core import memory_tags
    from core.call_mind import _items
    count = {"nuevo": 0, "cambia": 0, "ya_no": 0, "preguntar": 0}
    known = {_plain(f.text): f for f in owner_facts.everything() if not f.fixed}
    new, days = _items(got, "nuevo", dict)[:8], {}
    for item in _items(got, "cambia", dict)[:4]:
        row, before = _said(item.get("cita"), rows), known.get(_plain(item.get("antes")))
        if row is None:
            continue
        if before is None:
            new.append(item)
        elif owner_facts.change(before.id, item.get("dato"), said=item["cita"], until=_until(item.get("hasta")), now=row["ts"]):
            count["cambia"] += 1
    for item in new:
        row, until = _said(item.get("cita"), rows), _until(item.get("hasta"))
        if row and until:
            days[row["ts"]] = until
        if row and owner_facts.add(item.get("dato"), str(item.get("tipo") or ""), said=item["cita"], until=until, now=row["ts"]):
            count["nuevo"] += 1
    for item in _items(got, "ya_no", dict)[:4]:
        row, before = _said(item.get("cita"), rows), known.get(_plain(item.get("antes")))
        if row and before and owner_facts.forget(before.id, now=row["ts"]):
            count["ya_no"] += 1
    for item in _items(got, "preguntar", dict)[:2]:
        row, question = _said(item.get("cita"), rows), _line(item.get("pregunta"), 160)
        if row and question.endswith("?"):
            memory_tags.save([], [question], now=row["ts"], about=_until(item.get("dia")) or days.get(row["ts"], ""))
            count["preguntar"] += 1
    return count


# ── one look ──

def _ask_light(prompt: str) -> str:
    from core.model_router import quick_chat
    return quick_chat(prompt, fast=True)


def look(now: float | None = None, ask: Callable[[str], str] | None = None) -> dict | None:
    """Read the next piece of a talk that is over; how much was noted, or None when nothing was read."""
    global _done, _not_before, _failed
    now = time.time() if now is None else now
    if now < _not_before or not enabled():
        return None
    try:
        stat = learning_log._events_path().stat()
    except OSError:
        return None
    stamp = (stat.st_mtime, stat.st_size)
    if stamp == _done or now - stat.st_mtime < QUIET_S:
        return None
    state = owner_facts.reading()
    rows, more = _piece(float(state.get("until") or now - FIRST_DAYS * 86400))
    if not any(map(_tells, rows)):
        if rows:
            owner_facts.reading(until=float(rows[-1]["ts"]))
        _done = None if more else stamp
        return None
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    spent = int(state.get("asked") or 0) if state.get("day") == day else 0
    if spent >= MOST_A_DAY:
        return None
    from core import owner
    from core.call_mind import _parse
    who = owner.owner_label()
    known = "\n".join(f"- {f.text}" for f in owner_facts.everything()[-120:] if f.kind != "pregunta") or "(nada todavía)"
    try:
        answer = (ask or _ask_light)(_ASK.format(who=who, today=_today(now), known=known, talk=_talk(_around(rows), who)))
    except Exception as exc:
        print(f"[ERIS] [MEMORIA] Ningún modelo pudo leer la charla ({type(exc).__name__}): la leo más tarde")
        _not_before = now + RETRY_S
        return None
    got = _parse(answer)
    _failed = 0 if got is not None else _failed + 1
    if got is None and _failed < TRIES:
        owner_facts.reading(day=day, asked=spent + 1)
        _not_before = now + RETRY_S
        return None
    _failed = 0
    count = _keep(got or {}, rows)
    owner_facts.reading(day=day, asked=spent + 1, until=float(rows[-1]["ts"]))
    _done = None if more else stamp
    print(f"[ERIS] [MEMORIA] Leí la charla: {count['nuevo']} datos nuevos, {count['cambia']} corregidos, {count['ya_no']} sacados, "
          f"{count['preguntar']} preguntas para después")
    return count


class _Reader(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="eris-owner-notes")
        self.over = threading.Event()

    def run(self) -> None:
        looks = 0
        while not self.over.wait(LOOK_S):
            try:
                if looks % 60 == 0:
                    owner_facts.tidy()
                looks += 1
                look()
            except Exception as exc:
                print(f"[ERIS] [MEMORIA] {type(exc).__name__}: {exc}")


def start() -> _Reader:
    global _reader
    if _reader is None or not _reader.is_alive():
        _reader = _Reader()
        _reader.start()
    return _reader


def stop() -> None:
    if _reader is not None:
        _reader.over.set()
        _reader.join(5)
