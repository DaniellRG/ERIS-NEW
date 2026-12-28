"""A Gemini limit per minute rests a model for seconds; the day's limit, for an hour (core/gemini_quota.py)."""
import asyncio

import pytest

import core.gemini_text_chat as gtc
from core import gemini_quota as quota

MINUTE = ("429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota. \\n* Quota "
          "exceeded for metric: generate_content_free_tier_input_token_count, limit: 250000, model: m1, description: "
          "Generate content input tokens per minute limit exceeded on Free Tier.\\nPlease retry in 55.616955413s.', "
          "'details': [{'violations': [{'quotaId': 'GenerateContentInputTokensPerModelPerMinute-FreeTier'}]}, "
          "{'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '55s'}]}}")
DAY = ("429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'details': [{'violations': [{'quotaId': "
       "'GenerateRequestsPerDayPerProjectPerModel-FreeTier'}]}, {'retryDelay': '30s'}]}}")


class Clock:
    def __init__(self):
        self.now, self.slept = 1_000_000.0, 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.slept += seconds


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr("time.time", c.time)
    monkeypatch.setattr("time.sleep", c.sleep)
    monkeypatch.setattr(quota, "_until", {})
    monkeypatch.setattr(gtc, "_MODEL_COOLDOWN", {})
    return c


# --- how long -------------------------------------------------------------------------------

def test_the_minute_limit_rests_what_google_says():
    assert 55 <= quota.rest_seconds(MINUTE) <= 58


def test_the_day_limit_rests_an_hour_whatever_delay_it_names():
    assert quota.rest_seconds(DAY) == 3600


@pytest.mark.parametrize("error", ["429 RESOURCE_EXHAUSTED", "", None])
def test_a_limit_without_a_reason_rests_a_few_minutes(error):
    assert 60 < quota.rest_seconds(error) <= 600


def test_json_answers_are_read_too():
    assert 12 <= quota.rest_seconds('{"error": {"details": [{"retryDelay": "11.4s"}]}}') <= 14


# --- every part shares it -------------------------------------------------------------------

def test_a_model_spent_by_the_chat_is_skipped_by_the_short_requests_and_the_eyes(clock):
    from core import model_router
    quota.spent("m1", MINUTE)
    assert model_router.awake(["m1", "m2"]) == ["m2"]
    clock.now += 58
    assert model_router.awake(["m1", "m2"]) == ["m1", "m2"]


def test_a_short_request_rests_the_model_for_the_minute_only(clock):
    from core import model_router
    model_router.rest_model("m1", "429", MINUTE)
    assert quota.resting("m1")
    clock.now += 58
    assert not quota.resting("m1")


def test_the_agent_waits_for_the_minute_too(clock, monkeypatch):
    from core import agent_architecture as aa
    answers = [MINUTE, {"content": "listo", "tool_calls": [], "provider": "gemini"}]
    monkeypatch.setattr(aa, "_gemini_key", lambda: "k")
    monkeypatch.setattr(aa, "_gemini_models", lambda: ["m1"])
    monkeypatch.setattr(aa, "_GEMINI_COOLDOWN", {})

    def generate(model, *_a):
        out = answers.pop(0)
        if isinstance(out, str):
            quota.spent(model, out)
            return 429
        return out
    monkeypatch.setattr(aa, "_gemini_generate", generate)
    assert aa._chat_gemini([], 100)["content"] == "listo"
    assert 50 < clock.slept < 70


def test_the_agent_does_not_wait_an_hour(clock, monkeypatch):
    from core import agent_architecture as aa
    monkeypatch.setattr(aa, "_gemini_key", lambda: "k")
    monkeypatch.setattr(aa, "_gemini_models", lambda: ["m1"])
    monkeypatch.setattr(aa, "_GEMINI_COOLDOWN", {})
    monkeypatch.setattr(aa, "_gemini_generate", lambda model, *_a: quota.spent(model, DAY) and 429)
    assert aa._chat_gemini([], 100) is None and clock.slept == 0


# --- the chat -------------------------------------------------------------------------------

