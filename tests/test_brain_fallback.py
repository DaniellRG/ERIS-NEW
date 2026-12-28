"""When Gemini cannot answer: OpenRouter rests its failing models, then the model on this PC."""
import asyncio
import time

import pytest
import requests

import core.gemini_text_chat as gtc
from core import gemini_quota, local_chat, local_vision, turn_guard
from core.gemini_text_chat import GeminiTextChat


class Resp:
    def __init__(self, status=200, content="Hola", text=""):
        self.status_code, self.content, self.text = status, content, text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} Client Error", response=self)

    def json(self):
        return {"choices": [{"message": {"content": self.content}}]}


def a_chat(models=("a", "b:free"), gemini=True, owner=True):
    c = object.__new__(GeminiTextChat)
    c._history, c._system, c._system_compact = [], "sys", "sys"
    c._use_gemini, c._use_openrouter = gemini, True
    c._use_xkairo = c._use_groq = c._use_ollama = False
    c._openrouter_use_compact, c._openrouter_api_key = True, "k"
    c._openrouter_url, c._openrouter_max_tokens = "https://openrouter.test", 64
    c._openrouter_model, c._openrouter_fallbacks = models[0], list(models[1:])
    c._recall_memories = c._offer_tools = owner

    async def nothing():
        return None
    c._compact_history = nothing
    return c


@pytest.fixture
def cloud(monkeypatch):
    """OpenRouter answering from ``answers`` (model -> Resp or error)."""
    import core.token_sync as ts
    monkeypatch.setattr(ts, "sync_token", lambda: None)
    monkeypatch.setattr(gtc, "_gemini_tools", lambda text: [])
    monkeypatch.setattr(gtc, "_OPENROUTER_REST", {})
    monkeypatch.setattr(gtc, "_all_chat_models", lambda: ["m1"])
    tried, bodies, answers = [], [], {}

    def post(url, json=None, **kw):
        tried.append(json["model"])
        bodies.append(json)
        out = answers.get(json["model"], Resp())
        if isinstance(out, Exception):
            raise out
        return out
    monkeypatch.setattr(requests, "post", post)
    return type("Cloud", (), {"tried": tried, "answers": answers, "bodies": bodies})


def ask(chat, text="hola"):
    return asyncio.run(chat._chat_openrouter(text))


# --- OpenRouter does not insist ---------------------------------------------------------------

@pytest.mark.parametrize("failure, seconds", [
    (Resp(402), 5 * 3600), (Resp(404), 20 * 3600), (Resp(429), 30), (Resp(200, content=""), 300),
    (Resp(503), 300), (requests.exceptions.ReadTimeout("slow"), 300)])
def test_a_model_that_failed_is_not_asked_again_for_a_while(cloud, monkeypatch, failure, seconds):
    cloud.answers["a"] = failure
    chat = a_chat()
    assert ask(chat) == "Hola" and cloud.tried == ["a", "b:free"]
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + seconds)
    assert ask(chat) == "Hola" and cloud.tried == ["a", "b:free", "b:free"]
    monkeypatch.setattr(time, "time", lambda: now + 90000)
    ask(chat)
    assert cloud.tried[-2:] == ["a", "b:free"]


def test_the_daily_limit_rests_every_free_model(cloud):
    cloud.answers["b:free"] = Resp(429, text='{"error": {"message": "Rate limit exceeded: free-models-per-day"}}')
    cloud.answers["a"] = Resp(402)
    chat = a_chat(("a", "b:free", "c:free", "d:free"))
    assert ask(chat).startswith("Error de OpenRouter")
    assert cloud.tried == ["a", "b:free"]  # the others share that limit
    assert ask(chat).startswith("Error de OpenRouter") and len(cloud.tried) == 2


def test_the_only_brain_is_always_asked(cloud):
    cloud.answers.update({"a": Resp(402), "b:free": Resp(503)})
    chat = a_chat(gemini=False)
    ask(chat)
    cloud.answers["a"] = Resp()
    assert ask(chat) == "Hola"


