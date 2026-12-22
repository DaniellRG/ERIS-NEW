"""GPT (OpenAI) as the first brain for agent work; chat keeps Gemini."""
import io
import json
import urllib.error

import pytest

import core.agent_architecture as aa
from core import openai_brain as ob

FAKE_KEY = "test-openai-key-not-real"


# Provider order in agent work ------------------------------------------------

def _providers(monkeypatch, openai=None, gemini=None):
    calls = []
    monkeypatch.setattr(aa, "_openai_key", lambda: FAKE_KEY if openai is not None else "")
    monkeypatch.setattr(aa, "_openai_model", lambda: "gpt-test")
    monkeypatch.setattr(aa, "_gemini_key", lambda: "g" if gemini is not None else "")

    def fake_openai(messages, tools, max_tokens):
        calls.append("openai")
        return openai

    def fake_gemini(messages, max_tokens, tools):
        calls.append("gemini")
        return gemini

    monkeypatch.setattr(aa, "_chat_openai", fake_openai)
    monkeypatch.setattr(aa, "_chat_gemini", fake_gemini)
    return calls


def test_agent_work_asks_gpt_first_when_it_is_set_up(monkeypatch):
    calls = _providers(monkeypatch, openai={"content": "hecho", "tool_calls": [], "provider": "openai"},
                       gemini={"content": "no", "tool_calls": [], "provider": "gemini"})
    with aa.agent_work():
        r = aa._chat([{"role": "user", "content": "hola"}])
    assert r["provider"] == "openai" and calls == ["openai"]


def test_a_failing_gpt_call_falls_back_to_gemini(monkeypatch):
    calls = _providers(monkeypatch, openai=None,
                       gemini={"content": "ok", "tool_calls": [], "provider": "gemini"})
    monkeypatch.setattr(aa, "_openai_key", lambda: FAKE_KEY)
    with aa.agent_work():
        r = aa._chat([{"role": "user", "content": "hola"}])
    assert r["provider"] == "gemini" and calls == ["openai", "gemini"]


def test_without_gpt_agent_work_still_starts_with_gemini(monkeypatch):
    calls = _providers(monkeypatch, openai=None,
                       gemini={"content": "ok", "tool_calls": [], "provider": "gemini"})
    r = aa._chat([{"role": "user", "content": "hola"}])
    assert r["provider"] == "gemini" and calls == ["gemini"]


def test_a_key_without_a_chosen_model_is_not_used(monkeypatch):
    calls = _providers(monkeypatch, openai={"content": "x", "tool_calls": [], "provider": "openai"},
                       gemini={"content": "ok", "tool_calls": [], "provider": "gemini"})
    monkeypatch.setattr(aa, "_openai_model", lambda: "")
    with aa.agent_work():
        assert aa._chat([{"role": "user", "content": "hola"}])["provider"] == "gemini"
    assert calls == ["gemini"]


def test_a_tool_called_from_a_conversation_never_spends_gpt(monkeypatch):
    calls = _providers(monkeypatch, openai={"content": "x", "tool_calls": [], "provider": "openai"},
                       gemini={"content": "ok", "tool_calls": [], "provider": "gemini"})
    assert aa._chat([{"role": "user", "content": "verificá esto"}])["provider"] == "gemini"
    assert calls == ["gemini"]


def test_agent_work_ends_when_its_block_ends():
    with aa.agent_work():
        assert aa._agent_work() is True
    assert aa._agent_work() is False


def test_agent_loop_runs_as_agent_work(monkeypatch):
    seen = []
    monkeypatch.setattr(aa, "_agent_loop", lambda parameters=None, player=None: seen.append(aa._agent_work()) or "ok")
    assert aa.agent_loop({"goal": "x"}) == "ok"
    assert seen == [True] and aa._agent_work() is False


# The request itself ------------------------------------------------------------

