"""
core/skills/overlay.py — Sistema de superposición de skills para ERIS.

Permite superponer configuraciones de skills, donde una skill puede
extendir o modificar la configuración de otra.

Uso típico:
    from core.skills.overlay import OverlayManager
    overlay = OverlayManager()
    overlay.add_overlay("skill_a", "skill_b", priority=10)
    merged = overlay.merge("skill_a")
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class OverlayRule:
    """Una regla de superposición de skills."""

    base_skill: str
    overlay_skill: str
    priority: int = 0
    merge_strategy: str = "merge"  # "merge", "replace", "skip"


class OverlayManager:
    """Gestiona superposiciones de skills."""

    def __init__(self) -> None:
        self._overlays: List[OverlayRule] = []
        self._by_base: Dict[str, List[OverlayRule]] = {}

    def add_overlay(
        self,
        base_skill: str,
        overlay_skill: str,
        priority: int = 0,
        merge_strategy: str = "merge",
    ) -> None:
        """Agrega una regla de superposición."""
        rule = OverlayRule(
            base_skill=base_skill,
            overlay_skill=overlay_skill,
            priority=priority,
            merge_strategy=merge_strategy,
        )
        self._overlays.append(rule)
        self._by_base.setdefault(base_skill, []).append(rule)

    def get_overlays(self, base_skill: str) -> List[OverlayRule]:
        """Devuelve todas las superposiciones para una skill base."""
        return self._by_base.get(base_skill, [])

    def merge_config(
        self,
        base_config: Dict[str, Any],
        overlay_configs: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Combina configuraciones usando las reglas de superposición."""
        result = dict(base_config)

        for overlay_config in overlay_configs:
            for key, value in overlay_config.items():
                if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                    # Merge profundo para diccionarios
                    result[key] = {**result[key], **value}
                else:
                    result[key] = value

        return result

    def resolve_overlays(self, base_skill: str) -> List[str]:
        """Resuelve todas las superposiciones para una skill base."""
        overlays = self.get_overlays(base_skill)
        # Ordenar por prioridad descendente
        overlays.sort(key=lambda r: r.priority, reverse=True)
        return [o.overlay_skill for o in overlays]

    def remove_overlay(self, base_skill: str, overlay_skill: str) -> bool:
        """Elimina una regla de superposición."""
        overlays = self._by_base.get(base_skill, [])
        for i, rule in enumerate(overlays):
            if rule.overlay_skill == overlay_skill:
                del overlays[i]
                return True
        return False


__all__ = ["OverlayManager", "OverlayRule"]
