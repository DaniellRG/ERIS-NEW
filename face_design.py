"""Her face: the helmet of a little robot with big pixel eyes, that feels and talks.

`FaceWidget` shows it. The pieces: `face_pixels` draws the features from numbers,
`face_moods` has the numbers of each expression, `face_life` moves everything
(springs, blinks, lips with her voice) and `face_effects` has what floats around
and the little signs. The helmet is `assets/face/shell.png`.

Her older faces are kept in `face_designs/`.
"""
from __future__ import annotations

import math
import time
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QPainter, QPixmap, QRadialGradient
from PyQt6.QtWidgets import QWidget

import face_pixels as px
from face_life import Life
from face_moods import MOODS

try:
    from face_sounds import play as _sfx_play
except Exception:
    def _sfx_play(name):
        pass

SHELL = Path(__file__).resolve().parent / "assets" / "face" / "shell.png"
SHELL_WIDE = 830                   # pixels across the picture: the lights are placed on it
FRAME_MS = 16                      # while something moves
CALM_MS = 33                       # while she only breathes and looks around
FEEL_S = 7.0                       # how long an emotion stays on her face
_NEAR = 520                        # her eyes follow the mouse closer than this

# Her lights, in pixels of the helmet's picture: where, how big, what colour.
_LAMPS = (((593, 103), 26, (96, 214, 255)), ((638, 119), 32, (255, 120, 96)),
          ((614, 623), 26, (96, 214, 255)), ((766, 32), 46, (190, 236, 255)))
_EARS = (((42, 370), 150), ((788, 370), 150))

_EMOTION_RULES = (
    (("jaja", "jeje", "jiji", "risa", "jajajaj", "jajaja"), "happy", "laugh"),
    (("te quiero", "te amo", "te adoro", "mi amor", "cariño", "corazón",
      "te extraño", "enamorad", "te quier"), "in_love", None),
    (("qué sorpresa", "no puede ser", "wow", "asombro", "sorprend"), "astonished", None),
    (("sorprendentemente", "increíble", "increible"), "astonished", None),
    (("me alegra", "feliz", "alegría", "alegria", "maravillos", "excelente", "genial",
      "fantástic", "fantastic", "perfecto", "encantad", "content"), "happy", None),
    (("qué linda", "hermos", "precios", "bella", "bonita", "adorable", "encantadora",
      "querida"), "loved", None),
    (("triste", "lo siento", "lamento", "decepcion", "fracaso", "perdón", "perdon",
      "disculpa", "qué pena", "que pena", "tristeza", "dolor"), "holding_tears", None),
    (("enoja", "enfada", "furio", "molest", "irritad", "odio", "frustra",
      "fastidia", "rabia", "basta", "molesta"), "angry", None),
    (("miedo", "asust", "temor", "peligro", "aterrad", "terror", "preocup"), "fearful", None),
    (("sueño", "sueno", "cansad", "agotad"), "sleepy", None),
    (("calor", "caliente", "bochorno", "sofocad"), "hot", None),
    (("frío", "frio", "congel", "temblar", "helado"), "cold", None),
    (("fiesta", "cumpleaños", "celebra", "felicidades", "felicitacion"), "party", None),
    (("depende", "veamos", "pienso", "quizás", "quizas", "tal vez", "a ver",
      "déjame pensar", "dejame pensar", "analiz", "investiguemos", "recordar", "creo que"), "thinking", None),
    (("broma", "guiño", "guino", "coquete", "bromeando", "juego"), "wink", None),
    (("chévere", "chevere", "mola", "cool", "padrísimo", "padrisimo", "bacán", "bacano"), "cool", None),
    (("hambre", "rico", "delicioso", "comida", "yum", "sabros"), "yum", None),
    (("asco", "repugn", "náusea", "nausea", "nauseabund"), "nausea", None),
    (("vamos", "adelante", "dale", "listo", "bien", "bueno", "ok", "vale",
      "perfecto", "claro", "por supuesto", "gracias"), "smiling", None),
)


def _emotion_for(text: str):
    """Busca palabras de sentimiento en el texto y devuelve (expresión, reacción)
    o None si no hay ninguna señal emocional."""
    low = text.lower()
    for words, expr, reaction in _EMOTION_RULES:
        for w in words:
            if w in low:
                return expr, reaction
    return None


