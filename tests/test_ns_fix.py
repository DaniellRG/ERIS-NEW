"""A NeuroSpheres node keeps its title, content and type in the saved state.

This used to be a script that added a node to ERIS's real brain every time the
suite ran; it now works on a temporary state file and vault folder.
"""

from core import neuro_spheres as ns


def test_added_node_is_stored_with_its_content(tmp_path, monkeypatch):
    monkeypatch.setattr(ns, "_STATE_FILE", tmp_path / "neuro_spheres_state.json")
    monkeypatch.setattr(ns, "_NEURO_DIR", tmp_path / "NeuroSpheres")
    monkeypatch.setattr(ns, "_cache", {"mtime": 0.0, "state": None})

    result = ns.add_node(
        sphere="aprendizaje",
        node_type="aprendizaje",
        title="Test: C# hangman",
        content="Learning C# with a hangman game: HashSet for guessed letters.",
        connections=[],
        force=5,
    )

    node = ns._load_state().get("nodes", {}).get(result.get("node_id", ""))
    assert node is not None, result
    assert node.get("title") == "Test: C# hangman"
    assert "HashSet" in node.get("content", "")
    assert node.get("type") == "aprendizaje"
