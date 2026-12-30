"""ERIS learns by watching other AIs work (odd/tasks/eris-learn-from-ais.md)."""
import json
import os
import time

import pytest

from core import ai_watch as aw
from core import maintenance_scheduler as ms
from core import skill_proposals as sp

OLD = time.time() - 3 * 3600  # finished three hours ago


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(aw, "STATE", tmp_path / "state" / "ai_watch.json")
    monkeypatch.setattr(aw, "_config", lambda: {})
    h = tmp_path / "home"
    h.mkdir()
    return h


def _write(path, rows, mtime=OLD):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    os.utime(path, (mtime, mtime))
    return path


def _claude_rows(steps, request="Arreglá los tests que fallan en CI"):
    rows = [{"type": "user", "timestamp": "2026-12-20T10:00:00Z",
             "message": {"role": "user", "content": [{"type": "text", "text": request}]}},
            {"type": "user", "message": {"role": "user", "content": "<system-reminder>skip me</system-reminder>"}}]
    for i, (cmd, ok, out) in enumerate(steps):
        tid = f"t{i}"
        rows.append({"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "thinking", "thinking": "private reasoning PRIVATE"},
            {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": cmd}}]}})
        rows.append({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": out, "is_error": not ok},
            {"type": "image", "source": {"type": "base64", "data": "IMAGEDATA"}}]}})
    return rows


def _claude(home, name="s1", steps=None, mtime=OLD, request="Arreglá los tests que fallan en CI"):
    steps = steps or [("git status", True, "clean"), ("pytest tests -q", True, "3 passed"),
                      ("git push", True, "ok")]
    return _write(home / ".claude" / "projects" / "proj" / f"{name}.jsonl",
                  _claude_rows(steps, request), mtime)


# S1: reading the transcripts

def test_claude_session_keeps_requests_commands_and_outcomes_but_not_thinking_or_images(home):
    path = _claude(home, steps=[("pytest -x", False, "Exit code 1\nFAILED tests/test_a.py::test_x - AssertionError"),
                                ("pytest -x -p no:cacheprovider", True, "1 passed")])
    s = aw.read_claude(path)
    assert s["source"] == "Claude Code"
    assert s["requests"] == ["Arreglá los tests que fallan en CI"]
    assert [(st["text"], st["ok"]) for st in s["steps"]] == [
        ("pytest -x", False), ("pytest -x -p no:cacheprovider", True)]
    assert "FAILED tests/test_a.py::test_x" in s["steps"][0]["error"]
    dump = json.dumps(s)
    assert "PRIVATE" not in dump and "IMAGEDATA" not in dump and "skip me" not in dump


def test_claude_file_edits_are_kept_as_steps(home):
    rows = [{"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "e1", "name": "Edit", "input": {"file_path": "C:/x/core/a.py", "old_string": "a"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "e1", "content": "ok"}]}}]
    s = aw.read_claude(_write(home / ".claude" / "projects" / "p" / "e.jsonl", rows))
    assert s["steps"] == [{"tool": "edit", "text": "editó a.py", "ok": True, "error": ""}]


def test_codex_session_reads_exec_commands_patches_and_failures(home):
    call = ('const r = await tools.exec_command({cmd:"pytest tests -q","workdir":"C:\\\\x"}); text(r.output);'
            ' await tools.apply_patch("*** Begin Patch\\n*** Update File: core/b.py\\n@@");')
    rows = [
        {"type": "response_item", "payload": {"type": "message", "role": "user",
                                              "content": [{"type": "input_text", "text": "Subí el cambio"}]}},
        {"type": "response_item", "payload": {"type": "message", "role": "user",
                                              "content": [{"type": "input_text", "text": "<environment_context>x"}]}},
        {"type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": "c1", "input": call}},
        {"type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": "c1",
                                              "output": [{"type": "input_text", "text": "Script failed\nError: boom"}]}},
        {"type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": "c2",
                                              "input": 'await tools.exec_command({cmd:"git push"});'}},
        {"type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": "c2",
                                              "output": [{"type": "input_text", "text": "Script completed\nOutput:\nok"}]}},
    ]
    s = aw.read_codex(_write(home / ".codex" / "sessions" / "2026" / "rollout-1.jsonl", rows))
    assert s["source"] == "Codex"
    assert s["requests"] == ["Subí el cambio"]
    assert [(st["text"], st["ok"]) for st in s["steps"]] == [
        ("pytest tests -q", False), ("editó b.py", False), ("git push", True)]


