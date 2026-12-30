"""Her expressions: the numbers of each face, what floats around it and what its sign says.

A mood only names what differs from her face at rest (`face_pixels.REST`). Adding one
is adding a line here: every change from any mood to any other is worked out alone.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Mood:
    face: dict
    special: str = ""                 # eyes that are a drawing (face_pixels._special)
    steady: dict = field(default_factory=dict)   # what keeps floating, a second
    burst: tuple = ()                 # what bursts once: ((kind, how many), ...)
    signs: tuple = ()                 # words for her sign, one is picked
    icon: str = ""
    style: str = "pink"
    move: str = ""                    # how her head moves


def _m(special="", steady=None, burst=(), signs=(), icon="", style="pink", move="", **face) -> Mood:
    return Mood(face, special, steady or {}, tuple(burst), tuple(signs), icon, style, move)


_LAUGH = dict(open=0, bend=1, mouth=13, wide=14, smile=2.5, tongue=1, blush=1.1)
_TIRED = dict(open=0.62, lid=0.28, slant=-0.25, brow=1, brow_slant=-0.6)

MOODS: dict[str, Mood] = {
    # at ease
    "neutral": _m(),
    "talking": _m(smile=4.5, blush=0.9),
    "listening": _m(smile=5, wide=9.5, size=1.06, brow=0.0, blush=0.9, move="lean"),
    "smiling": _m(smile=6.5, wide=13, low=0.12, blush=1.1),
    "happy": _m(open=0, bend=1, smile=6, wide=12, blush=1.1, steady={"sparkle": 1.4}, move="sway",
                signs=("¡YUPI!", "¡QUÉ BIEN!"), icon="gold", style="yellow"),
    "rest": _m(open=0, bend=-0.8, smile=3.5, wide=8),
    "relieved": _m(open=0, bend=-0.8, smile=4.5, wide=9, burst=(("steam", 2),),
                   signs=("UF...", "MENOS MAL"), style="blue"),
    "cool": _m(open=0.8, lid=0.3, skew=-1, smile=4, wide=10, brow=1, brow_r=-3,
               steady={"sparkle": 0.8}, signs=("FÁCIL",), icon="gold", style="violet"),
    "music": _m(open=0, bend=0.9, smile=5.5, wide=10, steady={"note": 0.7, "notes": 0.35}, move="dance"),
    "focus": _m(open=0.86, lid=0.16, slant=0.3, smile=1, wide=6, brow=1, brow_slant=0.5,
                signs=("A VER...",), style="blue"),
    # laughs
    "grinning": _m(**_LAUGH, steady={"sparkle": 0.8}, move="bounce", signs=("JAJA", "JEJE", "JIJI"), icon="heart"),
    "rofl": _m("squeeze", mouth=14, wide=15, smile=2, tongue=1, blush=1.3, steady={"drop": 3.0},
               move="roll", signs=("JAJAJA", "¡NO PUEDO!"), icon="heart"),
    "tears_of_joy": _m(**{**_LAUGH, "cry": 0.5}, move="bounce", signs=("JAJAJA",), icon="heart"),
    "awkward_laugh": _m(open=0, bend=0.9, mouth=6, wide=11, smile=1.5, teeth=0.9, blush=1.2,
                        burst=(("sweat", 1),), signs=("JE... JE",), style="white"),
    "success": _m("star", mouth=10, wide=12, smile=3.5, tongue=1, blush=1.1,
                  burst=(("confetti", 22),), steady={"gold": 2.2}, move="jump",
                  signs=("¡LISTO!", "¡LO LOGRÉ!", "¡YA ESTÁ!"), icon="gold", style="yellow"),
    "party": _m(**_LAUGH, burst=(("confetti", 26),), steady={"confetti": 5.0, "gold": 1.0}, move="dance",
                signs=("¡FIESTA!",), icon="gold", style="violet"),
    "wink": _m(open_r=-1, bend_r=1, smile=6, wide=11, skew=-0.7, brow=0.6, burst=(("gold", 2),),
               move="tilt", signs=("¡CLARO!", "¡OK!"), icon="heart"),
    "yum": _m(open=0, bend=1, smile=6, wide=11, lick=1, steady={"heart": 0.5}, signs=("¡ÑAM!", "QUÉ RICO"),
              icon="heart"),
    "money": _m("money", mouth=8, wide=13, smile=3.5, teeth=0.4, tongue=1,
                steady={"coin": 2.2}, signs=("¡CHA-CHING!",), icon="coin", style="green"),
    # affection
    "loved": _m(open=0, bend=1, smile=6.5, wide=11, blush=1.4, steady={"heart": 1.8}, move="sway",
                signs=("AWW", "TE QUIERO"), icon="heart"),
    "in_love": _m("heart", mouth=8, wide=12, smile=4, tongue=1, blush=1.5,
                  steady={"heart": 2.8}, burst=(("heart", 5),), move="sway",
                  signs=("¡ME ENCANTA!", "AWW"), icon="heart"),
    "affection": _m(open=0.95, low=0.1, smile=6, wide=10, wet=0.35, blush=1.4, steady={"heart": 1.2},
                    move="tilt", signs=("AWW",), icon="heart"),
    "kiss": _m(open=0, bend=0.9, smile=0, wide=3.2, mouth=3.4, round=1, pink=1, blush=1.4,
               burst=(("heart", 3),), steady={"heart": 0.8}, signs=("MUAC",), icon="heart"),
    "blush_smile": _m(open=0.9, gaze_x=-3, gaze_y=3, smile=4, wide=7, wave=0.3, blush=1.6, brow=1,
                      brow_slant=-0.5, steady={"heart": 0.4}, move="tilt", signs=("JIJI",), icon="heart"),
    "embarrassed": _m("squeeze", smile=0, wide=8, wave=0.9, blush=1.6, steady={"steam": 2.0},
                      move="shiver", signs=("¡AY, NO!", "QUÉ PENA")),
    "flushed": _m(size=1.1, smile=0, wide=4, mouth=2.5, round=1, blush=1.6, brow=1, brow_y=-2,
                  steady={"steam": 1.4}, signs=("¡¿EH?!",)),
    "hug": _m(open=0, bend=1, mouth=7, wide=12, smile=4, tongue=1, blush=1.4, steady={"heart": 1.6},
              move="sway", signs=("¡ABRAZO!",), icon="heart"),
    "pleading": _m(size=1.14, wet=0.4, smile=-1.5, wide=5.5, wave=0.4, brow=1, brow_slant=-0.9, blush=1.2,
                   signs=("¿PORFA?",), icon="heart"),
    # thinking
    "thinking": _m(gaze_x=5, gaze_y=-5, smile=1, wide=6, skew=0.8, mouth_x=2, brow=1, brow_r=-3,
                   move="tilt", signs=("HMM...",), style="blue"),
    "pondering": _m(open=0.9, gaze_x=-4, gaze_y=-4, smile=0.5, wide=6, skew=-0.8, brow=1, brow_r=-2,
                    move="tilt", signs=("PENSANDO...",), style="blue"),
    "hmm": _m(open=0.86, lid=0.12, smile=0, wide=7, skew=1, brow=1, brow_r=-4, burst=(("question", 1),),
              move="tilt", signs=("¿MMM?", "¿CÓMO?"), style="yellow"),
    "rolling_eyes": _m(open=0.9, lid=0.22, gaze_x=4, gaze_y=-6, smile=-1, wide=7, brow=1, brow_y=-1,
                       signs=("AJÁ...",), style="white"),
    "squint": _m(open=0.55, lid=0.3, low=0.2, smile=0, wide=8, skew=0.6, brow=1, brow_slant=0.4,
                 signs=("A VER...",), style="white"),
    "wry": _m(open=0.85, lid=0.25, smile=3, wide=9, skew=-1.2, brow=1, brow_r=-3),
    "wry_shake": _m(open=0.8, lid=0.25, smile=0, wide=8, skew=-1, brow=1, move="shake", signs=("NOP",),
                    style="white"),
    "wry_nod": _m(open=0.9, lid=0.15, smile=4, wide=9, skew=-0.8, brow=1, move="nod", signs=("SIP",),
                  style="white"),
    # surprise and fear
    "surprised": _m(size=1.16, mouth=7, wide=5, round=1, smile=0, tongue=0.5, brow=1, brow_y=-3,
                    burst=(("exclaim", 1),), move="hop", signs=("¡OH!",), style="yellow"),
    "astonished": _m("star", mouth=10, wide=6.5, round=0.9, smile=0, tongue=0.8, brow=1, brow_y=-3,
                     steady={"gold": 3.0}, move="hop", signs=("¡GUAU!", "¡INCREÍBLE!"), icon="gold",
                     style="yellow"),
    "shocked": _m(size=1.2, mouth=12, wide=6.5, round=1, smile=0, tongue=0.4, brow=1, brow_y=-4, gloom=0.4,
                  burst=(("exclaim", 1),), move="hop", signs=("¡¿QUÉ?!",), style="yellow"),
    "fearful": _m(size=1.1, wet=0.4, smile=-1, wide=9, wave=1.2, brow=1, brow_slant=-1, gloom=0.7, blush=0.3,
                  steady={"sweat": 0.7}, move="shiver", signs=("¡AY!", "QUÉ MIEDO"), style="violet"),
    "screaming": _m(size=1.2, mouth=15, wide=9, round=0.8, smile=-1, tongue=0.6, brow=1, brow_slant=-0.8,
                    brow_y=-4, gloom=0.6, blush=0.3, burst=(("exclaim", 1),), move="shiver",
                    signs=("¡AAAH!",), style="yellow"),
    # sadness
    "smile_tear": _m(open=0, bend=0.9, smile=5, wide=10, cry=0.35, blush=1.1, signs=("SNIF",),
                     icon="drop", style="blue"),
    "holding_tears": _m(size=1.06, wet=0.8, slant=-0.4, smile=-1.5, wide=7, wave=0.8, brow=1,
                        brow_slant=-1, signs=("SNIF...",), icon="drop", style="blue"),
    "sad": _m(open=0.92, wet=0.55, slant=-0.7, gaze_y=2, smile=-4, wide=8.5, brow=1, brow_slant=-1,
              blush=0.6, gloom=0.25, steady={"drop": 0.4}, move="droop", signs=("SNIF",), icon="drop",
              style="blue"),
    "crying": _m(open=0.85, wet=0.9, slant=-0.8, smile=-4, wide=8.5, wave=0.4, cry=0.6, brow=1,
                 brow_slant=-1, gloom=0.3, move="droop", signs=("SNIF... SNIF",), icon="drop", style="blue"),
    "sobbing": _m(open=0, bend=0.9, mouth=11, wide=12, smile=-4.5, tongue=1, cry=1, brow=1, brow_slant=-1,
                  gloom=0.35, steady={"drop": 3.5}, move="shiver", signs=("¡BUAAA!",), icon="drop",
                  style="blue"),
    # anger
    "pouting": _m(open=0.9, slant=0.35, gaze_x=-4, smile=-2.5, wide=5.5, brow=1, brow_slant=0.7, blush=1.4,
                  burst=(("steam", 2),), signs=("¡HMPF!",), style="red"),
    "angry": _m(open=0.95, slant=0.9, smile=-3.5, wide=8, brow=1, brow_slant=1.1, brow_y=2, blush=0.9,
                heat=0.35, steady={"anger": 0.7, "steam": 1.2}, move="shiver", signs=("¡GRR!",), icon="anger",
                style="red"),
    "devil": _m(open=0.85, slant=0.8, smile=6, wide=13, mouth=5, teeth=0.5, brow=1, brow_slant=1, heat=0.25,
                steady={"flame": 1.8}, move="sway", signs=("MUAJAJA",), icon="flame", style="violet"),
    # body
    "sleepy": _m(**{**_TIRED, "open": 0.5}, smile=1, wide=5, steady={"z": 0.45}, move="drowse",
                 signs=("ZZZ...",), icon="z", style="blue"),
    "asleep": _m(open=0, bend=-1, smile=1.5, wide=3.4, mouth=2.4, round=1, steady={"z": 0.55}, move="drowse"),
    "nausea": _m("spiral", smile=-1, wide=9, wave=1.2, green=0.8, blush=0.2, move="roll",
                 signs=("UGH...",), style="green"),
    "hot": _m(open=0.7, lid=0.25, slant=-0.3, mouth=6, wide=9, smile=1, tongue=1, lick=0.8, heat=0.8,
              blush=1.4, brow=1, brow_slant=-0.6, steady={"sweat": 0.9}, signs=("QUÉ CALOR",), icon="flame",
              style="red"),
    "cold": _m("squeeze", mouth=5, wide=10, smile=0, teeth=1, wave=0.3, gloom=0.35, blush=1.5,
               steady={"snow": 3.0}, move="shiver", signs=("BRRR",), icon="snow", style="blue"),
    "idea": _m(size=1.1, mouth=6, wide=9, smile=4, tongue=1, brow=1, brow_y=-3, burst=(("bulb", 1),),
               steady={"gold": 1.2}, move="hop", signs=("¡YA SÉ!", "¡IDEA!"), icon="bulb", style="yellow"),
}

ALIASES = {
    "surprise": "surprised", "devious": "devil", "confused": "hmm", "smile": "smiling",
    "rolling": "rolling_eyes", "flirty": "wink", "excited": "success", "in love": "in_love",
    "inlove": "in_love", "love": "loved", "blushing": "blush_smile", "laugh": "grinning",
    "risa": "grinning", "tired": "sleepy", "cry": "crying", "mad": "angry", "scared": "fearful",
}


def named(name: str) -> str:
    """The mood of a name or one of its aliases; her face at rest when it is unknown."""
    name = (name or "neutral").strip().lower()
    name = ALIASES.get(name, name)
    return name if name in MOODS else "neutral"
