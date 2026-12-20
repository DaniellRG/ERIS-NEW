"""Wake-word recognizer model choice and grammar (S2 of odd/tasks/eris-ui-memory.md)."""
import json

from core.wake_model import choose_wake_model, wake_grammar


def test_grammar_has_name_phrases_distractors_and_unk():
    grammar = json.loads(wake_grammar(("hola eris", "me escuchas,"), names=("eris",), distractors=("casa",)))
    assert grammar == ["eris", "hola eris", "me escuchas", "casa", "[unk]"]


def test_grammar_skips_duplicates_and_punctuation():
    grammar = json.loads(wake_grammar(("eris.", "Eris"), names=("eris",), distractors=("eris",)))
    assert grammar == ["eris", "[unk]"]


def test_default_grammar_excludes_loose_variants():
    """Variants like "aries" attract unrelated speech under a grammar (false wakes)."""
    grammar = set(json.loads(wake_grammar(("hola eris",))))
    assert "eris" in grammar and "navegador" in grammar
    assert not {"aries", "aires", "iris", "sal"} & grammar


def _dirs(tmp_path, big=True, small=True):
    if big:
        (tmp_path / "vosk_model_big").mkdir()
    if small:
        (tmp_path / "vosk_model").mkdir()
    return tmp_path


def test_default_prefers_small_model_with_grammar(tmp_path):
    path, use_grammar = choose_wake_model(_dirs(tmp_path), "")
    assert path.endswith("vosk_model") and use_grammar is True


def test_big_can_be_selected_explicitly(tmp_path):
    path, use_grammar = choose_wake_model(_dirs(tmp_path), "big")
    assert path.endswith("vosk_model_big") and use_grammar is False


def test_falls_back_to_big_when_small_missing(tmp_path):
    path, use_grammar = choose_wake_model(_dirs(tmp_path, small=False), "small")
    assert path.endswith("vosk_model_big") and use_grammar is False


def test_no_model_returns_small_path_for_download(tmp_path):
    path, use_grammar = choose_wake_model(_dirs(tmp_path, big=False, small=False), "")
    assert path.endswith("vosk_model") and use_grammar is True


def test_main_grammar_covers_all_multi_wake_phrases():
    import re
    _, multi = _main_phrases()
    grammar = set(json.loads(wake_grammar(multi)))
    for p in multi:
        cleaned = re.sub(r"\s+", " ", re.sub(r"[^a-záéíóúñü ]", " ", p.lower())).strip()
        if cleaned:
            assert cleaned in grammar


def _main_phrases():
    """Read the wake tuples without importing main (heavy GUI module).

    They moved verbatim from main.py to core/runtime/helpers.py (T4 slice 1).
    """
    import ast
    from pathlib import Path
    tree = ast.parse(Path(__file__).resolve().parent.parent.joinpath("core", "runtime", "helpers.py").read_text(encoding="utf-8-sig"))
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in ("_GATE_WAKE_PHRASES", "_GATE_WAKE_PHRASES_MULTI"):
                found[node.targets[0].id] = tuple(ast.literal_eval(node.value))
    return found["_GATE_WAKE_PHRASES"], found["_GATE_WAKE_PHRASES_MULTI"]