class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_the_gpt_request_carries_model_tools_and_key(monkeypatch):
    monkeypatch.setattr(aa, "_openai_key", lambda: FAKE_KEY)
    monkeypatch.setattr(aa, "_openai_model", lambda: "gpt-test")
    seen = {}

    def urlopen(req, timeout=0):
        seen["url"] = req.full_url
        seen["auth"] = req.headers.get("Authorization")
        seen["body"] = json.loads(req.data.decode("utf-8"))
        answer = {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function",
             "function": {"name": "run_checks", "arguments": "{\"kind\": \"test\"}"}}]}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        return _Resp(json.dumps(answer).encode("utf-8"))

    monkeypatch.setattr(aa.urllib.request, "urlopen", urlopen)
    tools = [{"type": "function", "function": {"name": "run_checks", "parameters": {}}}]
    r = aa._chat_openai([{"role": "user", "content": "corré las pruebas"}], tools, 900)
    assert seen["url"] == "https://api.openai.com/v1/chat/completions"
    assert seen["auth"] == f"Bearer {FAKE_KEY}"
    assert seen["body"]["model"] == "gpt-test"
    assert seen["body"]["max_completion_tokens"] == 900
    assert seen["body"]["tools"] == tools
    assert r["provider"] == "openai"
    assert r["tool_calls"][0]["name"] == "run_checks"
    assert r["tool_calls"][0]["arguments"] == {"kind": "test"}


def test_a_rejected_gpt_request_is_logged_without_the_key(monkeypatch, capsys):
    monkeypatch.setattr(aa, "_openai_key", lambda: FAKE_KEY)
    monkeypatch.setattr(aa, "_openai_model", lambda: "gpt-test")

    def urlopen(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 429, f"quota for {FAKE_KEY}", {},
                                     io.BytesIO(FAKE_KEY.encode()))

    monkeypatch.setattr(aa.urllib.request, "urlopen", urlopen)
    assert aa._chat_openai([{"role": "user", "content": "x"}], None, 100) is None
    out = capsys.readouterr().out
    assert "429" in out and FAKE_KEY not in out


# Setup helpers -------------------------------------------------------------------

@pytest.mark.parametrize("model,expected", [
    ("gpt-5", True), ("gpt-4.1-mini", True), ("o3", True), ("o4-mini", True),
    ("gpt-4o-realtime-preview", False), ("gpt-4o-transcribe", False),
    ("gpt-4o-mini-tts", False), ("gpt-image-1", False), ("text-embedding-3-small", False),
    ("whisper-1", False), ("dall-e-3", False), ("gpt-4o-audio-preview", False),
    ("gpt-4o-search-preview", False), ("omni-moderation-latest", False),
])
def test_only_chat_models_are_offered(model, expected):
    assert ob.is_chat_model(model) is expected


def test_saving_keeps_other_keys_and_writes_no_bom(tmp_path):
    path = tmp_path / "api_keys.json"
    path.write_text(json.dumps({"gemini_api_key": "keep"}), encoding="utf-8")
    ob.save(FAKE_KEY, "gpt-test", path=path)
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    data = json.loads(raw.decode("utf-8"))
    assert data == {"gemini_api_key": "keep", "openai_api_key": FAKE_KEY,
                    "openai_agent_model": "gpt-test"}


def test_listing_models_checks_the_key_and_sorts_chat_models():
    class R:
        status_code = 200

        def json(self):
            return {"data": [{"id": "whisper-1"}, {"id": "gpt-5"}, {"id": "gpt-4.1"}]}

    seen = {}

    def get(url, headers=None, timeout=0):
        seen["url"], seen["auth"] = url, headers["Authorization"]
        return R()

    assert ob.list_chat_models(FAKE_KEY, get=get) == ["gpt-4.1", "gpt-5"]
    assert seen == {"url": "https://api.openai.com/v1/models", "auth": f"Bearer {FAKE_KEY}"}


def test_a_rejected_key_raises_without_showing_it():
    class R:
        status_code = 401

        def json(self):
            return {}

    with pytest.raises(ob.OpenAIError) as e:
        ob.list_chat_models(FAKE_KEY, get=lambda url, headers=None, timeout=0: R())
    assert "401" in str(e.value) and FAKE_KEY not in str(e.value)


def test_a_failed_save_leaves_no_copy_of_the_keys(tmp_path, monkeypatch):
    path = tmp_path / "api_keys.json"
    path.write_text("{}", encoding="utf-8")

    def boom(self, target):
        raise PermissionError("in use")

    monkeypatch.setattr(type(path), "replace", boom)
    with pytest.raises(PermissionError):
        ob.save(FAKE_KEY, "gpt-test", path=path)
    assert not (tmp_path / "api_keys.tmp").exists()
