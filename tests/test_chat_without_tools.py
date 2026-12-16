"""A chat that never runs tools (Discord) sends no tool declarations."""
import core.gemini_text_chat as gtc


def test_default_chat_still_offers_tools():
    chat = gtc.GeminiTextChat()
    assert chat._offered_tools("abrí la calculadora")
    assert chat._gemini_tool_cfg("abrí la calculadora")


def test_a_chat_without_tools_offers_none():
    chat = gtc.GeminiTextChat(offer_tools=False)
    assert chat._offered_tools("abrí la calculadora") == []
    assert chat._gemini_tool_cfg("abrí la calculadora") is None


def test_the_discord_brain_asks_for_a_chat_without_tools(monkeypatch):
    import core.discord_bot as db
    made = {}

    class FakeChat:
        def __init__(self, tool_dispatcher=None, offer_tools=True):
            made["offer_tools"] = offer_tools

        def refresh_system_prompt(self, extra=""):
            pass

        async def chat(self, text):
            return "ok"

    monkeypatch.setattr(gtc, "GeminiTextChat", FakeChat)
    assert db.Brain()("hola") == "ok"
    assert made["offer_tools"] is False


def test_warming_a_brain_builds_its_chat_once(monkeypatch):
    import core.discord_bot as db
    made = []

    class FakeChat:
        def __init__(self, tool_dispatcher=None, offer_tools=True):
            made.append(self)

        def refresh_system_prompt(self, extra=""):
            pass

        async def chat(self, text):
            return "ok"

    monkeypatch.setattr(gtc, "GeminiTextChat", FakeChat)
    brain = db.Brain()
    brain.warm()
    assert len(made) == 1
    assert brain("hola") == "ok" and len(made) == 1
