"""She reacts while the owner plays: no real screen, game, request or voice."""
import json

import numpy as np
import pytest
from PIL import Image

from core import game_buddy as gb


def _shot(level=90):
    """A picture with some detail, as bright as `level`."""
    flat = np.full((90, 160), level, dtype=np.uint8)
    flat[::3] = min(255, level + 30)
    return Image.fromarray(flat).convert("RGB")


class Game:
    """A made-up game, clock and model."""

    def __init__(self, monkeypatch, tmp_path):
        self.t, self.program, self.level = 1000.0, "007FirstLight.exe", 90
        self.answers, self.asked, self.said = [], [], []
        self.config = {"game_reactions_enabled": True}
        self.took = 0.0
        monkeypatch.setattr(gb, "STATE", tmp_path / "game_buddy.json")
        monkeypatch.setattr(gb, "SUPPORTED", True)        # the tests run on Linux too
        monkeypatch.setattr(gb, "_config", lambda: self.config)
        monkeypatch.setattr(gb, "_quiet", lambda: False)
        monkeypatch.setattr(gb, "_day", lambda: self.day)
        monkeypatch.setattr(gb, "_teller", self.said.append)
        monkeypatch.setattr(gb, "_playing", None)
        self.day = "2026-12-28"
        self.buddy = gb.Buddy(detect=lambda: self.program, grab=lambda: _shot(self.level), ask=self.ask, clock=lambda: self.t)

    def ask(self, prompt, pictures):
        self.asked.append((prompt, len(pictures)))
        self.t += self.took
        answer = self.answers.pop(0) if self.answers else {"juego": True, "decir": ""}
        return answer if answer is None or isinstance(answer, str) else json.dumps(answer)

    def play(self, seconds):
        end = self.t + seconds
        while self.t < end:
            self.buddy.tick()
            self.t += gb.LOOK_S

    def cut(self):
        """The picture changes whole: a death, a new scene."""
        self.level = 200 if self.level < 150 else 20
        self.play(2 * gb.LOOK_S)


@pytest.fixture
def game(monkeypatch, tmp_path):
    return Game(monkeypatch, tmp_path)


def _says(text):
    return {"juego": True, "decir": text}


def test_she_says_one_line_when_the_picture_changes_whole(game):
    game.answers = [_says("¡Uy, ese salto casi te cuesta la vida!")]
    game.play(gb.FIRST_S)
    assert not game.asked and not game.said
    game.cut()
    assert game.said == ["¡Uy, ese salto casi te cuesta la vida!"]
    prompt, pictures = game.asked[0]
    assert pictures == 2 and "007FirstLight" in prompt


def test_a_calm_game_is_looked_at_too_but_later(game):
    game.play(gb.FIRST_S + gb.CALM_S - 2 * gb.LOOK_S)
    assert not game.asked
    game.play(4 * gb.LOOK_S)
    assert len(game.asked) == 1


def test_nothing_is_looked_at_until_he_asks_or_without_a_game(game):
    game.config = {}
    game.play(gb.FIRST_S)
    game.cut()
    game.config, game.program = {"game_reactions_enabled": True}, None
    game.play(gb.FIRST_S)
    game.cut()
    assert not game.asked


def test_one_request_every_five_minutes_and_twelve_a_day(game):
    game.answers = [_says(f"línea {n} sobre algo distinto {'abcdefghijklmnopq'[n] * 5}") for n in range(17)]
    game.play(gb.FIRST_S)
    game.cut()
    game.cut()
    assert len(game.asked) == 1
    for _ in range(15):
        game.play(gb.GAP_S)
        game.cut()
    assert len(game.asked) == gb.MOST_A_DAY == 12
    again = gb.Buddy(detect=lambda: game.program, grab=lambda: _shot(game.level), ask=game.ask, clock=lambda: game.t)
    game.buddy = again                       # she was started again: the day goes on
    game.play(gb.FIRST_S)
    game.cut()
    assert len(game.asked) == 12
    game.day = "2026-12-29"
    game.play(gb.GAP_S)
    game.cut()
    assert len(game.asked) == 13