_shell: QPixmap | None = None
_worn: QPixmap | None = None         # the same helmet, already at the size it is seen


def _helmet(wide: int) -> QPixmap:
    global _shell, _worn
    if _shell is None:
        _shell = QPixmap(str(SHELL))
    if wide >= _shell.width() or wide < 8:
        return _shell
    if _worn is None or _worn.width() != wide:
        _worn = _shell.scaledToWidth(wide, Qt.TransformationMode.SmoothTransformation)
    return _worn


def _light(p: QPainter, x: float, y: float, radius: float, color: tuple, alpha: float) -> None:
    if alpha <= 0.01:
        return
    glow = QRadialGradient(QPointF(x, y), radius)
    glow.setColorAt(0.0, QColor(*color, int(255 * min(1.0, alpha))))
    glow.setColorAt(1.0, QColor(*color, 0))
    p.fillRect(QRectF(x - radius, y - radius, radius * 2, radius * 2), glow)


def _show(p: QPainter, layer: px.Layer) -> None:
    found = layer.image()
    if found is not None:
        x, y, image = found
        p.drawImage(QRectF(x, y, image.width(), image.height()), image)


def _paint(p: QPainter, rect: QRectF, life: Life) -> None:
    """Her whole face inside `rect`, as big as it fits."""
    scale = min(rect.width() / px.CANVAS_W, rect.height() / px.CANVAS_H)
    if scale <= 0:
        return
    face, air = life.draw()
    dx, dy, tilt, tall = life.pose()
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    p.translate(rect.x() + (rect.width() - px.CANVAS_W * scale) / 2,
                rect.y() + (rect.height() - px.CANVAS_H * scale) / 2)
    p.scale(scale, scale)
    p.save()
    # Her head leans from her neck and stretches a little when she jumps.
    neck_x, neck_y = px.HEAD_X + px.HEAD_W / 2, px.HEAD_Y + px.HEAD_H * 0.8
    p.translate(neck_x + dx, neck_y + dy)
    p.rotate(tilt)
    p.scale(2.0 - tall, tall)
    p.translate(-neck_x, -neck_y)
    shell = _helmet(round(px.HEAD_W * scale * p.device().devicePixelRatioF()))
    head = QRectF(px.HEAD_X, px.HEAD_Y, px.HEAD_W, px.HEAD_H)
    p.drawPixmap(head, shell, QRectF(shell.rect()))
    unit = px.HEAD_W / SHELL_WIDE
    beat = 0.5 + 0.5 * math.sin(life.clock * 2.2)
    for index, ((x, y), radius, color) in enumerate(_LAMPS):
        alive = 0.18 + 0.22 * (beat if index % 2 else 1 - beat) + 0.6 * life.lips
        _light(p, head.x() + x * unit, head.y() + y * unit, radius * unit, color, alive)
    ears = 0.55 * life.lips + (0.30 + 0.25 * beat if life.expr == "listening" else 0.0) + 0.5 * life.music
    for (x, y), radius in _EARS:
        _light(p, head.x() + x * unit, head.y() + y * unit, radius * unit, (90, 230, 255), min(0.7, ears))
    # Hard pixels when they are a good size; soft ones when they would not all fit.
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, scale < 1.6)
    _show(p, face)
    p.restore()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, scale < 1.6)
    _show(p, air)
    p.restore()


def still(expr: str) -> Life:
    """A face that has already settled on an expression, without its sign."""
    life = Life(expr)
    life.mood = False
    for _ in range(45):
        life.step(1 / 60)
    life.effects.bits.clear()
    life.sign, life.blink, life._blink_at = None, 0.0, None
    return life


def draw_face_in(p: QPainter, rect: QRectF, expr: str | Life = "neutral", blink: float = 0.0) -> None:
    """One still picture of an expression (or of a face that ``still`` made before)."""
    life = expr if isinstance(expr, Life) else still(expr)
    life.blink = blink
    _paint(p, QRectF(rect), life)