# --- the model on this PC ---------------------------------------------------------------------

@pytest.fixture
def local(monkeypatch):
    """The local model answering from ``answers`` (messages), with what it was asked."""
    asked, answers = [], []

    def chat(messages, tools=None, **kw):
        asked.append({"messages": [dict(m) for m in messages], "tools": tools})
        return (answers.pop(0), None) if answers else (None, "apagado")
    monkeypatch.setattr(local_vision, "chat", chat)
    monkeypatch.setattr(local_vision, "_server_ready", lambda: True)
    monkeypatch.setattr(local_vision, "_config", lambda: {"enabled": True, "model": "m", "num_ctx": 8192})
    return type("Local", (), {"asked": asked, "answers": answers})


def no_cloud(chat, cloud, back_in=3600):
    cloud.answers.update({"a": Resp(402), "b:free": Resp(429)})
    gemini_quota._until["m1"] = time.time() + back_in

    async def gemini(text, **kw):
        from google.genai import types
        if not chat._asked_last(text):
            chat._history.append(types.Content(role="user", parts=[types.Part.from_text(text=text)]))
        return "Error de Gemini: cuota agotada (429)" if gtc._back_in("m1") else "Volví."
    chat._chat_gemini = gemini


def test_with_no_cloud_the_pc_answers_and_does_things(cloud, local):
    chat = a_chat()
    no_cloud(chat, cloud)
    local.answers += [{"content": "", "tool_calls": [{"function": {"name": "open_app", "arguments": {"app_name": "Discord"}}}]},
                      {"content": "<think>x</think>Ya abrí Discord."}]
    ran = []

    async def run(name, args):
        ran.append((name, args))
        return "Abrí Discord."
    chat._execute_tool = run
    assert asyncio.run(chat._chat_failover("abre Discord")) == "Ya abrí Discord."
    assert ran == [("open_app", {"app_name": "Discord"})]
    first, second = local.asked
    names = [t["function"]["name"] for t in first["tools"]]
    assert "open_app" in names and len(names) <= 15
    assert first["messages"][-1] == {"role": "user", "content": "abre Discord"}
    assert [m["content"] for m in first["messages"]].count("abre Discord") == 1
    assert second["messages"][-1]["role"] == "tool" and "Abrí Discord." in second["messages"][-1]["content"]
    # Gemini's history stays valid for the next turn: what he asked once, and her reply
    assert [(c.role, c.parts[0].text) for c in chat._history] == [("user", "abre Discord"), ("model", "Ya abrí Discord.")]


def test_a_local_model_that_goes_round_and_round_is_stopped(cloud, local):
    chat = a_chat()
    no_cloud(chat, cloud)
    call = {"content": "", "tool_calls": [{"function": {"name": "web_search", "arguments": {"query": "x"}}}]}
    local.answers += [call, call, {"content": "No encontré nada."}]
    ran = []

    async def run(name, args):
        ran.append(name)
        return "nada"
    chat._execute_tool = run
    assert asyncio.run(chat._chat_failover("busca x")) == "No encontré nada."
    assert ran == ["web_search"] and local.asked[-1]["tools"] is None  # the same call is not made twice


def test_chats_with_other_people_never_get_the_owners_tools(cloud, local):
    chat = a_chat(owner=False)
    no_cloud(chat, cloud)
    local.answers.append({"content": "hola"})
    assert asyncio.run(chat._chat_failover("hola")) == gtc.NO_BRAIN and not local.asked


def test_without_a_local_model_it_is_said(cloud, monkeypatch):
    chat = a_chat()
    no_cloud(chat, cloud)
    assert asyncio.run(chat._chat_failover("hola")) == gtc.NO_BRAIN


def test_gemini_back_in_a_moment_is_better_than_the_small_model(cloud, local, monkeypatch):
    now, slept = [time.time()], []
    monkeypatch.setattr(time, "time", lambda: now[0])

    def sleep(s):
        slept.append(s)
        now[0] += s
    monkeypatch.setattr(time, "sleep", sleep)
    chat = a_chat()
    no_cloud(chat, cloud, back_in=20)
    assert asyncio.run(chat._chat_failover("hola")) == "Volví."
    assert 18 < sum(slept) < 25 and not local.asked


