"""Notes every chat adds to its system prompt for one turn.

A chat's system prompt is built once (Discord and Telegram never rebuild it),
so it cannot know what she said a minute ago, what she remembers about this
message or how she feels now. `GeminiTextChat` adds `build(...)` to the prompt
of each request and takes it out afterwards:

- `[ÁNIMO AHORA]`: her feeling right now (`emotional_core`).
- `[RECUERDOS RELEVANTES]`: notes about this message (`rag_engine.recall_for_chat`),
  only in the owner's own chats (`recall=True`).
- `[NO TE REPITAS]`: how her last replies in this chat opened and the phrases
  she already used twice, so the next one opens and jokes differently.

Gemini's own presence/frequency penalties fail on the newest models, so this
is done in the prompt.
"""
import re
import time
from collections import Counter, deque

RECENT = 6          # replies remembered per chat
OPENING_WORDS = 6   # words quoted from the start of each reply
_NOT_REPLIES = ("No hay backend", "Error de ", "Uy, se me trabó")


def _words(text: str) -> list:
    return re.findall(r"[\wáéíóúñü]+", (text or "").lower())


class ReplyMemory:
    """The last replies of one chat."""

    def __init__(self, size: int = RECENT):
        self._recent = deque(maxlen=size)

    def add(self, reply: str):
        text = (reply or "").strip()
        if len(text) < 8 or text.startswith(_NOT_REPLIES):
            return
        self._recent.append(text)

    def opened_with(self, words: list) -> bool:
        """A recent reply opened with exactly this sentence; one that only
        starts the same way may be a new answer ("La capital de Italia...")."""
        return any(_words(_FIRST_SENTENCE.match(r).group(1)) == words
                   for r in self._recent if _FIRST_SENTENCE.match(r))

    def _openings(self) -> list:
        out = []
        for reply in self._recent:
            words = reply.split()
            head = " ".join(words[:OPENING_WORDS])
            out.append(f"«{head}…»" if len(words) > OPENING_WORDS else f"«{head}»")
        return out

    def _worn_phrases(self, limit: int = 3) -> list:
        """Phrases of 3-6 words found in two or more of the recent replies."""
        seen = Counter()
        for reply in self._recent:
            tok = _words(reply)
            grams = {tuple(tok[i:i + n]) for n in range(3, 7) for i in range(len(tok) - n + 1)}
            seen.update(g for g in grams if any(len(w) >= 4 for w in g))
        repeated = [g for g, c in seen.items() if c >= 2]
        # keep the longest ones: drop a phrase that is part of a longer repeated one
        longest = [g for g in repeated
                   if not any(len(o) > len(g) and " ".join(g) in " ".join(o) for o in repeated)]
        longest.sort(key=len, reverse=True)
        return ["«" + " ".join(g) + "»" for g in longest[:limit]]

    def note(self) -> str:
        if not self._recent:
            return ""
        text = ("[NO TE REPITAS] Tus últimas respuestas en esta charla empezaron así: "
                + ", ".join(self._openings()) + ".")
        worn = self._worn_phrases()
        if worn:
            text += " Frases que ya gastaste: " + ", ".join(worn) + "."
        return text + (" Esta vez empezá distinto, no repitas esas frases, chistes ni "
                       "muletillas, y variá el largo y la forma de la respuesta.")


_FIRST_SENTENCE = re.compile(r"^\s*([^.!?…]{2,80}[.!?…]+)\s+(\S.*)$", re.S)
_MEANINGFUL = {"no", "nunca", "tampoco", "ni", "nada", "nadie"}


def _capitalize(text: str) -> str:
    for i, ch in enumerate(text):
        if ch.isalpha():
            return text[:i] + ch.upper() + text[i + 1:]
    return text


def trim_repeated_opening(reply: str, memory: ReplyMemory) -> str:
    """Drop a short first sentence that opened one of her last replies.

    The prompt note asks her to open differently, but the model still copies
    an opening it sees ("Listo, Soul." five times in a row), so a repeated
    one is taken out after the fact. A negation, a reply with nothing else
    to stand on and a single sentence are left alone.
    """
    m = _FIRST_SENTENCE.match(reply or "")
    if not m:
        return reply
    first, rest = m.group(1), m.group(2)
    words = _words(first)
    if not 2 <= len(words) <= 8 or _MEANINGFUL & set(words) or len(_words(rest)) < 4:
        return reply
    if not memory.opened_with(words):
        return reply
    return _capitalize(rest.strip())


