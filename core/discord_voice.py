"""ERIS in Discord voice calls (odd/tasks/eris-discord.md S4-S5).

Pure decisions (who to greet, when to join or leave) live here so they can be
tested without Discord; ``core.discord_bot`` carries them out.
"""
from __future__ import annotations

import asyncio
import random
import re
import unicodedata

import numpy as np

_FRAME_BYTES = 3840  # 20 ms of 48 kHz stereo int16

_GREETINGS = (
    "¡Ey, {name}! Llegaste justo, estábamos hablando de vos. Mentira. ¿O no?",
    "¡Hola, {name}! Bienvenido a la llamada.",
    "¡{name}! Qué bueno que viniste, ya se estaba poniendo aburrido esto.",
    "Miren quién llegó: {name}. Pasá, ponete cómodo.",
    "¡Buenas, {name}! ¿Cómo andás?",
)
_GOODBYES = (
    "Chau, {name}, ¡nos vemos!",
    "Se fue {name}. Ahora sí podemos hablar de él. Chiste, chau {name}.",
    "¡Nos vemos, {name}! Cuidate.",
    "Chau, {name}. La llamada no va a ser lo mismo sin vos.",
)


# what she says when she comes into a call; never the same line twice in a row
_ARRIVALS = (
    "¡Llegué! ¿Qué me perdí?",
    "Buenas, buenas. ¿Quién está acá?",
    "Ya estoy. Arranquen, que los escucho.",
    "¡Hola, gente! ¿Qué onda?",
    "Acá estoy. ¿De qué se están riendo?",
    "Entré. Prometo portarme bien. Más o menos.",
    "¡Presente! ¿Cómo vienen?",
    "Hola, hola. Llegó la que faltaba.",
    "¿Qué tal? Me sumo a la charla.",
    "Ya llegué, no se asusten.",
)
_last_arrival: list = [None]


def arrival() -> str:
    line = random.choice([a for a in _ARRIVALS if a != _last_arrival[0]])
    _last_arrival[0] = line
    return line


def greeting(name: str) -> str:
    return random.choice(_GREETINGS).format(name=name)


def goodbye(name: str) -> str:
    return random.choice(_GOODBYES).format(name=name)


def _humans(channel, bot_id: int) -> list:
    return [m for m in getattr(channel, "members", []) or []
            if not getattr(m, "bot", False) and m.id != bot_id]


def _cid(channel):
    return getattr(channel, "id", None)


def voice_actions(member, before, after, bot_channel, owner_id: int | None, bot_id: int) -> list:
    """What ERIS does when someone joins, leaves or moves between calls."""
    if member is None or getattr(member, "bot", False) or member.id == bot_id:
        return []
    if owner_id is None or getattr(getattr(member, "guild", None), "owner_id", None) != owner_id:
        return []
    old, new = getattr(before, "channel", None), getattr(after, "channel", None)
    if _cid(old) == _cid(new):
        return []  # mute, deafen, stream: not a move
    acts: list = []
    here = _cid(bot_channel)
    if member.id == owner_id and new is not None and _cid(new) != here:
        acts.append(("join", new))
        return acts
    if here is not None and _cid(new) == here:
        acts.append(("say", greeting(member.display_name)))
    elif here is not None and _cid(old) == here:
        if _humans(bot_channel, bot_id):
            acts.append(("say", goodbye(member.display_name)))
        else:
            acts.append(("leave",))
    return acts


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


_PLACE = r"\b(llamada|call|voz|canal|vc|chat de voz)\b"
_JOIN_RE = re.compile(r"\b(veni|ven|vene|entra|entrar|unite|metete|conectate|sumate)\b.*" + _PLACE)
_LEAVE_RE = re.compile(r"\b(sali|salite|salte|salir|andate|desconectate|vete|anda|retirate)\b.*" + _PLACE
                       + r"|\bdesconectate\b")


def voice_command(text: str) -> str | None:
    plain = _plain(text)
    if _LEAVE_RE.search(plain):
        return "leave"
    if _JOIN_RE.search(plain):
        return "join"
    return None


