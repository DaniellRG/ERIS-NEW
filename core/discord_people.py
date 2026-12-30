"""What ERIS remembers about each person she talks with on Discord
(odd/tasks/eris-foundations.md S11c).

One record per Discord user in ``data/discord_people.json`` (gitignored: it
holds what friends said): the names they used, when she met them, how many
times they talked and the last few exchanges. ``recall`` turns a record into
a short note the brain gets the first time that person speaks in a
conversation, so she knows who they are after a restart or in another channel.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PEOPLE_PATH = BASE / "data" / "discord_people.json"
MAX_TALKS = 6     # exchanges kept per person
MAX_LINE = 200    # characters kept of each line
MAX_NAMES = 5
MAX_FACTS = 12    # things learned about each person


def _cut(text: str) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= MAX_LINE else text[:MAX_LINE - 1] + "…"


def _ago(then: datetime, now: datetime) -> str:
    days = (now.date() - then.date()).days
    if days <= 0:
        return "hoy"
    if days == 1:
        return "ayer"
    return f"hace {days} días"


class People:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else PEOPLE_PATH
        self._lock = threading.Lock()

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def all(self) -> dict:
        """Every person she remembers, by user id."""
        return self._load()

    def get(self, user_id) -> dict | None:
        return self._load().get(str(user_id))

    def seen(self, user_id, name: str, said: str, reply: str, when: datetime | None = None) -> None:
        """Keep one exchange with this person."""
        stamp = (when or datetime.now()).isoformat(timespec="minutes")
        with self._lock:
            data = self._load()
            person = data.get(str(user_id)) or {"first_seen": stamp, "times": 0, "names": [], "talks": []}
            name = str(name or "").strip()
            if name:
                person["name"] = name
                names = [n for n in person.get("names", []) if n != name] + [name]
                person["names"] = names[-MAX_NAMES:]
            person["times"] = int(person.get("times", 0)) + 1
            person["last_seen"] = stamp
            person["talks"] = (person.get("talks", []) + [
                {"when": stamp, "said": _cut(said), "reply": _cut(reply)}])[-MAX_TALKS:]
            data[str(user_id)] = person
            try:
                self._save(data)
            except OSError:
                pass

    def learn(self, user_id, fact: str = "", nickname: str = "") -> bool:
        """Keep something learned about this person; False when it was known."""
        fact, nickname = _cut(fact), _cut(nickname)[:30]
        with self._lock:
            data = self._load()
            stamp = datetime.now().isoformat(timespec="minutes")
            person = data.get(str(user_id)) or {"first_seen": stamp, "last_seen": stamp, "times": 0,
                                                "names": [], "talks": []}
            facts = person.get("facts", [])
            new = bool(fact) and fact.lower() not in {f.lower() for f in facts}
            if new:
                person["facts"] = (facts + [fact])[-MAX_FACTS:]
            if nickname and person.get("nickname") != nickname:
                person["nickname"], new = nickname, True
            if not new:
                return False
            data[str(user_id)] = person
            try:
                self._save(data)
            except OSError:
                return False
            return True

    def nickname(self, user_id) -> str:
        return str((self.get(user_id) or {}).get("nickname") or "")

    def recall(self, user_id, now: datetime | None = None) -> str:
        """A short note about this person for the brain; "" for a stranger."""
        person = self.get(user_id)
        if not person or not (person.get("talks") or person.get("facts")):
            return ""
        now = now or datetime.now()
        name = person.get("name") or "esta persona"
        others = [n for n in person.get("names", []) if n != name]
        try:
            last = datetime.fromisoformat(person["last_seen"])
            first = person["first_seen"][:10]
        except Exception:
            return ""
        lines = [f"[LO QUE RECORDÁS DE {name}"
                 + (f" (también se hizo llamar {', '.join(others)})" if others else "")
                 + f": lo conocés desde {first}, charlaron {person.get('times', 0)} veces, "
                 f"la última {_ago(last, now)}.", "Lo último que hablaron:"]
        if facts := person.get("facts"):
            lines.insert(1, "Lo que sabés de esa persona: " + "; ".join(facts) + ".")
        for talk in person.get("talks", []):
            lines.append(f"- {talk.get('when', '')[:10]} dijo: {talk.get('said', '')} | "
                         f"vos: {talk.get('reply', '')}")
        lines.append("Son charlas de otros días: no los saques como tema ni los recites; "
                     "usalo solo si esa persona habla de eso o viene muy al caso.]")
        return "\n".join(lines)
