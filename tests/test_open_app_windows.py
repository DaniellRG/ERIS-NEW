"""open_app on Windows: finds installed apps by the name the owner says, confirms the window, never lies."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.open_app as oa  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows launcher")

APPS = [
    ("Calculator", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"),
    ("Sticky Notes", "Microsoft.MicrosoftStickyNotes_8wekyb3d8bbwe!App"),
    ("Configuración", "windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft.windows.immersivecontrolpanel"),
    ("WhatsApp", "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"),
    ("LibreOffice Writer", "{6D809377-6AF0-444B-8957-A3773F02200E}\\LibreOffice\\program\\swriter.exe"),
    ("Visual Studio Code", "Microsoft.VisualStudioCode"),
    ("Uninstall Visual Studio Code", "uninst"),
    ("GitHub", "github"),
    ("VLC media player", "{6D809377-6AF0-444B-8957-A3773F02200E}\\VideoLAN\\VLC\\vlc.exe"),
    ("VLC media player - reset preferences and cache files", "vlc-reset"),
]


@pytest.fixture
def launcher(monkeypatch):
    launched, popen = [], []
    windows = iter([{}, {1: "Calculator"}])
    monkeypatch.setattr(oa, "_start_apps", lambda: APPS)
    monkeypatch.setattr(oa, "_launch_appid", launched.append)
    monkeypatch.setattr(oa, "_top_windows", lambda: next(windows, {1: "Calculator"}))
    monkeypatch.setattr(oa, "WINDOW_WAIT", 0.3)
    monkeypatch.setattr(oa, "find_executable", lambda name: None)
    monkeypatch.setattr(oa.subprocess, "Popen", lambda *a, **k: popen.append((a, k)))
    monkeypatch.setattr(oa.os, "startfile", lambda *a, **k: popen.append((a, k)), raising=False)
    return launched, popen


@pytest.mark.parametrize("said, appid", [
    ("notas adhesivas", "Microsoft.MicrosoftStickyNotes_8wekyb3d8bbwe!App"),
    ("configuracion", "windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft.windows.immersivecontrolpanel"),
    ("Configuración", "windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft.windows.immersivecontrolpanel"),
    ("WhatsApp", "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"),
    ("libreoffice writer", "{6D809377-6AF0-444B-8957-A3773F02200E}\\LibreOffice\\program\\swriter.exe"),
    ("vs code", "Microsoft.VisualStudioCode"),
    ("github desktop", "github"),
    ("vlc", "{6D809377-6AF0-444B-8957-A3773F02200E}\\VideoLAN\\VLC\\vlc.exe"),
])
def test_installed_apps_are_found_by_the_name_the_owner_says(launcher, said, appid):
    launched, _ = launcher
    oa.open_app({"app_name": said})
    assert launched == [appid]


def test_a_new_window_is_confirmed_without_waiting_thirty_seconds(launcher):
    import time
    t = time.monotonic()
    out = oa.open_app({"app_name": "calculadora"})
    assert time.monotonic() - t < 3
    assert "Calculator" in out and "tardó" not in out


def test_an_app_that_is_not_installed_is_reported_and_nothing_runs(launcher):
    launched, popen = launcher
    out = oa.open_app({"app_name": "word"})
    assert launched == [] and popen == []  # never run the raw name as a shell command
    assert out.startswith("No encontré") and "LibreOffice Writer" in out


def test_no_window_is_reported_honestly(launcher, monkeypatch):
    monkeypatch.setattr(oa, "_top_windows", lambda: {})
    out = oa.open_app({"app_name": "whatsapp"})
    assert "listo" not in out and "WhatsApp" in out


def test_web_apps_still_open_in_the_browser(launcher, monkeypatch):
    opened = []
    monkeypatch.setattr(oa.webbrowser, "open", opened.append)
    oa.open_app({"app_name": "youtube"})
    assert opened == ["https://www.youtube.com"]


@pytest.mark.parametrize("said, found", [
    ("spotify", r"C:\repo\actions\spotify_control.py"),   # a file, not a program
    ("word", r"C:\Program Files\tools\antiword.exe"),       # another program that contains the word
    ("limpieza", r"C:\Users\me\Desktop\limpieza.bat"),      # a script must never run by name
])
def test_a_loose_file_match_is_never_opened(launcher, monkeypatch, said, found):
    launched, popen = launcher
    monkeypatch.setattr(oa, "find_executable", lambda name: found)
    out = oa.open_app({"app_name": said})
    assert launched == [] and popen == []
    assert out.startswith("No encontré")


def test_a_program_found_by_its_exact_name_is_opened(launcher, monkeypatch):
    _, popen = launcher
    monkeypatch.setattr(oa, "find_executable", lambda name: r"C:\Tools\Herdr\herdr.exe")
    oa.open_app({"app_name": "herdr"})
    assert popen and popen[0][0][0] == [r"C:\Tools\Herdr\herdr.exe"]


def test_the_window_reported_is_the_app_that_was_asked_for(launcher, monkeypatch):
    seq = iter([{}, {7: "LibreOffice Update"}, {7: "LibreOffice Update", 9: "Configuración"}])
    monkeypatch.setattr(oa, "_top_windows", lambda: next(seq, {7: "LibreOffice Update", 9: "Configuración"}))
    monkeypatch.setattr(oa, "WINDOW_WAIT", 2)
    out = oa.open_app({"app_name": "configuración"})
    assert "Ventana: Configuración" in out


def test_an_app_already_open_is_reported_as_already_open(launcher, monkeypatch):
    monkeypatch.setattr(oa, "_top_windows", lambda: {5: "Configuración"})
    out = oa.open_app({"app_name": "configuración"})
    assert out == "Configuración ya estaba abierta: la dejé al frente."


@pytest.mark.parametrize("said, first", [
    ("word", "LibreOffice Writer"), ("excel", "LibreOffice Calc"), ("powerpoint", "LibreOffice Impress"),
    ("chrome", "Microsoft Edge"),
])
def test_office_names_suggest_the_matching_libreoffice_app(launcher, monkeypatch, said, first):
    apps = APPS + [("LibreOffice (a prueba de errores)", "safe"), ("LibreOffice Calc", "calc"),
                   ("LibreOffice Impress", "impress"), ("Microsoft Edge", "edge")]
    monkeypatch.setattr(oa, "_start_apps", lambda: apps)
    out = oa.open_app({"app_name": said})
    assert f"Parecidos instalados: {first}" in out
    assert "a prueba de errores" not in out


def test_a_slow_app_is_known_by_the_program_that_owns_its_window(launcher, monkeypatch):
    # Blender's window says "(Unsaved)"; NetBeans opened late in between.
    apps = APPS + [("Blender 5.3", "blender")]
    seq = iter([{}, {3: "Apache NetBeans IDE 31"}, {3: "Apache NetBeans IDE 31", 4: "(Unsaved)"}])
    monkeypatch.setattr(oa, "_start_apps", lambda: apps)
    monkeypatch.setattr(oa, "_top_windows", lambda: next(seq, {3: "Apache NetBeans IDE 31", 4: "(Unsaved)"}))
    monkeypatch.setattr(oa, "_window_program", {3: "netbeans64", 4: "blender"}.get)
    monkeypatch.setattr(oa, "WINDOW_WAIT", 2)
    assert oa.open_app({"app_name": "blender"}) == "Abrí Blender 5.3. Ventana: (Unsaved)."


def test_a_generic_word_never_claims_another_programs_window(launcher, monkeypatch):
    apps = APPS + [("NVIDIA App", "nvidia")]
    monkeypatch.setattr(oa, "_start_apps", lambda: apps)
    monkeypatch.setattr(oa, "_top_windows", lambda: {8: "Configuración"})
    monkeypatch.setattr(oa, "_window_program", {8: "applicationframehost"}.get)
    out = oa.open_app({"app_name": "nvidia"})
    assert "ya estaba abierta: la dejé al frente" not in out and out.startswith("Lancé NVIDIA App")


@pytest.fixture
def fake_disk(tmp_path, monkeypatch):
    roots = {k: tmp_path / k for k in ("ProgramData", "APPDATA", "ProgramFiles", "ProgramFiles(x86)",
                                       "LocalAppData", "Desktop", "SystemRoot")}
    for key, path in roots.items():
        path.mkdir()
        monkeypatch.setenv(key, str(path))
    import actions.path_helper as ph
    monkeypatch.setattr(ph, "get_desktop_path", lambda: roots["Desktop"])

    def put(rel):
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("")
        return str(f)
    return put


def test_find_executable_only_returns_installed_programs(fake_disk):
    fake_disk("LocalAppData/hermes/tools/chromium/chrome.exe")   # a tool's private browser
    fake_disk("Desktop/spotify_control.py")                       # a script
    fake_disk("ProgramFiles/tools/antiword.exe")                  # contains the word
    assert oa.find_executable("chrome") is None
    assert oa.find_executable("spotify") is None
    assert oa.find_executable("word") is None


def test_find_executable_finds_programs_and_shortcuts_by_name(fake_disk):
    exe = fake_disk("ProgramFiles/Herdr/herdr.exe")
    lnk = fake_disk("ProgramData/Microsoft/Windows/Start Menu/Programs/Mi Juego.lnk")
    user = fake_disk("LocalAppData/Programs/Tool Box/toolbox.exe")
    assert oa.find_executable("herdr") == exe
    assert oa.find_executable("mi juego") == lnk
    assert oa.find_executable("toolbox") == user