class Part:
    def __init__(self, text=None, call=None):
        self.text, self.function_call = text, call


def chat_with(monkeypatch, answers, models=("m1",)):
    """A chat whose models answer from ``answers`` (model -> list, one per request)."""
    chat = object.__new__(gtc.GeminiTextChat)
    asked = []

    class Models:
        def generate_content(self, model, **_kw):
            asked.append(model)
            out = answers[model].pop(0)
            if isinstance(out, Exception):
                raise out
            content = type("Content", (), {"parts": [out], "role": "model"})()
            return type("R", (), {"candidates": [type("Cand", (), {"content": content})()]})()

    chat._client = type("C", (), {"models": Models()})()
    chat._history, chat._system = [], ""
    chat._use_gemini, chat._use_openrouter = True, False
    chat._use_xkairo = chat._use_groq = chat._use_ollama = False
    monkeypatch.setattr(gtc, "_gemini_tools", lambda text: [])
    monkeypatch.setattr(gtc, "_get_chat_model", lambda: models[0])
    monkeypatch.setattr(gtc, "_chat_chain", lambda: list(models))

    async def nothing():
        return None
    chat._compact_history = nothing
    return chat, asked


def test_in_the_middle_of_a_job_she_waits_for_the_minute(clock, monkeypatch):
    call = type("FC", (), {"name": "web_search", "args": {"query": "x"}})()
    chat, asked = chat_with(monkeypatch, {"m1": [Part(call=call), RuntimeError(MINUTE), Part("Encontré esto.")]})
    ran, notes = [], []

    async def run(name, args):
        ran.append(name)
        return "resultado"
    chat._execute_tool = run
    chat.on_quota_wait = notes.append
    assert asyncio.run(chat._chat_gemini("buscá x")) == "Encontré esto."
    assert ran == ["web_search"]  # the work done before the limit is not lost nor repeated
    assert 50 < clock.slept < 70 and len(notes) == 1 and 50 < notes[0] < 70


def test_at_the_start_of_a_turn_she_does_not_wait_a_minute(clock, monkeypatch):
    chat, _asked = chat_with(monkeypatch, {"m1": [RuntimeError(MINUTE)]})
    assert asyncio.run(chat._chat_gemini("hola")).startswith("Error de Gemini")
    assert clock.slept < 5


def test_a_few_seconds_left_are_waited(clock, monkeypatch):
    chat, asked = chat_with(monkeypatch, {"m1": [Part("Hola.")]})
    quota.spent("m1", "429 'retryDelay': '6s'")
    assert asyncio.run(chat._chat_gemini("hola")) == "Hola."
    assert 5 < clock.slept < 9


def test_his_stop_cuts_the_wait(clock, monkeypatch):
    from core import work_stop
    call = type("FC", (), {"name": "web_search", "args": {}})()
    chat, _asked = chat_with(monkeypatch, {"m1": [Part(call=call), RuntimeError(MINUTE)]})

    async def run(name, args):
        work_stop.request()
        return "resultado"
    chat._execute_tool = run
    try:
        asyncio.run(chat._chat_gemini("buscá x"))
        assert clock.slept < 3
    finally:
        work_stop.clear()


def test_the_next_turn_comes_back_to_gemini_after_the_minute(clock, monkeypatch):
    chat, asked = chat_with(monkeypatch, {"m1": [RuntimeError(MINUTE), Part("Volví.")]})
    asyncio.run(chat._chat_gemini("hola"))
    clock.now += 60
    assert asyncio.run(chat._chat_gemini("¿estás?")) == "Volví."


def test_a_question_asked_again_is_in_the_history_once(clock, monkeypatch):
    chat, _asked = chat_with(monkeypatch, {"m1": [RuntimeError(MINUTE), Part("Hola.")]})
    asyncio.run(chat._chat_gemini("hola"))
    clock.now += 60
    asyncio.run(chat._chat_gemini("hola"))
    said = [p.text for c in chat._history for p in c.parts if getattr(c, "role", "") == "user"]
    assert said == ["hola"]
