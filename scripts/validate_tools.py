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


def validate_custom(core_names, registry: dict, declarations, custom_modules=()) -> tuple[list[str], list[str]]:
    """Check the tools ERIS created herself (actions/custom_registry.json and
    actions/custom_tools.json). Errors: a name that shadows a core tool, a module
    outside actions/, a registered tool without a declaration. Warnings: a
    declaration with no code behind it (no registry entry, no actions/custom/<name>.py)."""
    errors: list[str] = []
    warnings: list[str] = []
    decl_names = {d.get("name") for d in declarations if isinstance(d, dict)}
    if not isinstance(registry, dict):
        return ["actions/custom_registry.json is not an object"], warnings
    for name, entry in sorted(registry.items()):
        if not isinstance(entry, dict):
            errors.append(f"Custom tool '{name}' has a broken entry (expected module and func)")
            continue
        module = str(entry.get("module", ""))
        if name in core_names:
            errors.append(f"Custom tool '{name}' shadows a core tool")
        if not (module == "actions" or module.startswith("actions.")):
            errors.append(f"Custom tool '{name}' points outside actions/: '{module}'")
        if name not in decl_names:
            errors.append(f"Custom tool '{name}' has no declaration in custom_tools.json")
    for name in sorted(n for n in decl_names if n):
        if name not in registry and name not in custom_modules and name not in core_names:
            warnings.append(f"Custom declaration '{name}' has no code (registry or actions/custom/{name}.py)")
    return errors, warnings


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from core.tool_declarations import TOOL_DECLARATIONS
    from core.tool_registry import get_all_tool_names

    registry_names = list(get_all_tool_names())
    errors = validate(registry_names, TOOL_DECLARATIONS)

    import json
    def _load(path, default):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default
    custom_dir = ROOT / "actions" / "custom"
    custom_errors, custom_warnings = validate_custom(
        set(registry_names), _load(ROOT / "actions" / "custom_registry.json", {}),
        _load(ROOT / "actions" / "custom_tools.json", []),
        custom_modules={p.stem for p in custom_dir.glob("*.py")} if custom_dir.exists() else set())
    errors += custom_errors
    for warning in custom_warnings:
        print(f"  warning: {warning}")
    if errors:
        print(f"FAIL: {len(errors)} tool sync error(s)")
        for err in errors:
            print(f"  - {err}")
        return 1
    print(f"OK: {len(registry_names)} tools registered == {len(TOOL_DECLARATIONS)} declarations, 0 duplicates")
    return 0


if __name__ == "__main__":
    sys.exit(main())
