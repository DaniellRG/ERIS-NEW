"""The skills cache must not hide skills added after it was built."""
import os
import time

import pytest

from core import skill_recommender as sr


def _skill(root, kind, name, description):
    d = root / kind / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\nBody.\n", encoding="utf-8"
    )
    return d / "SKILL.md"


@pytest.fixture
def skills_root(tmp_path, monkeypatch):
    root = tmp_path / "skills"
    monkeypatch.setattr(sr, "_SKILLS_DIR", root)
    monkeypatch.setattr(sr, "_CACHE_FILE", tmp_path / "data" / "skills_cache.json")
    return root


def _names(query):
    return [r["name"] for r in sr.recommend_skills(query, top_n=10)]


def test_skill_added_after_cache_is_recommended(skills_root):
    _skill(skills_root, "builtin", "debugging", "Debug failing code")
    assert _names("debugging failing code") == ["debugging"]
    assert sr._CACHE_FILE.exists()

    new = _skill(skills_root, "builtin", "shipping", "Ship a release to production")
    later = time.time() + 5
    os.utime(new, (later, later))

    assert "shipping" in _names("ship release production")


def test_unchanged_skills_reuse_the_cache(skills_root, monkeypatch):
    _skill(skills_root, "user_created", "debugging", "Debug failing code")
    assert _names("debugging failing code") == ["debugging"]

    calls = []
    real = sr._parse_skill_frontmatter
    monkeypatch.setattr(sr, "_parse_skill_frontmatter", lambda f: calls.append(f) or real(f))

    assert _names("debugging failing code") == ["debugging"]
    assert calls == []


@pytest.mark.parametrize("query, expected", [
    ("Tengo una idea para una app, ayudame a refinarla", "idea-refine"),
    ("planificar las tareas de esta funcionalidad", "planning-and-task-breakdown"),
    ("preparar el lanzamiento a producción", "shipping-and-launch"),
    ("break this feature into tasks", "planning-and-task-breakdown"),
])
def test_agent_skills_are_recommended_at_agent_loop_threshold(tmp_path, monkeypatch, query, expected):
    monkeypatch.setattr(sr, "_CACHE_FILE", tmp_path / "skills_cache.json")
    names = [r["name"] for r in sr.recommend_skills(query, top_n=2, min_score=5)]
    assert expected in names


def test_refresh_cache_still_rebuilds(skills_root):
    _skill(skills_root, "builtin", "debugging", "Debug failing code")
    _names("debugging")
    assert sr.refresh_cache() == "Cache de skills recargado."
    assert sr._CACHE_FILE.exists()