class FaceWidget(QWidget):
    """Her face in a window: it lives only while it is seen."""

    def __init__(self, expr="neutral", autostart=True):
        super().__init__()
        self.life = Life(expr)
        self._last = 0.0
        self._pressed = 0
        self._told = (0.0, 0.0)          # the last level somebody handed over, and when
        self.setMinimumSize(220, 200)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(FRAME_MS)
        self.timer.timeout.connect(self._tick)
        if autostart:
            self.timer.start()

    @property
    def expr(self) -> str:
        return self.life.expr

    @property
    def music(self) -> float:
        return self.life.music

    @property
    def mood(self) -> bool:
        return self.life.mood

    @property
    def intensity(self) -> float:
        return self.life.intensity

    def showEvent(self, e):
        super().showEvent(e)
        self._last = 0.0
        self.timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    # ── what the rest of Eris asks of it ──────────────────────────────────
    def set_expr(self, expr):
        self.life.set_base(expr)

    def set_state(self, state):
        self.life.set_state(state)

    def set_mood(self, on):
        self.life.mood = bool(on)

    def set_music(self, level):
        self.life.set_music(level)

    def set_audio(self, level):
        self._told = (max(0.0, min(1.0, float(level))), time.monotonic())

    def set_speaking(self, value):
        self.life.set_speaking(value)

    def set_intensity(self, level):
        self.life.intensity = max(0.05, min(1.0, level))

    def express_emotion(self, text, force=False):
        """The face of the words she is saying."""
        if self.music > 0:
            return
        found = _emotion_for(text or "")
        if found is None:
            return
        expr, reaction = found
        if expr != self.expr or force:
            self.life.feel(expr, FEEL_S)
        if reaction:
            self.trigger_reaction(reaction, silent=True)

    def show_expression(self, name, text=""):
        """A face on purpose; `text` is what her sign says."""
        laugh = str(name or "").strip().lower() in ("laugh", "risa")
        self.life.feel(name, FEEL_S + 2, str(text or "").strip())
        if laugh:
            self.trigger_reaction("laugh", silent=True)

    def show_sign(self, text, icon="", style="blue", seconds=2.6):
        self.life.show_sign(text, icon, style, seconds)

    def trigger_reaction(self, name=None, silent=False):
        done = self.life.react(name)
        if done and not silent and done not in ("sigh", "deep_sigh"):
            _sfx_play(done)

    # ── time and picture ──────────────────────────────────────────────────
    def _voice(self) -> None:
        """Her lips follow the sound that is really playing, when there is any."""
        from core import voice_meter
        told, at = self._told
        self.life.audio_target = max(voice_meter.level(), told if time.monotonic() - at < 0.2 else 0.0)

    def _hear(self) -> None:
        """What happened in the turn: his words, a tool, a job done."""
        from core import face_cues
        for cue in face_cues.take():
            if self.music > 0:
                continue
            if cue.mood:
                self.life.feel(cue.mood, cue.seconds, cue.text)
            else:
                self.life.awake()
                self.life.show_sign(cue.text, cue.icon, cue.style, cue.seconds)

    def _look(self) -> None:
        spot = self.mapFromGlobal(QCursor.pos())
        away = QPointF(spot) - QPointF(self.width() / 2, self.height() * 0.55)
        far = math.hypot(away.x(), away.y())
        reach = max(1.0, self.width() / 2)
        self.life.watching = None if far > _NEAR or not self.underMouse() and far > reach * 1.4 else (
            max(-1.0, min(1.0, away.x() / reach)), max(-1.0, min(1.0, away.y() / reach)))

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.1, now - self._last) if self._last else FRAME_MS / 1000.0
        self._last = now
        self._voice()
        self._hear()
        self._look()
        self.life.step(dt)
        pace = CALM_MS if self.life.calm() else FRAME_MS
        if pace != self.timer.interval():
            self.timer.setInterval(pace)
        self.update()

    def touch(self):
        """She laughs, blushes, and gets dizzy or cross when it is too much."""
        self._pressed = self._pressed + 1 if self.life.feeling_age < 4 and self.life.feeling else 1
        mood = ("grinning", "blush_smile", "loved", "rofl", "nausea", "pouting")[min(5, self._pressed - 1)]
        self.life._sign_wait = 0.0
        self.life.feel(mood, 3.2)

    def mousePressEvent(self, e):
        self.touch()
        e.ignore()

    def render_to(self, p, rect):
        _paint(p, QRectF(rect), self.life)

    def paintEvent(self, e):
        if self.width() <= 0 or self.height() <= 0:
            return
        p = QPainter(self)
        self.render_to(p, QRectF(self.rect()))
        p.end()


EXPRESSIONS = tuple(MOODS)
