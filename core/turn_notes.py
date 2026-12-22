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


def build(user_text: str, memory: ReplyMemory, recall: bool = False) -> str:
    """All the notes for this turn; a part that fails is left out.

    `recall` only for chats with the owner alone (PC, Telegram, his private
    Discord chat): the vault holds his diary and projects, and in a Discord
    server anyone could ask about them.
    """
    parts = []
    makers = (mood_line, (lambda: _recall(user_text)) if recall else (lambda: ""), memory.note)
    for make in makers:
        try:
            part = make()
        except Exception:
            part = ""
        if part:
            parts.append(part)
    return "\n\n".join(parts)
