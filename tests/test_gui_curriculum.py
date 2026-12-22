"""gui_curriculum: graded GUI exercises (visual goal + in-VM check + tier + app + OS)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import gui_curriculum as gc  # noqa: E402

TIERS = ("facil", "medio", "dificil", "extra")
OSES = ("windows", "kali")


def test_every_exercise_is_well_formed():
    for ex in gc.EXERCISES:
        assert ex["id"] and ex["os"] in OSES and ex["tier"] in TIERS
        assert ex["app"] and ex["goal"].strip() and ex["check"].strip()
        assert isinstance(ex.get("expect", ""), str)
        assert isinstance(ex.get("setup", ""), str)
        assert isinstance(ex["max_steps"], int) and 1 <= ex["max_steps"] <= 40


def test_ids_are_unique():
    ids = [ex["id"] for ex in gc.EXERCISES]
    assert len(ids) == len(set(ids))


def test_the_goal_names_its_app():
    for ex in gc.EXERCISES:
        assert ex["app"].split()[0].lower() in ex["goal"].lower()


def test_both_oses_and_the_two_easy_tiers_are_seeded():
    pairs = {(ex["os"], ex["tier"]) for ex in gc.EXERCISES}
    for os_ in OSES:
        assert (os_, "facil") in pairs and (os_, "medio") in pairs


def test_filter_by_os_and_tier():
    wf = gc.exercises(os="windows", tier="facil")
    assert wf and all(e["os"] == "windows" and e["tier"] == "facil" for e in wf)
    assert gc.exercises(os="kali") and all(e["os"] == "kali" for e in gc.exercises(os="kali"))


def test_filter_returns_everything_without_arguments():
    assert gc.exercises() == gc.EXERCISES


def test_unknown_os_or_tier_is_rejected():
    with pytest.raises(ValueError):
        gc.exercises(os="macos")
    with pytest.raises(ValueError):
        gc.exercises(tier="imposible")


def test_get_by_id():
    first = gc.EXERCISES[0]
    assert gc.get(first["id"]) == first
    assert gc.get("no-existe") is None


def test_windows_checks_are_cmd_and_kali_checks_are_shell():
    for ex in gc.EXERCISES:
        if ex["os"] == "windows":
            assert "/" not in ex["check"].split()[0]  # no unix path as the program
        else:
            assert "\\" not in ex["check"]  # no windows backslashes in a shell check


def test_a_save_task_checks_file_content_not_just_existence():
    savers = [e for e in gc.EXERCISES if "saludo" in e["check"]]
    assert savers
    for e in savers:
        assert e["expect"]  # the saved text must be verified, not only that a file exists


def test_install_and_app_check_come_together():
    for ex in gc.EXERCISES:
        if ex.get("install"):
            assert ex.get("app_check"), f"{ex['id']} installs but has no app_check"
        if ex.get("app_check"):
            assert ex.get("install"), f"{ex['id']} has app_check but no install"


def test_the_hard_tier_is_seeded_for_both_oses():
    pairs = {(e["os"], e["tier"]) for e in gc.EXERCISES}
    for os_ in OSES:
        assert (os_, "dificil") in pairs


def test_install_exercises_verify_a_saved_file():
    for ex in gc.exercises(tier="dificil"):
        assert ex["expect"] and ex["check"]


def test_the_extra_tier_is_seeded_for_both_oses():
    pairs = {(e["os"], e["tier"]) for e in gc.EXERCISES}
    for os_ in OSES:
        assert (os_, "extra") in pairs


# ── Where did the file go? (a failed save teaches the folder) ───────────────

SAVES = {"win-medio-notepad-save": "saludo.txt", "kali-medio-mousepad-save": "saludo.txt",
         "win-dificil-libre-writer": "informe.txt", "win-dificil-libre-calc": "datos.csv",
         "kali-dificil-libre-writer": "informe.txt", "kali-dificil-libre-calc": "datos.csv",
         "win-extra-blender": "escena.blend", "kali-extra-blender": "escena.blend"}


@pytest.mark.parametrize("ex_id,name", sorted(SAVES.items()))
def test_every_save_exercise_names_its_file(ex_id, name):
    ex = gc.get(ex_id)
    assert ex["file"] == name and name in ex["check"]


def test_locate_command_prints_the_target_then_searches_per_os():
    assert gc.locate_command(gc.get("win-dificil-libre-writer")) == (
        'echo TARGET=%USERPROFILE%\\Desktop\\informe.txt & dir /s /b "%USERPROFILE%\\informe.txt" 2>nul')
    assert gc.locate_command(gc.get("kali-dificil-libre-writer")) == (
        "echo \"TARGET=$HOME/informe.txt\"; find ~ -name 'informe.txt' -not -path '*/.cache/*' 2>/dev/null | head -5")
    assert gc.locate_command(gc.get("win-facil-calc")) is None


@pytest.mark.parametrize("ex_id", sorted(SAVES))
def test_the_target_path_is_where_the_check_looks(ex_id):
    ex = gc.get(ex_id)
    target = gc.target_path(ex)
    looked = target if ex["os"] == "windows" else target.replace("$HOME/", "~/")
    assert looked in ex["check"]


def test_locate_command_refuses_an_unsafe_file_name():
    assert gc.locate_command({"os": "windows", "file": 'a" & del x'}) is None
