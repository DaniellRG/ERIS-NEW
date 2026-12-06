"""
tests/test_calendar_manager.py — Recordatorios persistentes (M3).
Corre con: .venv/Scripts/python.exe -m pytest tests/test_calendar_manager.py -q --tb=short
"""
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch


# ── helpers ──────────────────────────────────────────────────────────────────

def _patch_file(tmp_path: Path):
    """Context manager that redirects _REMINDERS_FILE to a temp file."""
    return patch(
        "actions.calendar_manager._REMINDERS_FILE",
        tmp_path / "calendar_events.json",
    )


# ── tests ─────────────────────────────────────────────────────────────────────

def test_add_and_list(tmp_path):
    """Agregar un evento y verificar que aparece en calendar_list."""
    from actions.calendar_manager import calendar_add, calendar_list

    future = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d %H:%M")
    with _patch_file(tmp_path):
        result = calendar_add({"title": "Cita médica", "datetime": future})
        assert "Cita médica" in result, f"calendar_add devolvió: {result}"

        listing = calendar_list({})
        assert "Cita médica" in listing, f"calendar_list devolvió: {listing}"


def test_delete_by_title(tmp_path):
    """Agregar y eliminar un evento por título parcial."""
    from actions.calendar_manager import calendar_add, calendar_list, calendar_delete

    future = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d %H:%M")
    with _patch_file(tmp_path):
        calendar_add({"title": "Pagar factura de luz", "datetime": future})
        del_result = calendar_delete({"title": "factura"})
        assert "Eliminé" in del_result, f"calendar_delete devolvió: {del_result}"

        listing = calendar_list({})
        assert "factura" not in listing.lower(), f"Evento sigue en la lista: {listing}"


def test_notification_day_before(tmp_path):
    """Evento en ~24h → calendar_check produce aviso 'día anterior'."""
    from actions.calendar_manager import calendar_check, _save_reminders

    dt_24h = (datetime.now() + timedelta(hours=24)).isoformat()
    events = [{
        "id": "test01",
        "title": "Reunión importante",
        "datetime_iso": dt_24h,
        "notes": "",
        "notified_day_before": False,
        "notified_day_of": False,
    }]

    player = MagicMock()
    with _patch_file(tmp_path):
        _save_reminders(events)
        calendar_check(player=player)

    # speak() debe haber sido llamado con "Mañana"
    calls = [str(c) for c in player.speak.call_args_list]
    assert any("Mañana" in c or "mañana" in c or "Reunión" in c for c in calls), (
        f"speak no fue llamado correctamente: {calls}"
    )


def test_notification_day_of(tmp_path):
    """Evento en ~1h → calendar_check produce aviso 'mismo día'."""
    from actions.calendar_manager import calendar_check, _save_reminders

    dt_1h = (datetime.now() + timedelta(hours=1)).isoformat()
    events = [{
        "id": "test02",
        "title": "Llamada con cliente",
        "datetime_iso": dt_1h,
        "notes": "",
        "notified_day_before": False,
        "notified_day_of": False,
    }]

    player = MagicMock()
    with _patch_file(tmp_path):
        _save_reminders(events)
        calendar_check(player=player)

    calls = [str(c) for c in player.speak.call_args_list]
    assert any("Hoy" in c or "cliente" in c or "Llamada" in c for c in calls), (
        f"speak no fue llamado para aviso del día: {calls}"
    )


def test_no_duplicate_notification(tmp_path):
    """Después de avisar, calendar_check no avisa de nuevo."""
    from actions.calendar_manager import calendar_check, _save_reminders, _load_reminders

    dt_24h = (datetime.now() + timedelta(hours=24)).isoformat()
    events = [{
        "id": "test03",
        "title": "Revisión médica",
        "datetime_iso": dt_24h,
        "notes": "",
        "notified_day_before": False,
        "notified_day_of": False,
    }]

    player = MagicMock()
    with _patch_file(tmp_path):
        _save_reminders(events)
        calendar_check(player=player)   # primer check → avisa
        player.speak.reset_mock()
        calendar_check(player=player)   # segundo check → NO avisa

    assert player.speak.call_count == 0, (
        f"speak fue llamado de nuevo en el segundo check: {player.speak.call_args_list}"
    )
