"""The agent's Gemini provider supports tool calling (odd/tasks/eris-health-fixes.md, S1)."""
import json

import pytest

import core.agent_architecture as aa


class _Resp:
    def __init__(self, body):
        self._body = json.dumps(body).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def gemini(monkeypatch):
    """Only Gemini is available; capture the request payloads."""
    sent = []
    replies = []

    def urlopen(req, timeout=0):
        sent.append({"url": req.full_url, "body": json.loads(req.data.decode("utf-8"))})
        return _Resp(replies.pop(0))

    monkeypatch.setattr(aa.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(aa, "_gemini_key", lambda: "test-key")
    monkeypatch.setattr(aa, "_openrouter_key", lambda: "")
    monkeypatch.setattr(aa, "_ollama_available", lambda: False)
    monkeypatch.setattr(aa, "_track_chat_cost", lambda *a, **k: None)
    return {"sent": sent, "replies": replies}


TOOLS = [{"type": "function", "function": {
    "name": "file_api", "description": "files",
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "op"},
        "paths": {"type": "array", "items": {"type": "string"}, "description": "list"}},
        "required": ["action"]}}}]


def _call_reply(name, args, signature=None):
    part = {"functionCall": {"name": name, "args": args}}
    if signature:
        part["thoughtSignature"] = signature
    return {"candidates": [{"content": {"role": "model", "parts": [part]}}]}


def test_gemini_returns_tool_calls(gemini):
    gemini["replies"].append(_call_reply("file_api", {"action": "read", "path": "a.md"}))
    r = aa._chat([{"role": "system", "content": "sos ERIS"}, {"role": "user", "content": "leé a.md"}],
                 tools=TOOLS)
    assert r["provider"] == "gemini"
    assert [(t["name"], t["arguments"]) for t in r["tool_calls"]] == [
        ("file_api", {"action": "read", "path": "a.md"})]
    assert r["tool_calls"][0]["id"]


def test_gemini_request_declares_tools_and_system_instruction(gemini):
    gemini["replies"].append({"candidates": [{"content": {"parts": [{"text": "hola"}]}}]})
    aa._chat([{"role": "system", "content": "sos ERIS"}, {"role": "user", "content": "hola"}],
             tools=TOOLS)
    body = gemini["sent"][0]["body"]
    decl = body["tools"][0]["functionDeclarations"][0]
    assert decl["name"] == "file_api"
    assert decl["parameters"]["required"] == ["action"]
    assert decl["parameters"]["properties"]["paths"]["items"]["type"] == "STRING"
    assert body["systemInstruction"]["parts"][0]["text"] == "sos ERIS"
    assert all(c["role"] in ("user", "model") for c in body["contents"])
    assert "sos ERIS" not in json.dumps(body["contents"])


def test_tool_results_go_back_with_the_thought_signature(gemini):
    gemini["replies"] += [_call_reply("file_api", {"action": "read"}, signature="SIG1"),
                          {"candidates": [{"content": {"parts": [{"text": "listo FINALIZADO"}]}}]}]
    msgs = [{"role": "user", "content": "leé"}]
    r = aa._chat(msgs, tools=TOOLS)
    tc = r["tool_calls"][0]
    # the loop keeps the assistant turn the way agent_loop appends it
    msgs.append({"role": "assistant", "content": "", "tool_calls": [
        {"id": tc["id"], "type": "function", "thought_signature": tc.get("thought_signature"),
         "function": {"name": "file_api", "arguments": json.dumps(tc["arguments"])}}]})
    msgs.append({"role": "tool", "tool_call_id": tc["id"], "name": "file_api", "content": "contenido"})
    r2 = aa._chat(msgs, tools=TOOLS)
    assert r2["content"] == "listo FINALIZADO" and r2["tool_calls"] == []
    contents = gemini["sent"][1]["body"]["contents"]
    model_part = contents[1]["parts"][0]
    assert model_part["functionCall"] == {"name": "file_api", "args": {"action": "read"}}
    assert model_part["thoughtSignature"] == "SIG1"
    assert contents[2]["role"] == "user"
    assert contents[2]["parts"][0]["functionResponse"] == {
        "name": "file_api", "response": {"result": "contenido"}}


