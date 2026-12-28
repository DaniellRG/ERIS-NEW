"""«Voz de ElevenLabs» in Settings: paste the key, connect, hear it, keep it (eris-elevenlabs-voice S2, S3, S9)."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit

from core import eleven_voice as ev
from core import voice_clone_client as vc

KEY = "sk_" + "5a6b" * 10  # made up
HERS = ev.Voice("Voz0Eris0Prueba00001", "Eris", True)
OTHER = ev.Voice("Voz0Noche0Prueba0002", "Noche", True)
THEIRS = ev.Voice("Voz0Aria0Prueba00003", "Aria", False)


@pytest.fixture(scope="module")
def app():
    import ui  # noqa: F401  (imports QtWebEngine, which must precede QApplication)
    return QApplication.instance() or QApplication([])


@pytest.fixture
def service(monkeypatch):
    """ElevenLabs as the test says; every question is kept."""
    from gui.widgets import eleven_panel
    state = {"voices": [HERS, OTHER, THEIRS], "asked": [], "tried": [], "played": []}

    def voices(key):
        state["asked"].append(key)
        if isinstance(state["voices"], Exception):
            raise state["voices"]
        return state["voices"]

    def credits(key):
        if isinstance(state.get("credits"), Exception):
            raise state["credits"]
        return ev.Credits(880, 10000, 0)

    def sample(text, account):
        state["tried"].append((text, account))
        if isinstance(state.get("sample"), Exception):
            raise state["sample"]
        return b"\x01\x00" * 500

    monkeypatch.setattr(ev, "voices", voices)
    monkeypatch.setattr(ev, "credits", credits)
    monkeypatch.setattr(ev, "sample", sample)
    monkeypatch.setattr(vc, "play_sample", state["played"].append)
    monkeypatch.setattr(eleven_panel, "_aside", lambda fn: fn())
    return state


@pytest.fixture
def settings(app, monkeypatch, tmp_path, service):
    """The Settings window over a settings file of this test; what it changes in Windows is faked."""
    from core import eris_autostart, logging_setup, ollama_autostart
    from gui.widgets.settings import SettingsDialog
    path = tmp_path / "api_keys.json"
    path.write_text(json.dumps({"tts_backend": "qwen_clone", "gemini_api_key": "g", "discord_bot_token": "kept"}),
                    encoding="utf-8")
    monkeypatch.setattr(logging_setup, "API_CONFIG_PATH", path)
    monkeypatch.setattr(ollama_autostart, "apply_autostart", lambda on: None)
    monkeypatch.setattr(eris_autostart, "apply", lambda on: None)
    opened = []

    def open_it(**saved):
        if saved:
            path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), **saved}), encoding="utf-8")
        opened.append(SettingsDialog())
        return opened[-1]

    open_it.kept = lambda: json.loads(path.read_text(encoding="utf-8"))
    yield open_it
    for dialog in opened:
        dialog.deleteLater()
    app.processEvents()


def words(dialog):
    return dialog._eleven._status.text()


def test_opening_settings_asks_nothing(settings, service):
    dialog = settings(elevenlabs_api_key=KEY, elevenlabs_voice_id=HERS.id, elevenlabs_voice_name="Eris")
    assert service["asked"] == [] and service["tried"] == []
    assert dialog._eleven._voice.currentText() == "Eris"
    assert dialog._eleven._key.echoMode() == QLineEdit.EchoMode.Password


def test_connecting_finds_the_voice_named_like_her(settings, service):
    dialog = settings()
    dialog._eleven._key.setText(f"  {KEY}\n")
    dialog._eleven._connect_btn.click()
    assert service["asked"] == [KEY]
    assert dialog._eleven._voice.currentData() == HERS.id
    assert dialog._tts.currentText() == "elevenlabs"
    assert "«Eris»" in words(dialog) and "9.120 de 10.000" in words(dialog)
    assert dialog._status_bar.text() == "Conectada: encontré la voz «Eris»."  # the line below is short
    assert dialog._eleven._connect_btn.isEnabled()
    listed = [dialog._eleven._voice.itemText(i) for i in range(dialog._eleven._voice.count())]
    assert listed == ["Eris", "Noche", "Aria (de ElevenLabs)"]


def test_saving_keeps_the_account_and_everything_else(settings, service):
    dialog = settings()
    told = []
    dialog.saved.connect(told.append)
    dialog._eleven._key.setText(KEY)
    dialog._eleven._connect_btn.click()
    dialog._eleven._quality.setCurrentIndex(dialog._eleven._quality.findData(ev.BEST))
    dialog._save_btn.click()
    kept = settings.kept()
    assert (kept["tts_backend"], kept["elevenlabs_api_key"], kept["elevenlabs_voice_id"],
            kept["elevenlabs_voice_name"], kept["elevenlabs_model"]) == ("elevenlabs", KEY, HERS.id, "Eris", ev.BEST)
    assert kept["discord_bot_token"] == "kept" and kept["gemini_api_key"] == "g"
    assert told and told[0]["tts_backend"] == "elevenlabs"
    assert service["asked"] == [KEY]  # connected once


def test_a_key_pasted_and_saved_without_connecting_is_connected_first(settings, service):
    dialog = settings()
    dialog._eleven._key.setText(KEY)
    dialog._save_btn.click()
    kept = settings.kept()
    assert kept["elevenlabs_voice_id"] == HERS.id and kept["tts_backend"] == "elevenlabs"


def test_a_key_that_does_not_work_says_why_and_her_voice_stays(settings, service, capsys):
    service["voices"] = ev.Unavailable("key", "401 invalid_api_key")
    dialog = settings()
    dialog._eleven._key.setText(KEY)
    dialog._save_btn.click()
    assert "no reconoce la clave" in words(dialog) and "no reconoce la clave" in dialog._status_bar.text()
    assert "elevenlabs_api_key" not in settings.kept()  # not saved yet: he can correct it
    dialog._save_btn.click()  # he wants to save the rest anyway
    kept = settings.kept()
    assert kept["tts_backend"] == "qwen_clone" and kept["elevenlabs_voice_id"] == ""
    assert len(service["asked"]) == 1
    everything = capsys.readouterr().out + "".join(label.text() for label in dialog.findChildren(QLabel))
    assert KEY not in everything


def test_saving_while_it_connects_waits_for_the_voice(settings, service, monkeypatch):
    from gui.widgets import eleven_panel
    waiting = []
    monkeypatch.setattr(eleven_panel, "_aside", waiting.append)
    dialog = settings()
    dialog._eleven._key.setText(KEY)
    dialog._eleven._connect_btn.click()
    dialog._save_btn.click()
    assert "elevenlabs_api_key" not in settings.kept()
    for job in waiting:
        job()
    kept = settings.kept()
    assert (kept["elevenlabs_voice_id"], kept["tts_backend"]) == (HERS.id, "elevenlabs")


def test_several_voices_and_none_named_like_her(settings, service):
    service["voices"] = [OTHER, HERS._replace(name="Luna"), THEIRS]
    dialog = settings()
    dialog._eleven._key.setText(KEY)
    dialog._save_btn.click()
    assert "elegí" in words(dialog).lower() and "elevenlabs_api_key" not in settings.kept()
    assert dialog._tts.currentText() == "qwen_clone"
    assert dialog._current_section == 1  # where the list is
    combo = dialog._eleven._voice
    combo.setCurrentIndex(combo.findText("Luna"))
    combo.activated.emit(combo.currentIndex())
    assert dialog._tts.currentText() == "elevenlabs"
    dialog._save_btn.click()
    assert settings.kept()["elevenlabs_voice_name"] == "Luna"


def test_the_only_voice_he_made_is_hers_whatever_its_name(settings, service):
    service["voices"] = [HERS._replace(name="Mi voz"), THEIRS]
    dialog = settings()
    dialog._eleven._key.setText(KEY)
    dialog._eleven._connect_btn.click()
    assert dialog._eleven._voice.currentText() == "Mi voz"


def test_connecting_again_keeps_the_voice_he_had_chosen(settings, service):
    dialog = settings(elevenlabs_api_key=KEY, elevenlabs_voice_id=OTHER.id, elevenlabs_voice_name="Noche")
    dialog._eleven._connect_btn.click()
    assert dialog._eleven._voice.currentText() == "Noche"
    dialog._eleven._key.setText(KEY + "x")
    dialog._eleven._key.textEdited.emit(KEY + "x")
    assert not dialog._eleven._voice.currentData()  # the voice of another account is not kept with this key


def test_a_key_that_hides_the_credits_connects_all_the_same(settings, service):
    service["credits"] = ev.Unavailable("credits_hidden")
    dialog = settings()
    dialog._eleven._key.setText(KEY)
    dialog._eleven._connect_btn.click()
    assert dialog._eleven._voice.currentData() == HERS.id and "Usuario" in words(dialog)


def test_an_account_without_voices(settings, service):
    service["voices"] = []
    dialog = settings()
    dialog._eleven._key.setText(KEY)
    dialog._eleven._connect_btn.click()
    assert "voces" in words(dialog) and dialog._tts.currentText() == "qwen_clone"


def test_trying_says_a_phrase_with_what_is_chosen_now(settings, service):
    dialog = settings()
    dialog._eleven._try_btn.click()
    assert service["tried"] == [] and "conect" in words(dialog).lower()
    dialog._eleven._key.setText(KEY)
    dialog._eleven._connect_btn.click()
    dialog._tts.setCurrentText("elevenlabs")
    dialog._voice_test_btn.click()  # the general button does the same
    (text, account), = service["tried"]
    assert account == ev.Account(KEY, HERS.id, ev.DEFAULT_MODEL)
    assert "eris" not in text.lower()  # the microphone would take it for a call
    assert service["played"] == [b"\x01\x00" * 500] and "suena" in words(dialog)
    service["sample"] = ev.Unavailable("credits")
    dialog._eleven._try_btn.click()
    assert "créditos" in words(dialog)


def test_a_speaker_that_fails_is_not_blamed_on_the_account(settings, service, monkeypatch):
    def broken(pcm):
        raise OSError("no driver installed")
    monkeypatch.setattr(vc, "play_sample", broken)
    dialog = settings(elevenlabs_api_key=KEY, elevenlabs_voice_id=HERS.id, elevenlabs_voice_name="Eris")
    dialog._eleven._try_btn.click()
    assert "parlante" in words(dialog) and dialog._eleven._try_btn.isEnabled()


def test_settings_tell_why_the_voice_is_not_speaking(settings, monkeypatch):
    monkeypatch.setattr(ev, "resting", lambda account=None: "credits")
    dialog = settings(tts_backend="elevenlabs", elevenlabs_api_key=KEY, elevenlabs_voice_id=HERS.id,
                      elevenlabs_voice_name="Eris")
    assert "créditos" in words(dialog)


def test_the_page_of_the_keys_says_where_this_one_goes(settings):
    dialog = settings()
    said = " ".join(label.text() for label in dialog._section_widgets[0].findChildren(QLabel))
    assert "ElevenLabs" in said and "Voz y audio" in said


# ── the voice test button (S9) ───────────────────────────────────────────────

def press_test(dialog, monkeypatch, engine):
    import threading
    monkeypatch.setattr(threading.Thread, "start", lambda self: self.run())
    dialog._tts.setCurrentText(engine)
    dialog._voice_test_btn.click()
    return dialog._status_bar.text()


def test_the_voice_test_sounds_on_windows_too(settings, service, monkeypatch):
    from core import tts_engine

    async def said(text, backend=None, voice="", **kw):
        return b"\x02\x00" * 500
    monkeypatch.setattr(tts_engine, "synthesize", said)
    dialog = settings()
    assert "suena" in press_test(dialog, monkeypatch, "edge")
    assert service["played"] == [b"\x02\x00" * 500] and dialog._voice_test_btn.isEnabled()


def test_the_cloned_voice_is_never_passed_off_as_another(settings, service, monkeypatch):
    def asleep(text, chunk_bytes=4800):
        raise vc.VoiceCloneUnavailable("voice server not started")
    monkeypatch.setattr(vc, "stream_cloned", asleep)
    assert "clonada" in press_test(settings(), monkeypatch, "qwen_clone") and service["played"] == []


@pytest.mark.parametrize("system, by_pacat", [("nt", False), ("posix", True)])
def test_a_sample_goes_out_by_the_way_her_voice_does(monkeypatch, system, by_pacat):
    import types
    runs, played = [], []
    monkeypatch.setattr(vc, "os", types.SimpleNamespace(name=system))
    monkeypatch.setattr(vc.shutil, "which", lambda name: "/usr/bin/pacat")
    monkeypatch.setattr(vc.subprocess, "run", lambda argv, **kw: runs.append((argv, kw["input"])))
    monkeypatch.setattr(vc, "_play_with_sounddevice", lambda chunks: played.append(b"".join(chunks)))
    vc.play_sample(b"\x01\x00")
    if by_pacat:
        assert runs == [(["pacat", "--rate=24000", "--format=S16LE", "--channels=1"], b"\x01\x00")] and not played
    else:
        assert played == [b"\x01\x00"] and not runs
