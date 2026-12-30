"""The permission gate and the net of change_guard answer the same to "is this her own code"."""
import subprocess
from pathlib import Path

import pytest

from core import change_guard, own_code

REPO = Path(own_code.BASE)

HERS = ["core/gustos.py", "core/nuevo.txt", "core/prompt.txt", "core/prompts/x.md", "core/prompt_compact.txt",
        "core/agent_registry.json", "main.py", "AGENTS.md", "requirements.txt", "sitecustomize.py", ".git/hooks/pre-commit",
        ".github/workflows/x.yml", "skills/builtin/x/SKILL.md", "skills/user_created/x/run.py", "actions/custom/x.py",
        "actions/custom_tools.json", "actions/custom_registry.json", "config/tool_risk.json",
        "config/standing_permissions.json", "config/zone_policy.json", "config/setup_integrations.py",
        "memory/change_proposals.json", "memory/evolved_prompt_rules.json", "memory/memory_manager.py",
        "assets/sphere.html", "tests/test_code_sync.py", "docs/mcp_client_setup.md", ".venv/Lib/site-packages/x.py"]
NOT_HERS = ["data/x.py", "memory/notes.json", "memory/notes.tmp", "memory/self_modify_backups/a.py", "vault/a.md", "eris.log",
            "eris.log.1", "backups/x/core/a.py", "core/__pycache__/a.pyc", ".venv/Lib/site-packages/__pycache__/a.pyc",
            "core/sub_agent_registry.json", "core/sub_agent_registry.tmp", "config/api_keys.json", "config/api_keys.tmp",
            "config/vosk_model/am/final.mdl", "skills/skills_index.json", "skills/evolution_learning/a/SKILL.md",
            "actions/data/generated_scripts/a.py", "actions/data/x.json", "docs/nuevo.md", "skills/user_created/nueva/SKILL.md",
            "graphify-out/graph.json", "reports/a.md", "research_notes/a.md", "nota.txt", "mobile/eris_mobile.config.json"]


@pytest.mark.parametrize("path,hers", [(p, True) for p in HERS] + [(p, False) for p in NOT_HERS])
def test_both_say_the_same(path, hers):
    assert own_code.is_code(REPO / path) is hers
    assert change_guard.is_own_code(REPO / path) is hers


def test_they_agree_on_every_file_of_the_repository():
    out = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(REPO), "ls-files", "-z"], capture_output=True)
    files = [f for f in out.stdout.decode("utf-8").split("\0") if f]
    assert len(files) > 1000
    assert [f for f in files if own_code.is_code(REPO / f) is not change_guard.is_own_code(REPO / f)] == []
    # The product that she writes herself, and the settings of each PC, are the only tracked files that are not code.
    others = {f.split("/")[0] for f in files if not change_guard.is_own_code(REPO / f)}
    assert others <= {"data", "config", "actions", "Desktop", "Documents"}, others