def test_parallel_tool_results_share_one_turn(gemini):
    gemini["replies"].append({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})
    msgs = [{"role": "user", "content": "x"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "1", "type": "function", "function": {"name": "a", "arguments": "{}"}},
                {"id": "2", "type": "function", "function": {"name": "b", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "1", "name": "a", "content": "ra"},
            {"role": "tool", "tool_call_id": "2", "name": "b", "content": "rb"}]
    aa._chat(msgs, tools=TOOLS)
    contents = gemini["sent"][0]["body"]["contents"]
    assert [c["role"] for c in contents] == ["user", "model", "user"]
    assert [p["functionResponse"]["name"] for p in contents[2]["parts"]] == ["a", "b"]


def test_gemini_is_tried_before_openrouter(gemini, monkeypatch):
    monkeypatch.setattr(aa, "_openrouter_key", lambda: "or-key")
    gemini["replies"].append({"candidates": [{"content": {"parts": [{"text": "hola"}]}}]})
    r = aa._chat([{"role": "user", "content": "hola"}], tools=TOOLS)
    assert r["provider"] == "gemini"
    assert "generativelanguage" in gemini["sent"][0]["url"]


def test_openrouter_still_answers_when_gemini_fails(gemini, monkeypatch):
    monkeypatch.setattr(aa, "_openrouter_key", lambda: "or-key")
    monkeypatch.setattr(aa, "_chat_gemini", lambda *a, **k: None)
    gemini["replies"].append({"choices": [{"message": {"content": "desde openrouter"}}]})
    r = aa._chat([{"role": "user", "content": "hola"}], tools=TOOLS)
    assert r["provider"] == "openrouter" and r["content"] == "desde openrouter"


def test_no_provider_is_an_error(gemini, monkeypatch):
    monkeypatch.setattr(aa, "_gemini_key", lambda: "")
    assert "error" in aa._chat([{"role": "user", "content": "hola"}])


def test_exhausted_model_falls_back_to_the_next_in_the_chain(gemini, monkeypatch):
    import io
    import urllib.error
    import core.model_config as mc
    monkeypatch.setattr(mc, "chain", lambda role: ["m-big", "m-lite"])
    monkeypatch.setattr(aa, "_GEMINI_COOLDOWN", {})
    urls = []

    def urlopen(req, timeout=0):
        urls.append(req.full_url)
        if "/m-big:" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 429, "quota", {}, io.BytesIO(b"{}"))
        return _Resp({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    monkeypatch.setattr(aa.urllib.request, "urlopen", urlopen)
    assert aa._chat([{"role": "user", "content": "a"}], tools=TOOLS)["content"] == "ok"
    assert aa._chat([{"role": "user", "content": "b"}], tools=TOOLS)["content"] == "ok"
    # the exhausted model is skipped on the next call instead of wasting a request
    assert [u.split("/models/")[1].split(":")[0] for u in urls] == ["m-big", "m-lite", "m-lite"]


def test_the_suite_never_reaches_a_live_provider():
    # tests/conftest.py blanks every provider; a test that wants one patches it in.
    assert aa._gemini_key() == "" and aa._openrouter_key() == "" and not aa._ollama_available()
    assert "error" in aa._chat([{"role": "user", "content": "hola"}])


# ── verifier probes (L7) ───────────────────────────────────────────────────────

def test_tool_turn_without_name_takes_the_name_of_its_call():
    contents, _ = aa._gemini_contents([
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "file_api", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "r"}])
    assert contents[2]["parts"][0]["functionResponse"]["name"] == "file_api"


def test_schema_type_list_picks_the_real_type():
    assert aa._gemini_schema({"type": ["string", "null"]})["type"] == "STRING"


def test_a_model_without_a_usable_answer_falls_to_the_next(gemini, monkeypatch):
    import core.model_config as mc
    monkeypatch.setattr(mc, "chain", lambda role: ["m1", "m2"])
    monkeypatch.setattr(aa, "_GEMINI_COOLDOWN", {})
    urls = []

    def urlopen(req, timeout=0):
        urls.append(req.full_url)
        if "/m1:" in req.full_url:
            return _Resp({"candidates": [{"finishReason": "SAFETY"}]})
        return _Resp({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    monkeypatch.setattr(aa.urllib.request, "urlopen", urlopen)
    assert aa._chat([{"role": "user", "content": "a"}])["content"] == "ok"
    assert len(urls) == 2


def test_other_providers_never_receive_gemini_signatures(gemini, monkeypatch):
    monkeypatch.setattr(aa, "_openrouter_key", lambda: "or-key")
    monkeypatch.setattr(aa, "_chat_gemini", lambda *a, **k: None)
    gemini["replies"].append({"choices": [{"message": {"content": "ok"}}]})
    aa._chat([{"role": "assistant", "content": "", "tool_calls": [
        {"id": "1", "type": "function", "thought_signature": "S",
         "function": {"name": "a", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "1", "name": "a", "content": "r"}], tools=TOOLS)
    assert "thought_signature" not in json.dumps(gemini["sent"][0]["body"])
