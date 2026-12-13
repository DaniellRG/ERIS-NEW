"""
core/skills/data/ — Datos de skills para ERIS.

Este directorio contiene datos de ejemplo y configuraciones para skills.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

SKILLS_DATA_DIR = Path(__file__).parent


def list_sample_skills() -> List[str]:
    """Lista las skills de ejemplo disponibles."""
    if not SKILLS_DATA_DIR.exists():
        return []
    return [d.name for d in SKILLS_DATA_DIR.iterdir() if d.is_dir()]


def load_sample_skill(skill_name: str) -> Optional[Dict[str, Any]]:
    """Carga una skill de ejemplo por su nombre."""
    import json

    skill_dir = SKILLS_DATA_DIR / skill_name
    if not skill_dir.is_dir():
        return None

    manifest_path = skill_dir / "SKILL.md"
    if manifest_path.exists():
        return {
            "skill_id": skill_name,
            "name": skill_name,
            "path": str(skill_dir),
            "manifest_path": str(manifest_path),
        }
    return None


__all__ = ["SKILLS_DATA_DIR", "list_sample_skills", "load_sample_skill"]
