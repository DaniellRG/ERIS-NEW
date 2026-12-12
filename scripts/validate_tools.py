"""Validate that the tool registry and the LLM tool declarations are in sync.

Exit code 0 when every registered tool has exactly one declaration and every
declaration maps to a registered tool; 1 otherwise. Used by CI.

Usage:
    python scripts/validate_tools.py
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def validate(registry_names, declarations) -> list[str]:
    """Return a list of human-readable sync errors (empty when in sync)."""
    errors: list[str] = []
    decl_names = []
    for i, decl in enumerate(declarations):
        name = decl.get("name") if isinstance(decl, dict) else None
        if not name:
            errors.append(f"Declaration #{i} without a name")
            continue
        decl_names.append(name)

    dupes = sorted(n for n, c in Counter(decl_names).items() if c > 1)
    if dupes:
        errors.append(f"Duplicate declarations: {', '.join(dupes)}")

    reg = set(registry_names)
    dec = set(decl_names)
    for name in sorted(reg - dec):
        errors.append(f"Tool '{name}' is registered but missing from declarations")
    for name in sorted(dec - reg):
        errors.append(f"Declaration '{name}' is missing from the registry")
    return errors


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from core.tool_declarations import TOOL_DECLARATIONS
    from core.tool_registry import get_all_tool_names

    registry_names = list(get_all_tool_names())
    errors = validate(registry_names, TOOL_DECLARATIONS)
    if errors:
        print(f"FAIL: {len(errors)} tool sync error(s)")
        for err in errors:
            print(f"  - {err}")
        return 1
    print(f"OK: {len(registry_names)} tools registered == {len(TOOL_DECLARATIONS)} declarations, 0 duplicates")
    return 0


if __name__ == "__main__":
    sys.exit(main())