def test_the_next_brain_knows_what_was_already_done(cloud):
    chat = a_chat()

    async def gemini(text, **kw):
        turn_guard.current().note("whatsapp", {"to": "Juan"}, "Mensaje enviado a Juan.")
        return "Error de Gemini: 503"
    chat._chat_gemini = gemini
    _work, token = turn_guard.begin()
    try:
        asyncio.run(chat._chat_failover("mandale hola a Juan"))
    finally:
        turn_guard.end(token)
    said = cloud.bodies[-1]["messages"][-1]["content"]
    assert said.startswith("mandale hola a Juan") and "whatsapp" in said and "no lo repitas" in said


# --- in his words -----------------------------------------------------------------------------

def test_a_failure_is_told_in_plain_words(monkeypatch):
    monkeypatch.setattr(gtc, "_all_chat_models", lambda: ["m1"])
    assert gtc.in_plain_words("Hola.") == "Hola."
    gemini_quota._until["m1"] = time.time() + 40
    said = gtc.in_plain_words(gtc.NO_BRAIN)
    assert "backend" not in said and "segundos" in said
    gemini_quota._until["m1"] = time.time() + 3000
    said = gtc.in_plain_words("Error de Ollama: x")
    assert "Ollama" not in said and "cupo" in said
    gemini_quota._until.clear()
    assert "internet" in gtc.in_plain_words(gtc.NO_BRAIN)


def test_the_local_system_text_has_no_name_written_in_the_code(monkeypatch):
    from core import owner
    monkeypatch.setattr(owner, "owner_name", lambda: "")
    assert "tu persona" in local_chat.system_text()


def a_host(reply, waits=0):
    from core.runtime import text_router
    mixin = next(v for v in vars(text_router).values() if isinstance(v, type) and hasattr(v, "_gemini_turn"))

    class Chat:
        def refresh_system_prompt(self, **_k):
            pass

        async def chat(self, _text):
            if waits:
                self.on_quota_wait(waits)
            return reply

    class Host(mixin):
        kept = 0

        def _persist_chat_history(self):
            self.kept += 1

    host = Host.__new__(Host)
    host.log, host.said = [], []
    host.ui = type("UI", (), {"muted": False, "set_state": lambda s, x: None, "write_log": lambda s, m: host.log.append(m)})()
    host._gemini_text_chat, host._shared = Chat(), None
    host._cascade_voice_obj = type("Voice", (), {"say_now": lambda s, line: host.said.append(line)})()
    return host


def test_on_the_pc_a_failure_is_said_plainly_and_not_kept(monkeypatch):
    monkeypatch.setattr(gtc, "_all_chat_models", lambda: ["m1"])
    host = a_host(gtc.NO_BRAIN)
    said = host._gemini_turn("hola")
    assert said and "backend" not in said and host.kept == 0
    assert host.log[-1] == f"ERIS: {said}"
    assert a_host("Error de sintaxis en la línea 3.")._gemini_turn("¿qué ves?") == "Error de sintaxis en la línea 3."


def test_a_long_wait_is_said_aloud_only_in_a_spoken_turn():
    from core import learning_log
    host = a_host("Listo, ya está.", waits=40)
    host._gemini_turn("hola")
    assert not host.said and any("40 s" in line for line in host.log)
    with learning_log.channel("cascade"):
        host._gemini_turn("hola")
    assert len(host.said) == 1


def test_telegram_gets_the_plain_words_too(monkeypatch):
    from core import telegram_channel
    monkeypatch.setattr(gtc, "_all_chat_models", lambda: ["m1"])
    brain = telegram_channel.Brain()

    class Chat:
        async def chat(self, _text):
            return gtc.NO_BRAIN
    brain._chat, brain._loop = Chat(), asyncio.new_event_loop()
    try:
        assert "backend" not in brain("hola")
    finally:
        brain._loop.close()
