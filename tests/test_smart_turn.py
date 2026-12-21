"""End-of-turn model wrapper (eris-foundations S5)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import smart_turn  # noqa: E402


def test_short_audio_is_padded_with_zeros_at_the_start():
    audio = np.ones(16000, dtype=np.float32)
    window = smart_turn.fit_window(audio)
    assert window.size == smart_turn.N_SAMPLES
    assert window[0] == 0 and window[-1] == 1


def test_long_audio_keeps_its_last_eight_seconds():
    audio = np.arange(16000 * 10, dtype=np.float32)
    window = smart_turn.fit_window(audio)
    assert window.size == smart_turn.N_SAMPLES
    assert window[-1] == audio[-1] and window[0] == audio[-smart_turn.N_SAMPLES]


def test_features_have_whisper_shape():
    t = np.arange(16000 * 2) / 16000
    feats = smart_turn.log_mel(np.sin(2 * np.pi * 220 * t).astype(np.float32))
    assert feats.shape == (80, 800) and feats.dtype == np.float32
    assert np.isfinite(feats).all()


class _Session:
    def __init__(self, prob):
        self.prob, self.inputs = prob, []

    def run(self, _outputs, feeds):
        self.inputs.append(feeds["input_features"].shape)
        return [np.array([[self.prob]], dtype=np.float32)]


def _model(prob, threshold=0.5):
    model = smart_turn.SmartTurn(threshold=threshold)
    model._session = _Session(prob)
    return model


def _pcm(seconds=1.0):
    return (np.zeros(int(16000 * seconds)) + 100).astype(np.int16).tobytes()


def test_probability_above_threshold_is_a_finished_turn():
    model = _model(0.9)
    assert model.is_complete(_pcm()) is True
    assert model._session.inputs == [(1, 80, 800)]


def test_probability_below_threshold_is_an_unfinished_turn():
    assert _model(0.2).is_complete(_pcm()) is False
    assert _model(0.6, threshold=0.7).is_complete(_pcm()) is False


def test_missing_model_cannot_judge(monkeypatch, tmp_path):
    monkeypatch.setattr(smart_turn, "MODEL_DIR", tmp_path)
    model = smart_turn.SmartTurn()
    monkeypatch.setattr(smart_turn, "model_path", lambda download=True: None)
    assert model.warm_up() is False
    assert model.is_complete(_pcm()) is None


def test_model_error_cannot_judge():
    model = _model(0.9)

    def boom(*_a, **_k):
        raise RuntimeError("bad")
    model._session.run = boom
    assert model.is_complete(_pcm()) is None


def test_config_turns_it_off_and_sets_the_threshold():
    assert smart_turn.from_config({"cascade_turn_model": False}) is None
    assert smart_turn.from_config({}).threshold == 0.5
    assert smart_turn.from_config({"cascade_turn_threshold": 0.7}).threshold == 0.7
    assert smart_turn.from_config({"cascade_turn_threshold": "x"}).threshold == 0.5


def test_model_lives_in_the_gitignored_models_folder():
    assert smart_turn.MODEL_DIR.parts[-3:] == ("data", "models", "smart_turn")
