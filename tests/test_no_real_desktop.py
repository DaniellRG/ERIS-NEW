"""No test opens a browser, a program, a notice or a sound on the owner's desktop."""
import os
import subprocess
import sys
import webbrowser

import pytest

from tests import conftest


def test_the_browser_and_files_are_only_noted(desktop):
    assert webbrowser.open is not conftest._REAL_BROWSER_OPEN      # never call the real one to find out
    assert webbrowser.open("http://localhost:1") and webbrowser.get().open("http://localhost:2")
    assert desktop == ["http://localhost:1", "http://localhost:2"]
    if os.name == "nt":
        os.startfile("nothing.txt")
        assert desktop[-1] == "nothing.txt"


@pytest.mark.parametrize("command", [
    ["explorer.exe", "C:\\"], ["notepad", "a.txt"], [r"C:\Program Files\Mozilla Firefox\firefox.exe", "http://x"],
    'cmd /c start "" http://x', ["cmd", "/c", "start", "", "a.mp3"], ["xdg-open", "a"], ["notify-send", "a", "b"],
    ["powershell", "-Command", "Start-Process calc"], ["powershell", "-Command", "[Windows.UI.Notifications.ToastNotification]"],
    ["powershell", "-Command", "(New-Object Media.SoundPlayer 'a.wav').PlaySync()"], ["code", "."],
])
def test_a_program_of_the_desktop_is_seen(command):
    assert conftest._reaches_desktop(command)


@pytest.mark.parametrize("command", [
    [sys.executable, "-c", "pass"], ["git", "status"], ["ffmpeg", "-i", "start.mp4"], ["powershell", "-Command", "Get-Date"], "git log start",
])
def test_the_rest_runs(command):
    assert not conftest._reaches_desktop(command)


def test_the_net_stops_what_nobody_faked():
    with pytest.raises(PermissionError, match="desktop"):
        conftest._desktop_guard("subprocess.Popen", ("notepad", ["notepad"], None, None))
    for event in ("webbrowser.open", "os.startfile", "winsound.Beep", "winsound.PlaySound"):
        with pytest.raises(PermissionError, match="desktop"):
            conftest._desktop_guard(event, ("x", 0))
    subprocess.run([sys.executable, "-c", "pass"], check=True)