def test_a_session_still_being_written_waits(home):
    _claude(home, name="live", mtime=time.time() - 60)
    assert aw.pending_sessions(home) == []
    _claude(home, name="done")
    assert [p.name for p in aw.pending_sessions(home)] == ["done.jsonl"]


# S2: secrets never leave the transcript

SECRETS = [
    "AI" "zaSyA1234567890abcdefghijklmnopqrstu",
    "sk-" "or-v1-0123456789abcdef0123456789abcdef0123456789abcdef",
    "sk-" "proj-ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
    "123456789" ":AAH-abcdefghijklmnopqrstuvwxyz_0123",
    "gh" "p_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
    "AQ." "Ab8RN6Kabcdefghijklmnopqrstuvwxyz012345",
    "ey" "JhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
]


def test_secrets_and_the_home_folder_never_reach_the_digest(home):
    steps = [(f"curl -H 'Authorization: Bearer abc.def-123' -d key={SECRETS[0]}", True, "ok"),
             (f"set OPENROUTER={SECRETS[1]} && python x.py --password hunter2pass", True, "ok"),
             (f'echo {{"api_key": "{SECRETS[2]}", "token": "{SECRETS[3]}"}}', True, SECRETS[4]),
             (f"gemini --key {SECRETS[5]} --jwt {SECRETS[6]}", False,
              "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\n-----END PRIVATE KEY-----"),
             (f"type {home}\\Documents\\notes.txt", True, "ok"),
             ("git config user.email", False, "error: owner.name@example.com is not allowed"),
             (f"cd {_git_bash(home)}/repo && git status", False, f"fatal: not a git repository in {home.name}'s folder")]
    s = aw.read_claude(_claude(home, steps=steps))
    digest = aw.digest(s, home=home)
    for secret in SECRETS + ["abc.def-123", "hunter2pass", "MIIEvQIBADANBg", "owner.name@example.com", str(home),
                             _git_bash(home)]:
        assert secret not in digest, secret
    assert "[REDACTED]" in digest and "~\\Documents\\notes.txt" in digest
    assert f" {home.name}'s" not in digest and "<usuario>'s folder" in digest


def _git_bash(path):
    """C:\\Users\\x -> /c/Users/x, the way Git Bash writes it; a Linux path stays as it is."""
    if ":" not in str(path):
        return str(path)
    drive, rest = str(path).split(":", 1)
    return "/" + drive.lower() + rest.replace("\\", "/")


def test_cd_into_the_repo_is_dropped_from_commands(home):
    s = aw.read_claude(_claude(home, steps=[('cd "C:/x y/repo" && git status', True, "ok"),
                                           ("cd /c/repo; pytest -q", True, "ok"), ("ls", True, "a")]))
    assert [st["text"] for st in s["steps"]] == ["git status", "pytest -q", "ls"]


# S3 + S4: the night task and the proposals

def _lesson_answer(*_a, **_k):
    return json.dumps({"lecciones": [{
        "cuando": "Cuando hay que arreglar tests que fallan en el CI de GitHub",
        "pasos": ["Leer el log con gh run view --log-failed", "Reproducir en un clon limpio", "Correr pytest"],
        "por_que": "El log dice qué falló y el clon limpio muestra lo que falta en una instalación nueva"}]})


def test_a_lesson_becomes_a_pending_skill_proposal_and_nothing_is_installed(home):
    _claude(home)
    out = aw.learn(home=home, local=lambda p: None, cloud=_lesson_answer)
    assert out["sessions"] == 1
    [p] = [p for p in sp.list_proposals() if p.get("kind") == "ai_lesson"]
    assert p["status"] == "pending"
    assert p["trigger"].startswith("Cuando hay que arreglar tests")
    assert "Leer el log con gh run view --log-failed" in p["content"]
    assert "Claude Code" in p["content"] and "aprobación" in p["content"]
    assert p["slug"].startswith("aprendido-")
    # Read once: the same session is not read again the next night.
    assert aw.learn(home=home, local=_lesson_answer, cloud=lambda p: None)["sessions"] == 0


def test_a_command_that_failed_then_worked_is_a_lesson_without_any_model(home):
    _claude(home, steps=[("pip install -r requirements.txt", False,
                          "ERROR: No matching distribution found for pypiwin32"),
                         ("ls", True, "a b"),
                         ("pip install -r requirements.txt --no-deps", True, "Successfully installed")])
    aw.learn(home=home, local=lambda p: None, cloud=lambda p: None)
    [p] = [p for p in sp.list_proposals() if p.get("kind") == "ai_lesson"]
    assert "pip install" in p["trigger"] and "No matching distribution" in p["trigger"]
    assert "pip install -r requirements.txt --no-deps" in p["content"]


