"""ERIS on Discord: images, the owner's private tools and remembering people
(odd/tasks/eris-foundations.md S11a-S11c)."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import pytest

import core.discord_bot as db

OWNER = 500
BOT = 900


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_STATE_PATH", tmp_path / "discord_state.json")
    monkeypatch.setattr(db, "_KEYS_PATH", tmp_path / "api_keys.json")
    return tmp_path


class Channel:
    def __init__(self, cid=1):
        self.id = cid
        self.sent = []

    async def send(self, text=None, **kwargs):
        self.sent.append(text)
        return NS(id=len(self.sent))

    def typing(self):
        class _T:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False
        return _T()


def _file(data=b"PNG", mime="image/png", size=None, name="foto.png"):
    async def read():
        return data
    return NS(content_type=mime, size=len(data) if size is None else size, filename=name, read=read)


def _msg(text, author=OWNER, name="Dani", dm=False, attachments=(), channel=None):
    guild = None if dm else NS(id=77, name="soul", owner_id=OWNER)
    return NS(content=text, author=NS(id=author, display_name=name, bot=False), guild=guild,
              channel=channel or Channel(), mentions=[], reference=None,
              attachments=list(attachments))


def _core(see=None):
    seen = []

    def brain_factory(key):
        def brain(text):
            seen.append((key, text))
            return "dale"
        return brain
    looked = []

    def default_see(image, mime, question):
        looked.append((image, mime, question))
        return "un gato naranja durmiendo"
    core = db.DiscordCore(owner_id=OWNER, bot_id=BOT, brain_factory=brain_factory,
                          see=see or default_see)
    return core, seen, looked


def run(coro):
    return asyncio.run(coro)


# S11a: images ----------------------------------------------------------------

def test_she_looks_at_an_image_sent_with_her_name():
    core, seen, looked = _core()
    m = _msg("eris mirá mi gato", author=42, name="Juan", attachments=[_file(b"IMG")])
    assert run(core.on_message(m)) == "answered"
    assert looked == [(b"IMG", "image/png", "eris mirá mi gato")]
    turn = seen[0][1]
    assert turn.startswith("Juan: eris mirá mi gato")
    assert "Juan mandó una imagen" in turn and "un gato naranja durmiendo" in turn
    assert m.channel.sent == ["dale"]


def test_an_image_alone_in_private_is_described():
    core, seen, looked = _core()
    m = _msg("", dm=True, attachments=[_file(mime="image/jpeg")])
    assert run(core.on_message(m)) == "answered"
    assert looked[0][1] == "image/jpeg"
    assert "un gato naranja durmiendo" in seen[0][1]


def test_an_image_nobody_sent_to_her_is_not_looked_at():
    core, seen, looked = _core()
    m = _msg("miren esto", author=42, attachments=[_file()])
    assert run(core.on_message(m)) == "quiet"
    assert looked == [] and seen == []


def test_files_that_are_not_images_or_too_big_are_skipped():
    core, seen, looked = _core()
    m = _msg("eris fijate", attachments=[
        _file(b"%PDF", mime="application/pdf", name="a.pdf"),
        _file(b"BIG", size=db._IMAGE_MAX_BYTES + 1)])
    assert run(core.on_message(m)) == "answered"
    assert looked == [] and seen[0][1] == "Dani: eris fijate"


def test_at_most_three_images_are_looked_at():
    core, seen, looked = _core()
    m = _msg("eris", attachments=[_file(bytes([i])) for i in range(5)])
    run(core.on_message(m))
    assert len(looked) == 3


def test_when_no_vision_model_answers_she_says_so_and_skips_the_brain():
    def blind(image, mime, question):
        raise RuntimeError("cuota agotada")
    core, seen, _ = _core(see=blind)
    m = _msg("eris qué ves", attachments=[_file()])
    assert run(core.on_message(m)) == "unseen"
    assert seen == []
    assert m.channel.sent and m.channel.sent[0].startswith("No pude ver la imagen")


def test_the_default_eye_is_the_telegram_vision_with_a_discord_prompt(monkeypatch):
    from core import telegram_channel
    calls = []
    monkeypatch.setattr(telegram_channel, "see_image",
                        lambda image, mime, question="", intro=None: calls.append(intro) or "x")
    assert db.see_image(b"I", "image/png", "q") == "x"
    assert "discord" in calls[0].lower()
