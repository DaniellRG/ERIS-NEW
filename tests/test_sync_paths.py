"""Only code travels between the owner's PCs (odd/tasks/eris-sync-update.md, S4).

`.gitignore` is the one rule for what belongs to each PC: memory, ERIS's own
data and notes, her learning notes and own tools, and the config she rewrites.
Skills under skills/user_created are product content and travel. Every
upload (the ERIS button, the owner, an AI with plain git) respects it, and an
update never brings those files. Reads git only; skipped outside a checkout.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or not (ROOT / ".git").exists(), reason="needs a git checkout")


def _git(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8")


def _ignored(path: str) -> bool:
    # --no-index: judge the rule itself, even for a file that is still tracked.
    return _git("check-ignore", "-q", "--no-index", path).returncode == 0


PER_PC = [
    "memory/self_care_apuntes.md",
    "memory/sub_agent_plans/plan_1.json",
    "memory/instincts/global.yaml",
    "data/agent_traces/trace_1.json",
    "data/daily_reports/2026-12-21.md",
    "data/self_defense_log.jsonl",
    "data/training/xp_log.json",
    "data/knowledge/eris_inventario_vivo.md",
    "data/knowledge/learning_engine/estudio.md",
    "data/knowledge/crack/john.pot",
    "data/knowledge/crack/root.hash",
    "data/knowledge/auditoria_disco.md",
    "data/knowledge/auditoria_completa_2026-10-15.md",
    "data/knowledge/materia_bd_1.md",
    "data/knowledge/mapa_de_la_casa.md",
    "data/knowledge/pentest_hallazgos.md",
    "data/knowledge/pentest_capture_vsftpd_backdoor.pcapng",
    "data/knowledge/LIBRO_CONOCIMIENTO_MAESTRO.md",
    "vault/Ciberseguridad/Escalada-aprender.md",
    "data/training/screenshots/step_1.png",
    "skills/evolution_learning/x_SKILL.md",
    "skills/skills_index.json",
    "config/api_keys.json",
    "config/eris_style.json",
    "config/eris_state.json",
    "config/voice_profile.json",
    "core/sub_agent_registry.json",
    "actions/custom_registry.json",
    "actions/data/memory_rag.json",
    "actions/data/task_scheduler.json",
    "actions/data/generated_scripts/0153f3cb_python.py",
    "actions/custom_tools.json",
]

SHARED = [
    "main.py",
    "core/local_vision.py",
    "memory/config_manager.py",
    "memory/memory_manager.py",
    "data/knowledge/README.md",
    "data/skills/code-review.md",
    "skills/builtin/tdd/SKILL.md",
    "skills/user_created/review/SKILL.md",
    "data/training/curriculum.json",
    "skills/skill_registry.py",
    "config/standing_permissions.json",
    "core/agent_registry.json",
    "actions/data/reference_pages/sierra_mar.html",
    "actions/data/templates/test.json",
    "config/tool_risk.json",
    "config/zone_policy.json",
    "requirements.txt",
    "requirements-linux.txt",
    ".gitignore",
]


@pytest.mark.parametrize("path", PER_PC)
def test_per_pc_files_never_travel(path):
    assert _ignored(path), f"{path} would be uploaded to the other PC"


@pytest.mark.parametrize("path", SHARED)
def test_code_and_shared_policy_travel(path):
    assert not _ignored(path), f"{path} would stop reaching the other PC"


def test_nothing_ignored_is_still_tracked():
    """A tracked file under an ignore rule would still be uploaded and pulled."""
    out = _git("ls-files", "-ci", "--exclude-standard").stdout.split("\n")
    tracked_ignored = [p for p in out if p]
    assert tracked_ignored == [], f"{len(tracked_ignored)} ignored files are still tracked, e.g. {tracked_ignored[:5]}"


def test_ci_seed_prepares_a_fresh_clone(tmp_path, monkeypatch):
    """A fresh clone has none of the per-PC folders; ci_seed creates the ones
    modules make when imported (tests may not create them in real folders)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("ci_seed", ROOT / "scripts" / "ci_seed.py")
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    monkeypatch.setattr(seed, "BASE", tmp_path)
    assert seed.main() == 0
    for rel in ("data/screenshots", "data/backups", "data/workflows", "data/tasks",
                "memory/htn_plans", "skills/synced"):
        assert (tmp_path / rel).is_dir(), rel
    assert (tmp_path / "memory" / "long_term.json").is_file()
    assert seed.main() == 0  # a second run changes nothing
