#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ci_seed.py — Crea los archivos de datos mínimos que test_all.py exige y las
carpetas de cada PC que los módulos crean al importarse, que están fuera del
repo por .gitignore. Pensado para CI (clon fresco).

No sobreescribe archivos existentes.
"""
from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

_SEEDS = {
    "memory/long_term.json": {},
    "memory/episodic.json": [],
    "memory/semantic.json": {},
    "memory/neuro_spheres_state.json": {},
    "config/api_keys.json": {},
}

# Per-PC folders (.gitignore) that modules create when imported. A fresh clone
# has none of them, and the test guard refuses to create them in real folders.
_DIRS = (
    "data/screenshots",
    "data/backups",
    "data/workflows",
    "data/tasks",
    "memory/htn_plans",
    "memory/undo_backups",
    "skills/synced",
)


def main() -> int:
    created = []
    for rel, payload in _SEEDS.items():
        path = BASE / rel
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        created.append(rel)
    for rel in _DIRS:
        path = BASE / rel
        if not path.is_dir():
            path.mkdir(parents=True, exist_ok=True)
            created.append(rel + "/")

    if created:
        print(f"[ci_seed] creados: {created}")
    else:
        print("[ci_seed] nada que crear (todo existe)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
