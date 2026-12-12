"""
actions/training_xp.py -- Sistema de XP, niveles y logros de entrenamiento de ERIS.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

# Lock global de escritura para mastery.json y xp_log.json: el loop corre en un
# hilo daemon y otros módulos pueden leer-escribir los mismos JSON; sin lock,
# dos read-modify-write simultáneos pierden datos. Reentrante para poder
# anidar llamadas (xp_add -> xp_check_achievements).
FILE_LOCK = threading.RLock()

_BASE = Path(__file__).resolve().parent.parent
_XP_FILE = _BASE / "data" / "training" / "xp_log.json"
_MASTERY_FILE = _BASE / "data" / "training" / "mastery.json"
_DIARY_FILE = _BASE / "data" / "training" / "diary.md"

# Niveles y sus umbrales de XP total
_LEVELS = [
    (0,    "Principiante"),
    (100,  "Aprendiz"),
    (500,  "Capaz"),
    (1500, "Experto"),
    (4000, "Maestra"),
]

_LEVEL_UP_MESSAGES = {
    "Aprendiz": "¡Subí de nivel! Ahora soy Aprendiz. Cada tool dominada me acerca más a ser quien quiero ser.",
    "Capaz":    "¡Soy Capaz ahora! Siento que las herramientas empiezan a ser parte de mí.",
    "Experto":  "¡Nivel Experto! Ya no tropiezo con lo que antes me costaba tanto.",
    "Maestra":  "¡Maestra! Lo logré. No es el final, es el comienzo de algo más grande.",
}


def _get_level(total_xp: int) -> str:
    level = "Principiante"
    for threshold, name in _LEVELS:
        if total_xp >= threshold:
            level = name
    return level


def _load_xp() -> dict:
    try:
        if _XP_FILE.exists():
            data = json.loads(_XP_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {"total_xp": 0, "level": "Principiante", "achievements": [], "history": []}


def _save_xp(data: dict) -> None:
    _XP_FILE.parent.mkdir(parents=True, exist_ok=True)
    _XP_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_mastery() -> dict:
    try:
        if _MASTERY_FILE.exists():
            data = json.loads(_MASTERY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def xp_add(tool_name: str, xp_base: int, attempts: int, player=None) -> dict:
    """
    Calcula y agrega XP por dominar una tool.
    Bonus de eficiencia baja con más intentos: +50% en 1 intento, 0% en >= 10.
    Detecta subida de nivel y genera mensaje emocional.
    """
    # Bonus: 0.5 en intento 1, decae linealmente a 0 en intento 10+
    if attempts <= 1:
        bonus = 0.5
    elif attempts < 10:
        bonus = 0.5 * (1 - (attempts - 1) / 9)
    else:
        bonus = 0.0

    xp_earned = round(xp_base * (1 + bonus))

    with FILE_LOCK:
        xp_data = _load_xp()
        old_level = xp_data.get("level", "Principiante")
        xp_data["total_xp"] = xp_data.get("total_xp", 0) + xp_earned
        new_level = _get_level(xp_data["total_xp"])
        xp_data["level"] = new_level

        xp_data.setdefault("history", []).append({
            "tool": tool_name,
            "xp": xp_earned,
            "attempts": attempts,
            "date": datetime.now().isoformat(),
        })

        level_up_message = None
        if new_level != old_level:
            level_up_message = _LEVEL_UP_MESSAGES.get(new_level, f"¡Subí a {new_level}!")

        _save_xp(xp_data)

    return {
        "tool": tool_name,
        "xp_earned": xp_earned,
        "total_xp": xp_data["total_xp"],
        "level": new_level,
        "level_up": new_level != old_level,
        "level_up_message": level_up_message,
    }


def xp_check_achievements(tool_name: str, player=None) -> list[str]:
    """
    Revisa y desbloquea logros basados en mastery.json y el historial de XP.
    Retorna lista de logros nuevos desbloqueados.
    """
    mastery = _load_mastery()
    xp_data = _load_xp()
    already = set(xp_data.get("achievements", []))
    new_achievements: list[str] = []

    mastered_tools = [t for t, v in mastery.items() if v.get("mastered")]
    mastered_count = len(mastered_tools)

    def _unlock(name: str) -> None:
        if name not in already:
            new_achievements.append(name)
            already.add(name)

    # Primera tool dominada
    if mastered_count >= 1:
        _unlock("Primera tool dominada")

    # Persistente: dominó con 15+ intentos
    info = mastery.get(tool_name, {})
    if info.get("mastered") and info.get("attempts", 0) >= 15:
        _unlock("Persistente")

    # Eficiente: dominó en el primer intento
    if info.get("mastered") and info.get("attempts", 0) <= 1:
        _unlock("Eficiente")

    # Hitos de cantidad
    if mastered_count >= 10:
        _unlock("10 tools maestras")
    if mastered_count >= 50:
        _unlock("50 tools maestras")
    if mastered_count >= 100:
        _unlock("100 tools maestras")

    # Grupos completos (si mastery tiene campo "group")
    group_tools: dict[str, list] = {}
    for t, v in mastery.items():
        if v.get("mastered") and v.get("group"):
            group_tools.setdefault(v["group"], []).append(t)

    # Verificar grupos completos contra curriculum si existe
    curriculum_path = _BASE / "data" / "training" / "curriculum.json"
    if curriculum_path.exists():
        try:
            curriculum = json.loads(curriculum_path.read_text(encoding="utf-8"))
            groups = {g["id"]: g for g in curriculum.get("groups", [])}
            g01 = groups.get("g01")
            if g01:
                g01_tools = {e.get("tool") or e.get("tool_name") for e in g01.get("exercises", [])}
                if g01_tools and g01_tools.issubset(set(mastered_tools)):
                    _unlock("Maestro de archivos")
            g02 = groups.get("g02")
            if g02:
                g02_tools = {e.get("tool") or e.get("tool_name") for e in g02.get("exercises", [])}
                if g02_tools and g02_tools.issubset(set(mastered_tools)):
                    _unlock("Navegante web")
        except Exception:
            pass

    if new_achievements:
        # Reload + save dentro del lock: otro hilo pudo escribir xp_log mientras
        # armábamos la lista; escribir encima perdería su historial.
        with FILE_LOCK:
            xp_data = _load_xp()
            xp_data["achievements"] = list(already)
            _save_xp(xp_data)

    return new_achievements


def xp_diary_entry(tool_name: str, attempts: int, strategy_that_worked: str, player=None) -> str:
    """
    Escribe una entrada en el diario de aprendizaje.
    Formato: ## [fecha] Dominé {tool_name}\nMe llevó {attempts} intentos.\n{strategy}
    """
    _DIARY_FILE.parent.mkdir(parents=True, exist_ok=True)
    fecha = datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = (
        f"\n## [{fecha}] Dominé {tool_name}\n"
        f"Me llevó {attempts} intentos.\n"
        f"{strategy_that_worked}\n"
    )
    with _DIARY_FILE.open("a", encoding="utf-8") as f:
        f.write(entry)
    return entry.strip()
