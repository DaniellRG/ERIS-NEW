"""Owner-only listening: ERIS answers a spoken turn only when it sounds like the owner."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import speaker_gate  # noqa: E402
from core.cascade_voice import CascadeVoice  # noqa: E402

RATE = 16000


def _speech(seconds: float, sign: int) -> bytes:
    """Fake speech: a positive signal is the owner, a negative one another person."""
    return (np.full(int(RATE * seconds), 3000 * sign)).astype(np.int16).tobytes()


OWNER, OTHER = 1, -1


def _embed(audio: np.ndarray) -> np.ndarray:
    return np.array([1.0, 0.1]) if audio.mean() > 0 else np.array([0.1, 1.0])


def _gate(tmp_path, embed=_embed, **kw) -> speaker_gate.OwnerVoice:
    return speaker_gate.OwnerVoice(embed=embed, profile_path=tmp_path / "owner.json", **kw)


def _enrolled(tmp_path, **kw) -> speaker_gate.OwnerVoice:
    gate = _gate(tmp_path, **kw)
    gate.enroll([_speech(3, OWNER)] * 3)
    return gate


def test_enrolling_saves_the_owner_voice_profile(tmp_path):
    gate = _gate(tmp_path)
    result = gate.enroll([_speech(3, OWNER)] * 3)
    profile = json.loads((tmp_path / "owner.json").read_text(encoding="utf-8"))
    assert result["ok"] is True and result["samples"] == 3
    assert profile["model"] == speaker_gate.MODEL_PATH.name
    assert profile["samples"] == 3 and len(profile["embedding"]) == 2


def test_the_owner_is_recognized_and_another_voice_is_not(tmp_path):
    gate = _enrolled(tmp_path)
    assert gate.is_owner(_speech(2, OWNER)) is True
    assert gate.is_owner(_speech(2, OTHER)) is False


def test_without_a_profile_it_cannot_judge(tmp_path):
    assert _gate(tmp_path).is_owner(_speech(2, OTHER)) is None


def test_a_sound_too_short_to_judge_is_not_judged(tmp_path):
    gate = _enrolled(tmp_path)
    assert gate.is_owner(_speech(0.3, OTHER)) is None


def test_a_broken_model_never_leaves_her_deaf(tmp_path):
    gate = _enrolled(tmp_path)

    def broken(audio):
        raise RuntimeError("model failed")
    gate._embed = broken
    assert gate.is_owner(_speech(2, OTHER)) is None


def test_a_profile_made_with_another_model_is_not_used(tmp_path):
    _enrolled(tmp_path)
    path = tmp_path / "owner.json"
    profile = json.loads(path.read_text(encoding="utf-8"))
    profile["model"] = "other_model.onnx"
    path.write_text(json.dumps(profile), encoding="utf-8")
    assert _gate(tmp_path).is_owner(_speech(2, OTHER)) is None


def test_enrolling_needs_three_usable_samples_and_writes_nothing_otherwise(tmp_path):
    gate = _gate(tmp_path)
    result = gate.enroll([_speech(3, OWNER), _speech(3, OWNER), _speech(0.2, OWNER)])
    assert result["ok"] is False
    assert not (tmp_path / "owner.json").exists()


def test_the_config_can_turn_it_off_and_set_the_threshold(tmp_path):
    assert speaker_gate.from_config({"voice_owner_only": False}) is None
    gate = speaker_gate.from_config({"voice_owner_threshold": 0.7})
    assert gate is not None and gate.threshold == 0.7
    assert speaker_gate.from_config({}).threshold == speaker_gate.DEFAULT_THRESHOLD


# ── Cascade voice: another voice is ignored before Whisper runs ──

def _cascade(is_owner, **kw):
    calls = []
    voice = CascadeVoice(transcribe=lambda audio: calls.append("transcribe") or "Eris, qué hora es",
                         respond=lambda text: calls.append("respond") or "Las tres.",
                         speak=lambda text: calls.append("speak"), is_owner=is_owner, **kw)
    return voice, calls


def test_another_voice_is_ignored_and_never_transcribed(capsys):
    voice, calls = _cascade(lambda audio: False)
    assert voice.handle(_speech(2, OTHER)) is None
    assert calls == []
    assert "otra voz" in capsys.readouterr().out


@pytest.mark.parametrize("verdict", [True, None])
def test_the_owner_or_an_unjudged_voice_is_answered(verdict):
    voice, calls = _cascade(lambda audio: verdict)
    assert voice.handle(_speech(2, OWNER)) == "Las tres."
    assert calls == ["transcribe", "respond", "speak"]


def test_a_failing_voice_check_still_answers():
    def broken(audio):
        raise RuntimeError("boom")
    voice, calls = _cascade(broken)
    assert voice.handle(_speech(2, OWNER)) == "Las tres."


def test_another_voice_never_stops_her_while_she_speaks():
    interrupted = []
    voice, calls = _cascade(lambda audio: False, interrupt=lambda: interrupted.append(1))
    voice._speaking = "Las tres."
    voice._barge(_speech(2, OTHER), voice._speaking)
    assert interrupted == [] and calls == []


def test_eris_hands_the_voice_check_to_the_cascade_voice(tmp_path, monkeypatch):
    import main
    from core.runtime import cascade
    cfg = tmp_path / "api_keys.json"
    monkeypatch.setattr(cascade, "API_CONFIG_PATH", cfg)
    monkeypatch.setattr(speaker_gate, "PROFILE_PATH", tmp_path / "missing.json")
    eris = object.__new__(main.ErisLive)
    cfg.write_text(json.dumps({"voice_owner_only": False}), encoding="utf-8")
    assert eris._cascade_owner_check()(_speech(2, OTHER)) is None
    cfg.write_text(json.dumps({"voice_owner_only": True}), encoding="utf-8")
    check = eris._cascade_owner_check()
    assert isinstance(check.__self__, speaker_gate.OwnerVoice)
    src = Path(cascade.__file__).read_text(encoding="utf-8")
    assert "is_owner=is_owner" in src.split("async def _run_cascade_voice", 1)[1]