def mood_line() -> str:
    """Her feeling right now, in one line."""
    from core import emotional_core
    s = emotional_core.get_sentience()
    cause = f" por {s['cause']}" if s.get("cause") else ""
    return (f"[ÁNIMO AHORA] Te sentís {s['label']} (intensidad {s['intensity']}){cause}. "
            "Que se note en el tono, sin anunciarlo.")


def _recall(text: str) -> str:
    from core import rag_engine
    return rag_engine.recall_for_chat(text)


def _body() -> str:
    from core import eris_body
    return eris_body.note()


_BY_VOICE = (
    "[TE HABLA POR VOZ] Lo que sigue lo escribió un programa que oye el micrófono y a veces "
    "escribe otra palabra parecida. Leelo por cómo suena y por lo que venían hablando, y respondé "
    "a lo que quiso decir. Si aun así no tiene sentido, no inventes un tema ni comentes esas "
    "palabras: pedile en una frase corta que lo repita. Nunca uses una herramienta por algo que "
    "no entendiste.")


def _by_voice() -> str:
    from core import learning_log
    return _BY_VOICE if learning_log.current_channel() == "cascade" else ""


def _his_words() -> str:
    """How he talks, learned in the Discord calls: only words he said himself."""
    from core import call_mind, discord_bot
    owner = discord_bot.owner_id()
    return call_mind.Words().note(only=owner, lessons=False) if owner else ""


def _focus() -> str:
    from core import focus_mode
    return focus_mode.note()


def _music() -> str:
    from core import music_watch
    return music_watch.note()


def _bar() -> str:
    from core import bar_desk
    return bar_desk.note()


OWN_S = 600.0       # what she said by herself is what he answers for this long
_OWN: list = []     # (when, line), the last ones


def said_alone(text: str) -> None:
    """A line she started by herself: small talk, an alert, a comment."""
    text = " ".join(str(text or "").split())
    if text:
        _OWN[:] = [*_OWN[-1:], (time.monotonic(), text[:300])]


def _own_lines() -> str:
    lines = [text for when, text in list(_OWN) if time.monotonic() - when < OWN_S]
    if not lines:
        return ""
    return ("[LO QUE DIJISTE RECIÉN] Lo dijiste vos por tu cuenta, en voz alta, y puede que te esté contestando a eso: "
            + " / ".join(f"«{line}»" for line in lines) + ". Si no tiene que ver, no lo menciones.")


def _game() -> str:
    from core import game_buddy
    return game_buddy.note()


def _mini_games() -> str:
    from core import mini_games
    return mini_games.note()


def _study() -> str:
    from core import study
    return study.note()


def _about_them(user_text: str) -> str:
    from core import owner_facts
    return owner_facts.note(user_text)


def build(user_text: str, memory: ReplyMemory, recall: bool = False) -> str:
    """All the notes for this turn; a part that fails is left out.

    `recall` only for chats with the owner alone (PC, Telegram, his private
    Discord chat): the vault holds his diary and projects, and in a Discord
    server anyone could ask about them.
    """
    parts = []
    makers = (mood_line, (lambda: _about_them(user_text)) if recall else (lambda: ""), (lambda: _recall(user_text)) if recall else (lambda: ""),
              _body if recall else (lambda: ""), _focus if recall else (lambda: ""),
              _study if recall else (lambda: ""), _bar if recall else (lambda: ""), _music if recall else (lambda: ""), _own_lines if recall else (lambda: ""), _game if recall else (lambda: ""), _mini_games if recall else (lambda: ""), _his_words if recall else (lambda: ""),
              memory.note, _by_voice)
    for make in makers:
        try:
            part = make()
        except Exception:
            part = ""
        if part:
            parts.append(part)
    if recall:
        from core.memory_tags import HINT
        parts.append(HINT)
    return "\n\n".join(parts)
