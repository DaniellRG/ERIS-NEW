"""What makes her face alive: springs, blinks, looks, lips and little gestures.

No window here: `Life.step(seconds)` moves everything and `Life.draw()` puts the
pixels on two layers (her face, which moves with her head, and what floats around).
"""
from __future__ import annotations

import math
import random

import numpy as np

import face_pixels as px
from face_effects import Effects, Sign
from face_moods import MOODS, Mood, named

KEYS = tuple(px.REST)
_AT = {name: index for index, name in enumerate(KEYS)}
_REST = np.array([px.REST[k] for k in KEYS], dtype=np.float64)

STIFF, DAMP = 210.0, 21.0          # a change takes ~0.25 s and goes a little too far
SIGN_EVERY = 8.0                   # seconds between two signs she shows by herself
SLEEPY_AFTER, ASLEEP_AFTER = 300.0, 420.0

# What her mouth does with each syllable: (half width, how round, how open, teeth).
_VOWELS = ((10.5, 0.10, 1.00, 0.35), (12.0, 0.00, 0.62, 0.55), (6.4, 1.00, 0.95, 0.0),
           (9.0, 0.35, 0.80, 0.25), (4.6, 1.00, 0.55, 0.0), (11.0, 0.05, 0.78, 0.45))

REACTIONS = {"sigh": 1.6, "yawn": 2.2, "flinch": 0.7, "laugh": 1.8, "cry": 2.6, "sneeze": 1.0,
             "hiccup": 0.9, "cough": 0.5, "deep_sigh": 1.8}
_STATES = {"idle": "neutral", "listening": "listening", "thinking": "thinking",
           "speaking": "talking", "error": "sad"}


def _row(mood: Mood) -> np.ndarray:
    row = _REST.copy()
    row[_AT["special"]] = 1.0 if mood.special else 0.0
    for name, value in mood.face.items():
        row[_AT[name]] = value
    return row


ROWS = {name: _row(mood) for name, mood in MOODS.items()}


