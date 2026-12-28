"""The orbs show a loading animation while ERIS thinks or runs a tool
(eris-foundations S14)."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

BASE = Path(__file__).resolve().parent.parent
SPHERE = (BASE / "assets" / "sphere.html").read_text(encoding="utf-8")


def _animate_body() -> str:
    return SPHERE[SPHERE.index("function animate("):SPHERE.index("function startLoop")]


def test_thinking_has_its_own_look_not_the_speaking_colors():
    body = _animate_body()
    assert "speaking=(STATE==='SPEAKING')" in body
    assert "thinking=(STATE==='THINKING')" in body


def test_thinking_draws_a_sweep_and_a_spinner_ring():
    body = _animate_body()
    assert "sweep(" in body and "drawSpinner(" in body
    assert re.search(r"if\(thinking\)drawSpinner", body)
    assert "function drawSpinner(" in SPHERE and "function sweep(" in SPHERE


def test_both_orbs_use_the_same_sphere_page():
    """The small floating orb loads sphere.html too, so it gets the animation."""
    floating = (BASE / "gui" / "widgets" / "floating.py").read_text(encoding="utf-8")
    orb = (BASE / "gui" / "widgets" / "orb.py").read_text(encoding="utf-8")
    assert "WebGLOrb(self, floating=True" in floating
    assert '"sphere.html"' in orb


class _UI:
    def __init__(self):
        self.states, self.muted = [], False

    def set_state(self, s):
        self.states.append(s)

    def write_log(self, *_a):
        pass


def test_a_turn_marks_itself_busy_and_always_ends_listening(monkeypatch):
    from core.runtime import text_router
    mixin = next(v for v in vars(text_router).values()
                 if isinstance(v, type) and hasattr(v, "_gemini_get_response"))
    seen = {}

    class Host(mixin):
        pass

    host = Host.__new__(Host)
    host.ui = _UI()

    def turn(self, text):
        seen["busy"] = getattr(self, "_turn_busy", None)
        return ""
    monkeypatch.setattr(Host, "_gemini_turn", turn)
    assert host._gemini_get_response("hola") == ""
    assert seen["busy"] is True
    assert host._turn_busy is False


def test_an_empty_reply_does_not_leave_the_orb_thinking(monkeypatch):
    from core.runtime import text_router
    mixin = next(v for v in vars(text_router).values()
                 if isinstance(v, type) and hasattr(v, "_gemini_turn"))

    class Chat:
        def refresh_system_prompt(self, **_k):
            pass

        async def chat(self, _text):
            return ""

    class Host(mixin):
        pass

    host = Host.__new__(Host)
    host.ui = _UI()
    host._gemini_text_chat = Chat()
    host._shared = None
    assert host._gemini_get_response("hola") == ""
    assert host.ui.states[0] == "THINKING"
    assert host.ui.states[-1] == "LISTENING"


def test_after_a_tool_the_dispatcher_keeps_thinking_during_a_turn():
    src = (BASE / "core" / "tool_dispatcher.py").read_text(encoding="utf-8")
    assert src.count('"THINKING" if getattr(self._eris, "_turn_busy", False)') == 1  # every tool ends here
    assert 'self.ui.set_state("LISTENING")\n' not in src.split("async def execute(self, fc)")[1] \
        .split("# ── Special: sleep_mode")[0]
