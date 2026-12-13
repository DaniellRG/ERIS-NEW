"""Overlapping skills (same topic, different source) never fill two slots."""
from __future__ import annotations

import core.skill_recommender as rec


def _skill(name, description):
    return {"name": name, "description": description, "tags": [], "source": "builtin", "path": ""}


def test_only_the_best_skill_of_a_family_is_recommended(monkeypatch):
    index = [
        _skill("code-review", "code review before merge"),
        _skill("review", "code review before merge, review the diff"),
        _skill("code-review-and-quality", "code review"),
        _skill("shipping-and-launch", "before merge checklist review"),
    ]
    monkeypatch.setattr(rec, "_load_skills_index", lambda: index)
    names = [s["name"] for s in rec.recommend_skills("code review before merge", top_n=3, min_score=1)]
    family = {"code-review", "review", "code-review-and-quality"}
    assert len([n for n in names if n in family]) == 1
    assert names[0] in family
    assert "shipping-and-launch" in names


def test_skills_outside_any_family_are_unaffected(monkeypatch):
    index = [_skill("alpha-tool", "parser grammar"), _skill("beta-tool", "parser grammar rules")]
    monkeypatch.setattr(rec, "_load_skills_index", lambda: index)
    names = [s["name"] for s in rec.recommend_skills("parser grammar", top_n=2, min_score=1)]
    assert sorted(names) == ["alpha-tool", "beta-tool"]


def test_every_family_member_is_an_indexed_skill_name(tmp_path, monkeypatch):
    # Families match the frontmatter name the recommender returns, not the folder.
    monkeypatch.setattr(rec, "_CACHE_FILE", tmp_path / "skills_cache.json")
    present = {s["name"] for s in rec._load_skills_index()}
    missing = sorted(n for n in rec.SKILL_FAMILIES if n not in present)
    assert missing == []