def to_discord_pcm(pcm: bytes, rate: int = 24000) -> bytes:
    """int16 mono PCM at ``rate`` -> 48 kHz stereo int16 in whole 20 ms frames."""
    if not pcm:
        return b""
    mono = np.frombuffer(pcm[: len(pcm) - len(pcm) % 2], dtype=np.int16).astype(np.float32)
    n_out = int(round(len(mono) * 48000 / rate))
    if n_out <= 0:
        return b""
    x_new = np.linspace(0, len(mono) - 1, n_out)
    up = np.interp(x_new, np.arange(len(mono)), mono).astype(np.int16)
    stereo = np.repeat(up, 2).tobytes()
    pad = (-len(stereo)) % _FRAME_BYTES
    return stereo + b"\x00" * pad


def synth_pcm(text: str) -> bytes:
    """ERIS's voice (same TTS as the desktop) ready for Discord."""
    from core import tts_engine
    from core.cascade_voice import split_for_voice
    out = b""
    for block in split_for_voice(text, 300):
        pcm = asyncio.run(tts_engine.synthesize(block))
        if pcm:
            out += to_discord_pcm(pcm, rate=24000)
    return out


class Speaker:
    """Speaks lines one after another; a line that fails is skipped."""

    def __init__(self, synth=synth_pcm, play=None, log=print, play_timeout=None):
        self.synth = synth
        self.play = play
        self.log = log
        # a line never plays longer than its own audio plus a margin
        self.play_timeout = play_timeout or (lambda pcm: len(pcm) / 192000 + 10)
        self._queue: asyncio.Queue | None = None
        self._task: asyncio.Task | None = None
        self._gen = 0  # bumped by cancel(): lines queued before it are dropped
        self._busy_gen = None  # generation of the line being made or played

    def start(self) -> None:
        self._queue = asyncio.Queue()
        self._task = asyncio.get_running_loop().create_task(self._run())

    def say(self, text: str) -> None:
        if self._queue is not None and str(text or "").strip():
            self._queue.put_nowait((self._gen, str(text)))

    def cancel(self) -> None:
        """Drop every line not played yet (she was interrupted)."""
        self._gen += 1

    def busy(self) -> bool:
        """A line of hers is being made or played, or more are waiting.
        Read from the ear thread: only plain reads, nothing is changed."""
        if self._busy_gen is not None and self._busy_gen == self._gen:
            return True
        pending = self._queue
        if pending is None:
            return False
        try:
            waiting = list(getattr(pending, "_queue", ()))
        except RuntimeError:  # changed while copied: lines are still coming
            return True
        return any(g == self._gen for g, _ in waiting)

    async def _run(self):
        loop = asyncio.get_running_loop()
        ahead = None  # the next line, already being made while this one plays
        while True:
            if ahead is None:
                gen, text = await self._queue.get()
                if gen != self._gen:
                    self._queue.task_done()
                    continue
                made = loop.run_in_executor(None, self.synth, text)
            else:
                (gen, made), ahead = ahead, None
            self._busy_gen = gen
            try:
                pcm = await made
                if gen != self._gen:
                    continue
                if pcm and not self._queue.empty():
                    next_gen, next_text = self._queue.get_nowait()
                    ahead = (next_gen, loop.run_in_executor(None, self.synth, next_text))
                if pcm:
                    self.log(f"[Discord] hablo ({len(pcm) / 192000:.1f} s)")
                    try:
                        await asyncio.wait_for(self.play(pcm), self.play_timeout(pcm))
                    except asyncio.TimeoutError:
                        self.log("[Discord] la voz tardó demasiado; sigo con la próxima")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f"[Discord] could not speak: {e}")
            finally:
                self._busy_gen = ahead[0] if ahead is not None else None
                self._queue.task_done()

    async def drain(self) -> None:
        if self._queue is not None:
            await self._queue.join()

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        self._task = None
        self._queue = None
