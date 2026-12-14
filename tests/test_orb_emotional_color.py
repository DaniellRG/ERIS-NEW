"""The WebGL orb accepts the emotional tint every other avatar takes."""
from __future__ import annotations

import inspect
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gui.widgets.orb import ParticleOrb, WebGLOrb  # noqa: E402


def test_webgl_orb_takes_the_emotional_color_like_the_particle_orb():
    orb = SimpleNamespace()  # no Chromium needed: the page has no tint API
    WebGLOrb.set_emotional_color(orb, "#ff3366", 0.9, "Alegría")
    assert orb._emo_hex == "#ff3366"
    assert orb._emo_strength == 0.9
    assert orb._emo_name == "alegría"
    WebGLOrb.set_emotional_color(orb, "#00ff00", 7)
    assert orb._emo_strength == 1.0
    assert (inspect.signature(WebGLOrb.set_emotional_color).parameters.keys()
            == inspect.signature(ParticleOrb.set_emotional_color).parameters.keys())