class Life:
    def __init__(self, expr: str = "neutral", dice: random.Random | None = None):
        self.dice = dice or random.Random()
        self.clock = 0.0
        self.base = named(expr)          # the face of what she is doing
        self.feeling = ""                # an emotion over it, for a while
        self.feeling_left = 0.0
        self.feeling_age = 0.0
        self.now = ROWS[self.base].copy()
        self.speed = np.zeros_like(self.now)
        self.special = MOODS[self.base].special
        self.effects = Effects(self.dice)
        self.effects.keep(MOODS[self.base].steady)
        self.sign: Sign | None = None
        self._sign_wait = 0.0
        self.speaking = False
        self.audio = 0.0
        self.audio_target = 0.0
        self.lips = 0.0
        self._vowel = list(_VOWELS[0])
        self._vowel_to = _VOWELS[0]
        self._quiet = True
        self._vowel_age = 0.0
        self.intensity = 1.0
        self.music = 0.0
        self.mood = True
        self.blink = 0.0
        self._blink_at: float | None = None
        self._next_blink = 2.5
        self._gaze = [0.0, 0.0]
        self._gaze_to = (0.0, 0.0)
        self._gaze_wait = 1.0
        self.watching: tuple | None = None        # where the mouse is, -1..1
        self.reaction: str | None = None
        self.reaction_t = 0.0
        self.move_t = 0.0
        self._next_act = 18.0
        self.alone = 0.0                 # seconds since anything happened
        self.face = px.Layer()
        self.air = px.Layer()

    # ── what she shows ────────────────────────────────────────────────────
    @property
    def expr(self) -> str:
        if self.music > 0:
            return "music"
        return self.feeling or self.base

    def _changed(self, sign: bool, text: str = "") -> None:
        mood = MOODS[self.expr]
        self.effects.keep(mood.steady)
        for kind, count in mood.burst:
            self.effects.burst(kind, count)
        self.move_t = 0.0
        if text:
            self.show_sign(text, mood.icon, mood.style, max(3.0, 1.6 + len(text) * 0.09))
        elif sign and mood.signs and self._sign_wait <= 0:
            self.show_sign(self.dice.choice(mood.signs), mood.icon, mood.style)

    def show_sign(self, text: str, icon: str = "", style: str = "pink", seconds: float = 2.6) -> None:
        if str(text or "").strip():
            self.sign = Sign(str(text), icon, style, seconds)
            self._sign_wait = SIGN_EVERY + seconds

    def awake(self) -> None:
        """Something happened: she stops dozing."""
        self.alone = 0.0
        if self.feeling in ("sleepy", "asleep"):
            self.feeling = ""
            self._changed(False)

    def set_base(self, name: str) -> None:
        """The face she keeps until told otherwise."""
        self.awake()
        name, before = named(name), self.expr
        self.base, self.feeling = name, ""
        if self.expr != before:
            self._changed(False)

    def set_state(self, state: str) -> None:
        """Idle, listening, thinking, speaking or error; a fresh emotion stays over it."""
        self.awake()
        before = self.expr
        self.base = _STATES.get(str(state).lower(), "neutral")
        self.speaking = self.base == "talking"
        if self.feeling and self.base == "thinking":      # what she just felt is seen first
            self.feeling_left = min(self.feeling_left, max(0.0, 2.4 - self.feeling_age))
        elif self.feeling and self.base != "talking" and self.feeling_age > 1.5:
            self.feeling_left = min(self.feeling_left, 2.0)
        if self.expr != before:
            self._changed(False)

    def feel(self, name: str, seconds: float = 7.0, text: str = "", sign: bool = True) -> None:
        """An emotion for a while, with its hearts, its sign and its way of moving."""
        self.awake()
        name = named(name)
        again = name == self.expr
        self.feeling, self.feeling_left, self.feeling_age = name, seconds, 0.0
        if not again or text:
            self._changed(sign, text)

    def react(self, name: str | None = None) -> str:
        """A short gesture over whatever face she has; '' while another one lasts."""
        if self.reaction is not None:
            return ""
        self.awake()
        self.reaction = name if name in REACTIONS else self.dice.choice(tuple(REACTIONS))
        self.reaction_t = 0.0
        if self.reaction == "laugh":
            self.effects.burst("sparkle", 3)
        elif self.reaction == "cry":
            self.effects.burst("drop", 5)
        elif self.reaction == "flinch":
            self.effects.burst("exclaim", 1)
        elif self.reaction in ("sigh", "deep_sigh", "sneeze", "cough"):
            self.effects.burst("steam", 2)
        return self.reaction

    def set_music(self, level: float) -> None:
        level, before = max(0.0, min(1.0, level)), self.expr
        self.music = level
        if self.expr != before:
            self.awake()
            self._changed(False)

    def set_speaking(self, value: bool) -> None:
        self.speaking = bool(value)
        self.awake()
        if not self.speaking:
            self.audio_target = 0.0

    # ── time ──────────────────────────────────────────────────────────────
    def step(self, dt: float) -> None:
        dt = max(0.0, min(0.1, dt))
        self.clock += dt
        self.move_t += dt
        self._sign_wait -= dt
        self._feel_time(dt)
        self._speak_time(dt)
        self._look_time(dt)
        self._blink_time(dt)
        self._alone_time(dt)
        if self.reaction:
            self.reaction_t += dt
            if self.reaction_t >= REACTIONS[self.reaction]:
                self.reaction = None
        self._spring(dt)
        self.effects.step(dt)
        if self.sign:
            self.sign.age += dt
            if self.sign.over:
                self.sign = None

    def _feel_time(self, dt: float) -> None:
        if not self.feeling:
            return
        self.feeling_age += dt
        if self.speaking and self.feeling_left < 1.5:
            return                                  # her face goes with what she is saying
        self.feeling_left -= dt
        if self.feeling_left <= 0:
            before, self.feeling = self.expr, ""
            if self.expr != before:
                self._changed(False)

    def _spring(self, dt: float) -> None:
        mood = MOODS[self.expr]
        target = ROWS[self.expr]
        if self.intensity < 1.0:
            target = _REST + (target - _REST) * self.intensity
        special = _AT["special"]
        if self.special != mood.special:            # the old drawing shrinks first
            target = target.copy()
            target[special] = 0.0
            if self.now[special] < 0.15:
                self.special = mood.special
        left = dt
        while left > 1e-6:
            bit = min(left, 1 / 90)
            self.speed += (STIFF * (target - self.now) - DAMP * self.speed) * bit
            self.now += self.speed * bit
            left -= bit

    def _speak_time(self, dt: float) -> None:
        rate = 26.0 if self.audio_target > self.audio else 13.0
        self.audio += (self.audio_target - self.audio) * (1 - math.exp(-dt * rate))
        loud = self.audio if self.audio > 0.035 else 0.0
        self._vowel_age += dt
        if loud and (self._quiet or self._vowel_age > 0.17):
            self._vowel_to = self.dice.choice([v for v in _VOWELS if v is not self._vowel_to])
            self._vowel_age = 0.0
        self._quiet = not loud
        k = 1 - math.exp(-dt * 20)
        self._vowel = [a + (b - a) * k for a, b in zip(self._vowel, self._vowel_to)]
        self.lips += (min(1.0, loud * 1.7) - self.lips) * (1 - math.exp(-dt * 24))

    def _look_time(self, dt: float) -> None:
        self._gaze_wait -= dt
        if self._gaze_wait <= 0:
            away = self.dice.random() < 0.55
            self._gaze_to = ((self.dice.uniform(-4, 4), self.dice.uniform(-2.5, 2.5)) if away else (0.0, 0.0))
            self._gaze_wait = self.dice.uniform(0.9, 1.8) if away else self.dice.uniform(1.8, 4.2)
        aim = self._gaze_to
        if self.watching is not None:
            aim = (self.watching[0] * 6.0, self.watching[1] * 4.5)
        if MOODS[self.expr].face.get("gaze_x"):
            aim = (aim[0] * 0.25, aim[1] * 0.25)
        k = 1 - math.exp(-dt * 16)
        self._gaze = [a + (b - a) * k for a, b in zip(self._gaze, aim)]

    def _blink_time(self, dt: float) -> None:
        if self._blink_at is None:
            self._next_blink -= dt
            if self._next_blink <= 0:
                self._blink_at = 0.0
            return
        self._blink_at += dt
        t = self._blink_at
        self.blink = t / 0.07 if t < 0.07 else 1.0 if t < 0.10 else max(0.0, 1.0 - (t - 0.10) / 0.12)
        if t >= 0.22:
            self.blink, self._blink_at = 0.0, None
            self._next_blink = 0.12 if self.dice.random() < 0.16 else self.dice.uniform(2.4, 5.6)

    def _alone_time(self, dt: float) -> None:
        if not self.mood or self.speaking or self.music > 0 or self.base != "neutral":
            self.alone = 0.0
            return
        self.alone += dt
        if self.alone > ASLEEP_AFTER and self.feeling != "asleep":
            self.feeling, self.feeling_left, self.feeling_age = "asleep", 1e9, 0.0
            self._changed(False)
        elif SLEEPY_AFTER < self.alone <= ASLEEP_AFTER and self.feeling != "sleepy":
            self.feeling, self.feeling_left, self.feeling_age = "sleepy", 1e9, 0.0
            self._changed(True)
        if self.feeling:
            return
        self._next_act -= dt
        if self._next_act <= 0:                     # a small thing of her own
            self._next_act = self.dice.uniform(16, 34)
            alone = self.alone
            act = self.dice.choice(("smiling", "sparkle", "wink", "note", "smiling", "blush_smile"))
            if act == "sparkle":
                self.effects.burst("sparkle", 3)
            elif act == "note":
                self.effects.burst("note", 2)
            else:
                self.feel(act, 2.4, sign=False)
            self.alone = alone

    def calm(self) -> bool:
        """Nothing quick is going on: half of the pictures are enough."""
        return not (self.speaking or self.reaction or self.sign or self.music > 0 or self.blink > 0
                    or self.lips > 0.02 or self.effects.bits or self.move_t < 1.2
                    or MOODS[self.expr].move or float(np.abs(self.speed).max()) > 0.5)

    # ── the picture ───────────────────────────────────────────────────────
    def numbers(self) -> dict:
        """Every number of her face right now, with blinks, voice and gestures on top."""
        p = dict(zip(KEYS, self.now.tolist()))
        p["gaze_x"] += self._gaze[0]
        p["gaze_y"] += self._gaze[1]
        for name in ("special", "blush", "brow", "cry", "mouth", "round", "teeth", "tongue", "lick", "low",
                     "lid", "wet", "gloom", "heat", "green", "pink"):
            p[name] = max(0.0, p[name])
        if self.lips > 0.02:
            wide, rounded, gap, teeth = self._vowel
            k = min(1.0, self.lips * 3.0)
            shrink = 0.8 if self.expr in ("kiss", "sad", "crying") else 1.0
            p["wide"] += (wide * shrink - p["wide"]) * k * 0.85
            p["round"] += (rounded - p["round"]) * k
            p["mouth"] = p["mouth"] * 0.25 * k + p["mouth"] * (1 - k) + self.lips * gap * 13.0
            p["teeth"] = p["teeth"] * (1 - k) + teeth * k * 0.6
            p["tongue"] = max(p["tongue"], 0.8 * k)
            p["smile"] *= 1 - 0.45 * k
            p["skew"] *= 1 - 0.6 * k
            p["wave"] *= 1 - k
            p["pink"] *= 1 - k
        elif self.speaking:
            p["mouth"] *= 0.3                       # between two words her mouth rests
        if self.reaction:
            self._gesture(p)
        if self.blink > 0 and p["open"] > 0.25:
            p["open"] *= 1.0 - self.blink
            p["bend"] = p["bend"] * (1 - self.blink) - 0.25 * self.blink
        return p

    def _gesture(self, p: dict) -> None:
        kind, k = self.reaction, min(1.0, self.reaction_t / REACTIONS[self.reaction])
        env = math.sin(math.pi * k)

        def go(name: str, to: float) -> None:
            p[name] += (to - p[name]) * min(1.0, env * 1.6)

        if kind == "laugh":
            go("open", 0), go("bend", 1), go("special", 0), go("smile", 2.5), go("wide", 14)
            go("mouth", 9 + 4 * abs(math.sin(self.clock * 13))), go("tongue", 1), go("open_r", 0), go("bend_r", 0)
        elif kind == "yawn":
            go("open", 0), go("bend", -0.3), go("mouth", 14), go("wide", 7), go("round", 1), go("smile", 0)
            go("tongue", 0.7), go("brow", 1), go("brow_y", -3)
        elif kind == "cry":
            go("wet", 1), go("cry", 0.8), go("smile", -4), go("wide", 8), go("brow", 1), go("brow_slant", -1)
        elif kind == "sneeze":
            if k < 0.55:
                go("open", 0.35), go("mouth", 8), go("round", 1), go("wide", 5), go("brow", 1), go("brow_y", -3)
            else:
                go("open", 0), go("bend", -0.2), go("mouth", 4), go("wide", 9), go("teeth", 1)
        elif kind == "flinch":
            go("size", 1.2), go("mouth", 5), go("round", 1), go("wide", 4.5), go("brow", 1), go("brow_y", -4)
        elif kind in ("sigh", "deep_sigh"):
            go("open", 0.45), go("lid", 0.2), go("mouth", 3), go("wide", 5), go("round", 1), go("smile", -1)
            go("brow", 1), go("brow_slant", -0.6)
        elif kind == "hiccup":
            go("size", 1.1), go("mouth", 4), go("round", 1), go("wide", 4)
        elif kind == "cough":
            go("open", 0), go("bend", -0.2), go("mouth", 5), go("wide", 6), go("round", 0.8)

    def pose(self) -> tuple:
        """Where her head is: right, down (in cells), tilt in degrees and its stretch."""
        t, k = self.clock, self.move_t
        dx = math.sin(t * 0.55) * 0.6
        dy = math.sin(t * 1.5) * 1.3
        tilt = math.sin(t * 0.7) * 0.7
        tall = 1.0 + math.sin(t * 1.5 + 0.6) * 0.004
        move = "dance" if self.music > 0 else MOODS[self.expr].move
        start = min(1.0, k / 0.4)
        if move == "bounce":
            dy -= abs(math.sin(k * 9.0)) * 4.0 * math.exp(-k * 0.35) * start
        elif move == "roll":
            tilt += math.sin(k * 5.0) * 7.0 * start
            dy -= abs(math.sin(k * 10.0)) * 2.0 * start
        elif move == "sway":
            tilt += math.sin(k * 2.4) * 3.6 * start
            dx += math.sin(k * 2.4) * 2.4 * start
        elif move == "dance":
            tilt += math.sin(t * 5.2) * 4.2 * start
            dy -= abs(math.sin(t * 5.2)) * 3.0 * start
            dx += math.sin(t * 2.6) * 3.0 * start
        elif move == "tilt":
            tilt += 4.5 * start
        elif move == "lean":
            tilt -= 2.6 * start
        elif move == "nod":
            dy += max(0.0, math.sin(k * 8.0)) * 5.0 * math.exp(-k * 0.9)
        elif move == "shake":
            dx += math.sin(k * 11.0) * 5.0 * math.exp(-k * 1.1)
        elif move == "shiver":
            dx += math.sin(t * 46.0) * 0.9 * start
        elif move == "droop":
            dy += 3.0 * start
            tilt -= 2.4 * start
        elif move == "drowse":
            nod = (k * 0.22) % 1.0
            dy += 5.0 * (nod / 0.8 if nod < 0.8 else (1 - nod) / 0.2) * start
            tilt += 4.0 * start
        elif move in ("hop", "jump"):
            times, high = (1, 9.0) if move == "hop" else (3, 11.0)
            if k < 0.42 * times:
                u = (k % 0.42) / 0.42
                up = math.sin(math.pi * u)
                dy -= high * up
                tall += 0.05 * (up - 0.4)
        dy -= self.lips * 1.6
        tall += self.lips * 0.006
        if self.reaction:
            env = math.sin(math.pi * min(1.0, self.reaction_t / REACTIONS[self.reaction]))
            if self.reaction == "laugh":
                dy -= abs(math.sin(self.reaction_t * 11)) * 3.5 * env
            elif self.reaction in ("sneeze", "cough", "hiccup", "flinch"):
                kick = self.reaction_t / REACTIONS[self.reaction]
                dy += (6.0 if self.reaction == "sneeze" and kick > 0.55 else -4.0) * env
            elif self.reaction in ("sigh", "deep_sigh", "yawn"):
                dy += (3.0 if self.reaction != "yawn" else -3.0) * env
        return dx, dy, tilt, tall

    def draw(self) -> tuple:
        """Her face and the air around it, ready to be shown."""
        self.face.clear()
        self.air.clear()
        px.draw(self.face, self.numbers(), self.special, self.clock)
        self.effects.draw(self.air)
        if self.sign:
            self.sign.draw(self.air)
        return self.face, self.air
