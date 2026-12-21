"""Local vision fallback (core/local_vision.py): Qwen3-VL on Ollama answers
only after every Gemini vision model failed. No test reaches Ollama."""
import base64
import io
import json

import pytest

from core import local_vision as lv


def _png(w=40, h=30) -> str:
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode("ascii")


def _img(data=None):
    return {"inline_data": {"mime_type": "image/png", "data": data or _png()}}


class _Resp:
    def __init__(self, status=200, content="hola"):
        self.status_code = status
        self._content = content

    def json(self):
        return {"message": {"role": "assistant", "content": self._content}}


@pytest.fixture
def ollama(monkeypatch):
    """A fake Ollama server: records every request, answers ``reply``."""
    import requests
    state = {"calls": [], "reply": _Resp()}

    def post(url, json=None, timeout=None, **kw):
        state["calls"].append({"url": url, "json": json, "timeout": timeout})
        return state["reply"]

    monkeypatch.setattr(lv, "_server_ready", lambda: True)
    monkeypatch.setattr(lv, "_config", lambda: {"enabled": True, "model": "qwen3-vl:4b", "num_ctx": 16384})
    monkeypatch.setattr(requests, "post", post)
    return state


def test_text_and_images_keep_their_order():
    a, b = _png(), _png(50, 20)
    msgs = lv._messages([{"text": "[00:01]"}, _img(a), {"text": "[00:05]"}, _img(b), {"text": "¿Qué pasa?"}])
    assert [m["content"] for m in msgs] == ["[00:01]", "[00:05]", "¿Qué pasa?"]
    assert msgs[0]["images"] == [a] and msgs[1]["images"] == [b] and "images" not in msgs[2]


def test_ask_sends_the_model_and_strips_thinking(ollama):
    ollama["reply"] = _Resp(content="<think>mmm</think>\n Un botón rojo. ")
    text, why = lv.ask([{"text": "¿Qué ves?"}, _img()])
    assert (text, why) == ("Un botón rojo.", None)
    call = ollama["calls"][0]
    assert call["url"] == "http://127.0.0.1:11434/api/chat"
    body = call["json"]
    assert body["model"] == "qwen3-vl:4b" and body["stream"] is False
    assert body["keep_alive"] == lv.KEEP_ALIVE and "format" not in body
    assert body["messages"][0]["content"] == "¿Qué ves?" and len(body["messages"][0]["images"]) == 1


def test_json_mode_asks_for_json(ollama):
    ollama["reply"] = _Resp(content='{"ok": true}')
    assert lv.ask([{"text": "x"}, _img()], json_mode=True) == ('{"ok": true}', None)
    assert ollama["calls"][0]["json"]["format"] == "json"


def test_missing_model_says_how_to_get_it(ollama):
    ollama["reply"] = _Resp(status=404)
    text, why = lv.ask([{"text": "x"}, _img()])
    assert text is None and "ollama pull qwen3-vl:4b" in why


def test_other_http_error(ollama):
    ollama["reply"] = _Resp(status=500)
    assert lv.ask([{"text": "x"}]) == (None, "visión local: Ollama respondió HTTP 500")


def test_empty_answer_is_a_failure(ollama):
    ollama["reply"] = _Resp(content="<think>solo pensé</think>")
    text, why = lv.ask([{"text": "x"}])
    assert text is None and "no devolvió texto" in why


def test_turned_off_never_calls(ollama, monkeypatch):
    monkeypatch.setattr(lv, "_config", lambda: {"enabled": False, "model": "m", "num_ctx": 1})
    text, why = lv.ask([{"text": "x"}, _img()])
    assert text is None and "local_vision_enabled" in why and ollama["calls"] == []


def test_server_down_never_calls(ollama, monkeypatch):
    monkeypatch.setattr(lv, "_server_ready", lambda: False)
    text, why = lv.ask([{"text": "x"}, _img()])
    assert text is None and "Ollama" in why and ollama["calls"] == []


def test_config_defaults(monkeypatch):
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "load_api_keys", lambda: {})
    assert lv._config() == {"enabled": True, "model": "qwen3-vl:4b-instruct", "num_ctx": 16384}
    monkeypatch.setattr(cm, "load_api_keys", lambda: {"local_vision_enabled": False,
                                                      "local_vision_model": "qwen3-vl:8b",
                                                      "local_vision_num_ctx": "8192"})
    assert lv._config() == {"enabled": False, "model": "qwen3-vl:8b", "num_ctx": 8192}


