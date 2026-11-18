"""
core/evals/datasets.py — Carga y gestión de datasets de evaluación.

Permite definir conjuntos de casos de evaluación (EvalCase) desde listas,
archivos JSON o JSONL, y filtrarlos por tags.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from core.evals.types import EvalCase


class Dataset:
    """Colección de casos de evaluación."""

    def __init__(self, name: str, cases: list[EvalCase]) -> None:
        self.name = name
        self.cases = cases

    def __len__(self) -> int:
        return len(self.cases)

    def filter_by_tag(self, tag: str) -> "Dataset":
        """Devuelve un nuevo dataset con solo los casos que tienen el tag."""
        filtered = [c for c in self.cases if tag in c.tags]
        return Dataset(f"{self.name} [{tag}]", filtered)

    def filter_by_ids(self, case_ids: list[str]) -> "Dataset":
        """Devuelve un nuevo dataset con solo los casos cuyos IDs están en la lista."""
        id_set = set(case_ids)
        filtered = [c for c in self.cases if c.case_id in id_set]
        return Dataset(f"{self.name} [subset]", filtered)

    def to_list(self) -> list[EvalCase]:
        return list(self.cases)


class EvalDataset:
    """
    Carga datasets desde archivos JSON o JSONL.

    Formato JSON:
        [
            {"case_id": "c1", "input": "...", "expected": "...", "tags": ["math"]},
            ...
        ]

    Formato JSONL (una línea por caso):
        {"case_id": "c1", "input": "...", "expected": "..."}
        {"case_id": "c2", "input": "...", "expected": "..."}
    """

    @staticmethod
    def load_json(path: str) -> Dataset:
        p = Path(path)
        data = json.loads(p.read_text(encoding="utf-8"))
        cases = [
            EvalCase(
                case_id=item.get("case_id", f"case_{i}"),
                input=item["input"],
                expected=item["expected"],
                metadata=item.get("metadata", {}),
                tags=item.get("tags", []),
            )
            for i, item in enumerate(data)
        ]
        return Dataset(p.stem, cases)

    @staticmethod
    def load_jsonl(path: str) -> Dataset:
        p = Path(path)
        cases: list[EvalCase] = []
        with p.open(encoding="utf-8") as f:
            for i, line in enumerate(f):
                line = line.strip()
                if not line:
                    continue
                item = json.loads(line)
                cases.append(
                    EvalCase(
                        case_id=item.get("case_id", f"case_{i}"),
                        input=item["input"],
                        expected=item["expected"],
                        metadata=item.get("metadata", {}),
                        tags=item.get("tags", []),
                    )
                )
        return Dataset(p.stem, cases)


__all__ = ["Dataset", "EvalDataset"]