def test_a_session_no_model_could_read_is_tried_again_another_night(home):
    _claude(home)
    assert aw.learn(home=home, local=lambda p: None, cloud=lambda p: None)["sessions"] == 0
    assert aw.learn(home=home, local=_lesson_answer, cloud=lambda p: None)["sessions"] == 1


def test_the_cloud_reads_two_sessions_a_night_at_most_and_the_local_model_the_rest(home):
    for i in range(3):
        _claude(home, name=f"s{i}", request=f"Pedido distinto número {i} sobre servidores {i}")
    cloud_calls, local_calls = [], []

    def cloud(prompt):
        cloud_calls.append(prompt)
        return None  # quota gone: the local model reads those two as well

    def local(prompt):
        local_calls.append(prompt)
        return None

    aw.learn(home=home, local=local, cloud=cloud)
    assert len(cloud_calls) == 2 and len(local_calls) == 3


def test_a_cloud_answer_is_not_asked_again_of_the_local_model(home):
    _claude(home)
    local_calls = []
    out = aw.learn(home=home, local=lambda p: local_calls.append(p), cloud=_lesson_answer)
    assert out["sessions"] == 1 and local_calls == []


def test_at_most_three_new_proposals_a_night_and_similar_ones_are_skipped(home):
    for i in range(5):
        _claude(home, name=f"s{i}", request=f"pedido {i}")

    def answer(_p):
        return _lesson_answer()

    aw.learn(home=home, local=answer, cloud=lambda p: None)
    assert len([p for p in sp.list_proposals() if p.get("kind") == "ai_lesson"]) == 1  # same lesson 5 times


def test_more_than_three_different_lessons_wait_for_the_next_night(home):
    for i in range(5):
        _claude(home, name=f"s{i}", request=f"pedido {i}")
    topics = iter(["Cuando la impresora queda trabada en la cola",
                   "Cuando un backup del disco externo tarda horas",
                   "Cuando docker compose no levanta el contenedor",
                   "Cuando el wifi pierde la red cada rato",
                   "Cuando el micrófono suena bajo en Discord"])

    def answer(_p):
        return json.dumps({"lecciones": [{"cuando": next(topics), "pasos": ["Revisar", "Reiniciar"],
                                          "por_que": "x"}]})

    out = aw.learn(home=home, local=answer, cloud=lambda p: None)
    assert len(out["proposals"]) == 3


def test_turned_off_it_reads_nothing(home, monkeypatch):
    _claude(home)
    monkeypatch.setattr(aw, "_config", lambda: {"ai_watch_enabled": False})
    assert aw.learn(home=home, local=_lesson_answer, cloud=lambda p: None)["sessions"] == 0
    assert sp.list_proposals() == []


def test_the_maintenance_scheduler_runs_it_at_night(monkeypatch):
    task = next(t for t in ms._DEFAULTS if t["name"] == "learn_from_ais")
    assert task["night"] is True
    monkeypatch.setattr(ms, "_append_report", lambda text: None)
    monkeypatch.setattr(aw, "learn", lambda **k: {"sessions": 2, "proposals": [{"trigger": "Cuando X"}]})
    assert "Cuando X" in ms._run_builtin(dict(task))


def test_the_prompt_hint_mentions_what_she_saw_other_ais_do(home):
    _claude(home)
    aw.learn(home=home, local=_lesson_answer, cloud=lambda p: None)
    assert "otras IA" in sp.pending_hint()


def test_help_screens_and_harness_noise_are_not_fixes(home):
    s = aw.read_claude(_claude(home, steps=[("rtk read x.md", False, "Script completed\n{\"i\": 1}"),
                                           ("rtk read --help", True, "usage"),
                                           ("gh run list", False, "Exit code 1\nerror: unknown flag --foo"),
                                           ("gh run list -h", True, "usage")]))
    assert aw.fix_lessons(s) == []


# Probes from the independent review (L6): each one leaked before.

JORGE = __import__("pathlib").Path("C:/Users/Jorge Perez")