def test_silence_is_an_answer(game):
    game.answers = [{"juego": True, "decir": ""}, "no sé", _says("[MUSICA: algo]"), _says("mirá https://x.y")]
    game.play(gb.FIRST_S)
    for _ in range(4):
        game.cut()
        game.play(gb.GAP_S)
    assert len(game.asked) == 4 and game.said == []


def test_she_does_not_repeat_herself(game):
    game.answers = [_says("Ese guardia te vio desde lejos"), _says("¡Ese guardia te vio desde muy lejos!"), _says("Lindo auto")]
    game.play(gb.FIRST_S)
    for _ in range(3):
        game.cut()
        game.play(gb.GAP_S)
    assert game.said == ["Ese guardia te vio desde lejos", "Lindo auto"]
    assert "Ese guardia te vio desde lejos" in game.asked[1][0]


def test_a_program_that_is_not_a_game_is_left_alone(game):
    game.program = "POWERPNT.exe"
    game.answers = [{"juego": False, "decir": "linda diapositiva"}] * 4
    game.play(gb.FIRST_S)
    for _ in range(4):
        game.cut()
        game.play(gb.GAP_S)
    assert len(game.asked) == 2 and game.said == []


def test_a_menu_taken_for_another_program_does_not_end_the_game(game):
    """A real light model said so of the main menu of a game."""
    game.answers = [{"juego": False, "decir": ""}, _says("¡Qué salto!"), {"juego": False, "decir": ""}, _says("Lindo auto")]
    game.play(gb.FIRST_S)
    for _ in range(4):
        game.cut()
        game.play(gb.GAP_S)
    assert game.said == ["¡Qué salto!", "Lindo auto"]


def test_a_late_line_or_one_for_a_closed_game_is_dropped(game):
    game.answers, game.took = [_says("¡Qué golpe!")], gb.TOO_LATE_S + 1
    game.play(gb.FIRST_S)
    game.cut()
    assert len(game.asked) == 1 and game.said == []


def test_no_model_answered_is_no_look_of_the_day(game):
    game.answers = [None]
    game.play(gb.FIRST_S)
    game.cut()
    assert len(game.asked) == 1 and gb.left_today() == gb.MOST_A_DAY


def test_a_black_picture_is_told_once_and_never_sent(game, monkeypatch):
    game.buddy._grab = lambda: Image.new("RGB", (160, 90))
    game.play(gb.FIRST_S + 3 * gb.CALM_S)
    assert not game.asked
    assert len(game.said) == 1 and "sin bordes" in game.said[0]


def test_a_focus_round_is_quiet(game, monkeypatch):
    monkeypatch.setattr(gb, "_quiet", lambda: True)
    game.play(gb.FIRST_S)
    game.cut()
    assert not game.asked


def test_a_failure_never_ends_the_watch(game):
    def broken():
        raise OSError("screen grab failed")
    good, game.buddy._grab = game.buddy._grab, broken
    game.play(30)
    game.buddy._grab = good
    game.answers = [_says("Volviste")]
    game.play(gb.FIRST_S)
    game.cut()
    assert game.said == ["Volviste"]


def test_her_chats_know_the_game_and_what_she_said(game):
    assert gb.note() == ""
    game.answers = [_says("¡Qué salto!")]
    game.play(gb.FIRST_S)
    game.cut()
    note = gb.note()
    assert note.startswith("[JUGANDO]") and "007FirstLight" in note and "¡Qué salto!" in note
    game.program = None
    game.play(gb.LOOK_S)
    assert gb.note() == ""


def test_nothing_of_the_game_is_written(game):
    game.answers = [_says("¡Qué salto!")]
    game.play(gb.FIRST_S)
    game.cut()
    assert json.loads(gb.STATE.read_text(encoding="utf-8")) == {"day": "2026-12-28", "looks": 1}


# ── the request ──

