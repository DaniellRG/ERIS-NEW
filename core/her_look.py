"""How her owner sees her: one look at a time, always floating on the desktop.

There is no big window. The look is one choice (Settings → Apariencia, the menus, the tray), kept
in two settings that always hold the same: ``central_visual``, and ``floating_visual`` for the code
of her body and for whoever read it before. An older file where they differ is put right at start.
"""
from __future__ import annotations

from pathlib import Path

LOOKS = {"bar": "Barra", "orb": "Orbe", "face": "Cara", "body": "Cuerpo", "vrm": "Modelo 3D"}
_KEYS = ("central_visual", "floating_visual")
_MODEL = Path(__file__).resolve().parent.parent / "assets" / "vrm" / "Eris.vrm"


def picked(cfg: dict) -> str:
    """The look in these settings. The orb was the usual value of both, so another one says more."""
    found = [cfg.get(key) for key in _KEYS]
    return next((look for look in found if look in LOOKS and look != "orb"), "orb")


def can_show(look: str) -> bool:
    if look == "body":
        from core import eris_body
        return eris_body.installed()
    return look != "vrm" or _MODEL.is_file()


def offered() -> list:
    """The looks this PC can show."""
    return [look for look in LOOKS if can_show(look)]


def of(cfg: dict) -> str:
    """What is seen with these settings: the orb when this PC does not have the chosen one."""
    look = picked(cfg)
    return look if can_show(look) else "orb"


def now() -> str:
    from core import bar_desk
    return of(bar_desk.config())


def wear(look: str) -> None:
    """Keep another look; ``MainWindow.wear_look`` also shows it."""
    if look in LOOKS:
        from core import bar_desk
        bar_desk.save(**dict.fromkeys(_KEYS, look))


def settle() -> None:
    """An older file may hold two different looks, one for the big window and one floating."""
    from core import bar_desk
    cfg = bar_desk.config()
    look = picked(cfg)
    if any(key in cfg and cfg[key] != look for key in _KEYS):
        try:
            wear(look)
        except OSError as exc:  # busy: the next start tries again
            print(f"[ERIS] Look: {exc}")
