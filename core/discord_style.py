"""Her way of talking in Discord evolves slowly from the group's conversations
(odd/tasks/eris-foundations.md T11d, eris-discord.md S6).

Once a night (maintenance task ``evolve_discord_style``) she reads the Discord
talks she has not read yet (``core.discord_people``) and one model request
picks at most two new traits of the group: inside jokes, expressions, topics,
how they like her to answer. The newest ``MAX_TRAITS`` are kept in
``data/discord_style.json`` (gitignored) and every Discord brain gets them in
its prompt. Nothing changes on a quiet day or when the model fails.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
STYLE_PATH = BASE / "data" / "discord_style.json"
MAX_TRAITS = 8
MAX_NEW_PER_NIGHT = 2
MIN_NEW_TALKS = 4
MAX_TALKS_READ = 60
MAX_TRAIT = 120
_LOCK = threading.Lock()

_PROMPT = (
    "Sos ERIS. Estas son charlas recientes tuyas con tus amigos en Discord. Elegí como mucho "
    f"{MAX_NEW_PER_NIGHT} rasgos NUEVOS del grupo que te convenga agarrar para hablar más como "
    "ellos: chistes internos, expresiones que repiten, temas que les gustan o cómo les gusta "
    "que les contestes. Cada rasgo en una frase corta en español (máximo 15 palabras). "
    "Nada hiriente ni datos privados. No repitas los que ya tenés.\n"
    "Ya tenés: {known}\n\n"
    "Charlas:\n{talks}\n\n"
    'Respondé SOLO con una lista JSON de textos, por ejemplo ["...", "..."]; [] si no hay nada nuevo.')


def load() -> dict:
    try:
        data = json.loads(STYLE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(data: dict) -> None:
    STYLE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STYLE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STYLE_PATH)


def _new_talks(everyone: dict, since: str | None) -> list[tuple[str, str]]:
    """(when, line) of every talk after ``since``, oldest first, the last 60."""
    found = []
    for person in everyone.values():
        name = person.get("name") or "alguien"
        for talk in person.get("talks", []):
            when = str(talk.get("when", ""))
            if when and (since is None or when > since):
                found.append((when, f"{name}: {talk.get('said', '')} | Eris: {talk.get('reply', '')}"))
    found.sort()
    return found[-MAX_TALKS_READ:]


def _parse(answer: str) -> list[str] | None:
    match = re.search(r"\[.*\]", str(answer or ""), re.S)
    if not match:
        return None
    try:
        items = json.loads(match.group(0))
    except ValueError:
        return None
    if not isinstance(items, list):
        return None
    return [" ".join(str(i).split()) for i in items if str(i).strip()]


def _ask_model(prompt: str) -> str:
    from core.model_router import quick_chat
    return quick_chat(prompt, task="agent")


def evolve(ask=None, people=None, now: datetime | None = None) -> list[dict]:
    """The traits added tonight (possibly none)."""
    from core.discord_people import People
    people = people or People()
    now = now or datetime.now()
    with _LOCK:
        data = load()
        traits = list(data.get("rasgos", []))
        talks = _new_talks(people.all(), data.get("visto_hasta"))
        if len(talks) < MIN_NEW_TALKS:
            return []
        known = "; ".join(t.get("texto", "") for t in traits) or "(ninguno)"
        prompt = _PROMPT.format(known=known, talks="\n".join(line for _, line in talks))
        try:
            items = _parse((ask or _ask_model)(prompt))
        except Exception:
            items = None
        if items is None:  # the model failed: read these talks again another night
            return []
        have = {t.get("texto", "").lower() for t in traits}
        added = []
        for text in items:
            if len(added) >= MAX_NEW_PER_NIGHT:
                break
            if len(text) > MAX_TRAIT or text.lower() in have:
                continue
            have.add(text.lower())
            added.append({"texto": text, "desde": now.date().isoformat()})
        data["rasgos"] = (traits + added)[-MAX_TRAITS:]
        data["visto_hasta"] = talks[-1][0]
        try:
            _save(data)
        except OSError:
            return []
        return added


def inject() -> str:
    """The prompt block with her Discord traits; "" when she has none."""
    traits = [t.get("texto", "") for t in load().get("rasgos", []) if t.get("texto")]
    if not traits:
        return ""
    return ("[ESTILO QUE FUISTE AGARRANDO EN DISCORD] Cosas del grupo que aprendiste charlando; "
            "usalas cuando salgan naturales:\n" + "\n".join(f"- {t}" for t in traits))