def test_the_light_models_are_asked_first_and_never_the_one_of_this_pc(monkeypatch):
    from core import model_router
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "get_gemini_key", lambda: "k")
    seen = {}

    class Reply:
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '{"juego": true, "decir": "hola"}'}]}}]}

    def post(models, payload, key, timeout):
        seen.update(models=list(models), payload=payload, timeout=timeout)
        return Reply(), models[0], None
    monkeypatch.setattr(model_router, "post_vision", post)
    assert json.loads(gb.ask_vision("mirá", ["aGk="]))["decir"] == "hola"
    assert "lite" in seen["models"][0] and seen["timeout"] <= gb.TOO_LATE_S
    parts = seen["payload"]["contents"][0]["parts"]
    assert parts[0]["text"] == "mirá" and parts[1]["inline_data"]["data"] == "aGk="


def test_without_a_key_or_an_answer_there_is_no_line(monkeypatch):
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "get_gemini_key", lambda: "")
    assert gb.ask_vision("mirá", []) is None


# ── turning it on and off ──

@pytest.fixture
def saved(monkeypatch, tmp_path):
    import memory.config_manager as cm
    config = {"other": 1}
    monkeypatch.setattr(cm, "load_api_keys", lambda: dict(config))
    monkeypatch.setattr(cm, "save_api_keys", lambda new: (config.clear(), config.update(new)))
    monkeypatch.setattr(gb, "_config", lambda: config)
    monkeypatch.setattr(gb, "STATE", tmp_path / "s.json")
    monkeypatch.setattr(gb, "_playing", None)
    monkeypatch.setattr(gb, "SUPPORTED", True)
    return config


def test_he_turns_it_on_knowing_what_it_sends_and_off(saved):
    from core.tool_wrappers import live_reactions
    on = live_reactions({"action": "toggle"})
    assert saved == {"other": 1, "game_reactions_enabled": True}
    assert "Google" in on and "12" in on
    assert "prendid" in live_reactions({"action": "status"})
    for off in (False, "false"):
        saved["game_reactions_enabled"] = True
        live_reactions({"action": "toggle", "enable": off})
        assert saved["game_reactions_enabled"] is False
    assert "apagad" in live_reactions({"action": "status"})


def test_where_it_cannot_work_she_says_so(saved, monkeypatch):
    monkeypatch.setattr(gb, "SUPPORTED", False)
    assert "Windows" in gb.turn(True) and "game_reactions_enabled" not in saved


def test_react_shows_his_text_over_the_screen(monkeypatch):
    from core.tool_wrappers import live_reactions
    from gui.widgets import game_bubble
    shown = []
    monkeypatch.setattr(game_bubble, "show", lambda text, seconds=0: shown.append(text) or True)
    assert "jaja" in live_reactions({"action": "react", "text": "jaja"}) and shown == ["jaja"]
    assert live_reactions({"action": "react"}).startswith("Error") and len(shown) == 1
    monkeypatch.setattr(game_bubble, "show", lambda text, seconds=0: False)
    assert live_reactions({"action": "react", "text": "jaja"}).startswith("No se pudo")


# ── how a line reaches him ──

def test_the_line_is_shown_and_said_unless_she_is_muted_or_busy(monkeypatch):
    from gui.widgets import game_bubble
    shown, aloud = [], []
    monkeypatch.setattr(game_bubble, "show", lambda text, seconds=0: shown.append(text) or True)

    class Ui:
        muted = False
        log = []

        def write_log(self, text):
            self.log.append(text)

    class Host:
        ui = Ui()
        _turn_busy = _is_speaking = False
        _announce = staticmethod(aloud.append)
    host = Host()
    tell = gb.teller(host)
    tell("uno")
    host.ui.muted = True
    tell("dos")
    host.ui.muted, host._turn_busy = False, True
    tell("tres")
    assert shown == ["uno", "dos", "tres"] and aloud == ["uno"]
    assert host.ui.log == ["[JUEGO] uno", "[JUEGO] dos", "[JUEGO] tres"]