def test_big_images_are_shrunk():
    from PIL import Image
    small = lv._shrink(_png(3000, 1500))
    w, h = Image.open(io.BytesIO(base64.b64decode(small))).size
    assert max(w, h) == lv.MAX_SIDE and (w, h) == (1280, 640)
    tiny = _png()
    assert lv._shrink(tiny) == tiny


def test_with_fallback_uses_local_only_after_remote_failed(monkeypatch):
    asked = []
    monkeypatch.setattr(lv, "ask", lambda parts, json_mode=False: asked.append(json_mode) or ("local", None))
    assert lv.with_fallback(lambda p: ("remoto", None), [{"text": "x"}]) == ("remoto", None)
    assert asked == []
    assert lv.with_fallback(lambda p: (None, "429"), [{"text": "x"}], json_mode=True) == ("local", None)
    assert asked == [True]


def test_with_fallback_reports_both_reasons(monkeypatch):
    monkeypatch.setattr(lv, "ask", lambda parts, json_mode=False: (None, "visión local: sin Ollama"))
    assert lv.with_fallback(lambda p: (None, "ningún modelo respondió"), []) == (
        None, "ningún modelo respondió; visión local: sin Ollama")


def test_photos_and_videos_fall_back_to_the_local_model(monkeypatch):
    from actions import video_analyzer as va
    monkeypatch.setattr(va, "_gemini_vision_remote", lambda parts: (None, "gemini HTTP 429"))
    seen = []
    monkeypatch.setattr(lv, "ask", lambda parts, json_mode=False: seen.append((parts, json_mode)) or ("Un gato.", None))
    parts = [{"text": "¿Qué hay?"}, _img()]
    assert va._gemini_vision(parts) == ("Un gato.", None)
    assert seen == [(parts, False)]


def test_photos_use_gemini_when_it_answers(monkeypatch):
    from actions import video_analyzer as va
    monkeypatch.setattr(va, "_gemini_vision_remote", lambda parts: ("Un perro.", None))
    monkeypatch.setattr(lv, "ask", lambda *a, **k: pytest.fail("local model used while Gemini answered"))
    assert va._gemini_vision([{"text": "x"}]) == ("Un perro.", None)


def test_click_finding_falls_back_to_the_local_model(monkeypatch):
    """Qwen3-VL points as [x, y] (its own format): the local request asks for
    that order and the answer is turned back into Gemini's [y, x]."""
    from core import screen_grounding as sg
    monkeypatch.setattr(sg, "_ask_gemini", lambda parts: (None, "ningún modelo de visión respondió"))
    seen = []
    answer = json.dumps({"thought": "veo Cancelar", "action": "drag", "point": [250, 500],
                         "point2": [750, 100], "expect": "se mueve"})
    monkeypatch.setattr(lv, "ask", lambda parts, json_mode=False: seen.append((parts, json_mode)) or (answer, None))
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (800, 600)).save(out, "PNG")
    act = sg.next_action("arrastrar el aviso", out.getvalue(), 800, 600, [])
    assert act["action"] == "drag" and act["point"] == (200, 300) and act["point2"] == (600, 60)
    parts, json_mode = seen[0]
    assert json_mode is True
    prompt = parts[0]["text"]
    assert "[x, y]" in prompt and "[y, x]" not in prompt


def test_local_answer_without_points_is_left_alone(monkeypatch):
    from core import screen_grounding as sg
    monkeypatch.setattr(sg, "_ask_gemini", lambda parts: (None, "429"))
    monkeypatch.setattr(lv, "ask", lambda parts, json_mode=False: ('{"ok": false, "why": "no cambió"}', None))
    assert sg.verify("se abre", b"x", b"y") == (False, "no cambió")


def test_click_finding_error_names_both_failures(monkeypatch):
    from core import screen_grounding as sg
    monkeypatch.setattr(sg, "_ask_gemini", lambda parts: (None, "Gemini HTTP 429"))
    with pytest.raises(sg.GroundingError, match="Gemini HTTP 429; visión local"):
        sg.verify("se abre", b"x", b"y")


def test_gemini_point_is_never_swapped(monkeypatch):
    from core import screen_grounding as sg
    monkeypatch.setattr(sg, "_ask_gemini", lambda parts: ('{"point": [100, 900]}', None))
    monkeypatch.setattr(lv, "ask", lambda *a, **k: pytest.fail("local model used while Gemini answered"))
    assert json.loads(sg._ask([{"text": "[y, x]"}])[0])["point"] == [100, 900]
