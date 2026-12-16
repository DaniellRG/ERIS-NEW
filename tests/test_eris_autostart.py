"""ERIS starts with Windows (Startup folder launcher) and can start minimized."""
import core.eris_autostart as ea


def _startup(monkeypatch, tmp_path):
    monkeypatch.setattr(ea, "_STARTUP_DIR", tmp_path)
    return tmp_path / ea._LAUNCHER_NAME


def test_enabling_writes_a_hidden_launcher_that_starts_minimized(monkeypatch, tmp_path):
    launcher = _startup(monkeypatch, tmp_path)
    assert ea.enable() is True
    text = launcher.read_text(encoding="utf-8")
    assert "pythonw.exe" in text and "run.py" in text and "--minimized" in text
    assert f'CurrentDirectory = "{ea.BASE}"' in text
    assert ", 0, False" in text  # hidden window, do not wait
    assert ea.is_enabled() is True


def test_disabling_removes_the_launcher(monkeypatch, tmp_path):
    launcher = _startup(monkeypatch, tmp_path)
    ea.enable()
    assert ea.disable() is True
    assert not launcher.exists() and ea.is_enabled() is False


def test_apply_follows_the_setting(monkeypatch, tmp_path):
    launcher = _startup(monkeypatch, tmp_path)
    ea.apply(True)
    assert launcher.exists()
    ea.apply(False)
    assert not launcher.exists()


def test_start_minimized_reads_the_command_line():
    assert ea.start_minimized(["run.py", "--minimized"]) is True
    assert ea.start_minimized(["main.py"]) is False