@pytest.mark.parametrize("text, secret", [
    ("xo" "xb-123456789012-1234567890123-AbCdEfGhIjKlMnOpQrStUvWx", "AbCdEfGhIjKlMnOpQrStUvWx"),
    ("xa" "pp-1-A0123456789-1234567890123-abcdef0123456789abcdef", "abcdef0123456789abcdef"),
    ("xo" "xp-123456789012-123456789012-123456789012-abcdef0123456789abcdef0123456789", "abcdef0123456789abcdef"),
    ('{"Authorization": "Basic dXNlcjpwYXNzd29yZA=="}', "dXNlcjpwYXNzd29yZA=="),
    ('"Authorization": "token abcdef123456"', "abcdef123456"),
    ("curl -u admin:SuperSecret1 https://x", "SuperSecret1"),
    ("export CLIENT_SECRET_VALUE=abcdefgh1234", "abcdefgh1234"),
    ("$env:MYCRED = 'abcdefghijkl'", "abcdefghijkl"),
    ("mysql -u root -pMySecretPw db", "MySecretPw"),
    ("sshpass -p 'my secret pw' ssh host", "secret pw"),
    ("ConvertTo-SecureString 'P@ssw0rd123' -AsPlainText -Force", "P@ssw0rd123"),
    ('Connect -Password "S3cret pass" -User x', "pass"),
    ("postgres://user:p@ss@host/db", "ss@host"),
    ("Cookie: session=abcdef0123456789abcdef", "abcdef0123456789abcdef"),
    ("hf" "_abcdefghijklmnopqrstuvwxyz012345 npm_abcdefghijklmnopqrstuvwxyz0123", "hf" "_abcdefghij"),
    ("SG" ".abcdefghijklmnopqrstuv.abcdefghijklmnopqrstuvwxyz0123456789", "SG" ".abcdefghij"),
    ("aws key AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
    ("--password abc", "abc"),
    ("file:///C:/Users/Jorge%20Perez/x", "Jorge"),
    ("C:\\Users\\JORGEP~1\\x", "JORGEP"),
    ("cat /home/jorge/.bashrc", "jorge"),
    ("export DB_PASS=hunter2 && psql -h db", "hunter2"),
    ("set SMTP_PASS=mailpw99", "mailpw99"),
    ("AUTH_KEY=abc123xyz STRIPE_KEY=rk9live ENCRYPTION_KEY=e2e2e2", "abc123xyz"),
    ("MAPS_KEY: mapsvalue77", "mapsvalue77"),
])
def test_review_probes_do_not_leak(text, secret):
    assert secret not in aw.redact(text, JORGE)


def test_a_token_the_model_echoes_never_reaches_a_stored_proposal(home):
    _claude(home)
    token = "xo" "xb-123456789012-1234567890123-AbCdEfGhIjKlMnOpQrStUvWx"

    def cloud(_p):
        return json.dumps({"lecciones": [{"cuando": "Cuando hay que avisar en Slack que terminó el deploy",
                                          "pasos": [f"curl -H 'X: {token}' https://slack.com/api/x", "Ver la respuesta"],
                                          "por_que": f"usa {token}"}]})

    aw.learn(home=home, local=lambda p: None, cloud=cloud)
    [p] = [p for p in sp.list_proposals() if p.get("kind") == "ai_lesson"]
    assert "AbCdEfGhIjKlMnOpQrStUvWx" not in json.dumps(p)


def test_add_lesson_scrubs_text_even_from_a_caller_that_forgot():
    p = sp.add_lesson("Cuando hay que subir con la clave gh" "p_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
                      ["git push con gh" "p_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "listo"], source="Codex")
    assert p and "gh" "p_ABCDEFGHIJ" not in json.dumps(p)
    assert "redacted" not in p["slug"]


def test_a_session_whose_lessons_did_not_fit_is_read_again(home):
    for i in range(3):
        _claude(home, name=f"s{i}", request=f"pedido {i}")
    topics = iter([f"Cuando hay que {t}" for t in (
        "configurar la impresora nueva del estudio", "limpiar el disco lleno de temporales",
        "levantar docker compose del proyecto", "arreglar el wifi que se corta seguido",
        "subir el volumen del micrófono en Discord", "renovar el certificado del servidor web")])

    def answer(_p):
        return json.dumps({"lecciones": [{"cuando": next(topics), "pasos": ["a", "b"], "por_que": "x"},
                                         {"cuando": next(topics), "pasos": ["c", "d"], "por_que": "y"}]})

    out = aw.learn(home=home, local=answer, cloud=lambda p: None)
    assert len(out["proposals"]) == 3
    assert len(aw.pending_sessions(home, seen=aw._load_state().get("seen"))) == 2  # the cut one and the unread one
