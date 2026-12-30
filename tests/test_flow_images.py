"""ERIS makes images in Google Flow, checks them, retries, saves and opens them."""
import base64
import contextlib
import threading
import time

import pytest

from core import flow_images as fi
from core import flow_site as fs

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
JPG = b"\xff\xd8\xff\xe0" + b"1" * 32


class FakeSite:
    def __init__(self, results):
        self.results = list(results)
        self.prompts = []

    def generate(self, prompt, aspect="1:1"):
        self.prompts.append((prompt, aspect))
        item = self.results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def env(tmp_path, monkeypatch):
    state = {"opened": [], "notes": [], "judged": [], "revised": [], "fallback": []}
    monkeypatch.setattr(fi, "_out_dir", lambda: tmp_path / "pics")
    monkeypatch.setattr(fi, "_preview_dir", lambda: tmp_path / "preview")
    monkeypatch.setattr(fi, "_open", state["opened"].append)
    monkeypatch.setattr(fi, "_notify", state["notes"].append)
    monkeypatch.setattr(fi, "WAIT_BETWEEN", 0)

    def use(site, verdicts=(), fallback=PNG):
        verdicts = list(verdicts)

        @contextlib.contextmanager
        def session():
            yield site
        monkeypatch.setattr(fi, "_session", session)

        def judge(request, data):
            state["judged"].append(data)
            return verdicts.pop(0) if verdicts else (True, "")
        monkeypatch.setattr(fi, "judge", judge)

        def revise(request, prompt, problem):
            state["revised"].append(problem)
            return f"{prompt} | fixed: {problem}"
        monkeypatch.setattr(fi, "revise", revise)

        def fb(prompt, aspect):
            state["fallback"].append(prompt)
            return fallback
        monkeypatch.setattr(fi, "_fallback", fb)
        return site
    state["use"] = use
    state["dir"] = tmp_path / "pics"
    state["preview"] = tmp_path / "preview"
    yield state
    fi._reset()


def test_a_good_first_image_is_shown_but_not_saved(env):
    site = env["use"](FakeSite([[PNG]]))
    r = fi.make("un gato naranja", "an orange cat on a sofa", "16:9")
    assert r["status"] == "done" and r["backend"] == "flow" and r["attempts"] == 1
    assert site.prompts == [("an orange cat on a sofa", "16:9")]
    assert r["path"].endswith(".png") and env["opened"] == [r["path"]]
    assert open(r["path"], "rb").read() == PNG
    assert not env["dir"].exists()  # nothing in Pictures until he asks
    assert "guardala" in fi.describe(r)


def test_a_wrong_image_is_fixed_and_tried_again(env):
    site = env["use"](FakeSite([[PNG], [JPG]]), verdicts=[(False, "salieron dos gatos"), (True, "")])
    r = fi.make("un gato", "a cat", "1:1")
    assert r["status"] == "done" and r["attempts"] == 2
    assert env["revised"] == ["salieron dos gatos"]
    assert site.prompts[1][0] == "a cat | fixed: salieron dos gatos"
    assert r["path"].endswith(".jpg") and open(r["path"], "rb").read() == JPG


def test_the_first_good_one_of_several_is_kept(env):
    env["use"](FakeSite([[PNG, JPG]]), verdicts=[(False, "mal"), (True, "")])
    r = fi.make("x", "x", "1:1")
    assert r["attempts"] == 1 and r["path"].endswith(".jpg")


def test_after_three_tries_she_shows_the_last_one_and_says_what_is_wrong(env):
    site = env["use"](FakeSite([[PNG], [PNG], [JPG]]),
                      verdicts=[(False, "a"), (False, "b"), (False, "sigue torcido")])
    r = fi.make("x", "x", "1:1")
    assert len(site.prompts) == fi.MAX_ATTEMPTS == 3
    assert r["status"] == "done" and r["doubt"] == "sigue torcido"
    assert env["opened"] == [r["path"]] and r["path"].endswith(".jpg")


def test_when_she_cannot_look_she_keeps_the_image_and_says_so(env):
    env["use"](FakeSite([[PNG]]), verdicts=[(None, "sin modelo de visión")])
    r = fi.make("x", "x", "1:1")
    assert r["status"] == "done" and r["unchecked"] is True and r["attempts"] == 1


def test_not_signed_in_falls_back_to_pollinations_and_says_why(env):
    env["use"](FakeSite([fs.FlowError("not_signed_in", "no iniciaste sesión en Flow")]))
    r = fi.make("x", "a red apple", "1:1")
    assert r["status"] == "done" and r["backend"] == "pollinations"
    assert env["fallback"] == ["a red apple"]
    assert "no iniciaste sesión" in r["why"]
    assert env["opened"] == [r["path"]]


def test_a_refusal_never_goes_around_google(env):
    env["use"](FakeSite([fs.FlowError("refused", "va contra sus reglas")]))
    r = fi.make("x", "x", "1:1")
    assert r["status"] == "refused" and env["fallback"] == [] and env["opened"] == []


def test_too_fast_stops_at_once_without_retrying(env):
    site = env["use"](FakeSite([fs.FlowError("too_fast", "muy seguido"), [PNG]]))
    r = fi.make("x", "x", "1:1")
    assert len(site.prompts) == 1 and r["backend"] == "pollinations"


def test_a_failed_fallback_is_a_clear_failure(env):
    env["use"](FakeSite([fs.FlowError("changed", "la página cambió")]), fallback=None)
    r = fi.make("x", "x", "1:1")
    assert r["status"] == "failed" and "la página cambió" in r["why"]
    assert env["opened"] == []


def test_an_unknown_aspect_becomes_square(env):
    site = env["use"](FakeSite([[PNG]]))
    fi.make("x", "x", "7:3")
    assert site.prompts[0][1] == "1:1"


def test_the_job_runs_in_the_background_and_she_tells_him(env):
    gate = threading.Event()

    class SlowSite(FakeSite):
        def generate(self, prompt, aspect="1:1"):
            gate.wait(5)
            return super().generate(prompt, aspect)
    env["use"](SlowSite([[PNG]]))
    assert fi.start("un gato", "a cat", "1:1")["status"] == "started"
    assert fi.start("otro", "another", "1:1")["status"] == "busy"
    assert fi.status()["busy"] is True
    gate.set()
    deadline = time.time() + 5
    while fi.status()["busy"] and time.time() < deadline:
        time.sleep(0.02)
    assert fi.status()["busy"] is False
    assert env["opened"] and "te la mostré" in env["notes"][0] and "guardala" in env["notes"][0]


def test_a_crash_in_the_job_is_reported_not_raised(env):
    class Boom(FakeSite):
        def generate(self, prompt, aspect="1:1"):
            raise RuntimeError("se colgó")
    env["use"](Boom([]))
    r = fi.make("x", "x", "1:1")
    assert r["backend"] == "pollinations"


def test_revise_without_a_model_still_names_the_problem(monkeypatch):
    monkeypatch.setattr(fi, "_ask_text", lambda prompt: None)
    out = fi.revise("un gato", "a cat", "salieron dos gatos")
    assert out.startswith("a cat") and "dos gatos" in out


def test_revise_with_a_model_uses_its_prompt(monkeypatch):
    seen = {}

    def ask(prompt):
        seen["p"] = prompt
        return "A single orange cat sleeping on a blue sofa."
    monkeypatch.setattr(fi, "_ask_text", ask)
    out = fi.revise("un gato", "a cat", "salieron dos gatos")
    assert out == "A single orange cat sleeping on a blue sofa."
    assert "salieron dos gatos" in seen["p"] and "a cat" in seen["p"]


def test_judge_reads_the_vision_answer(monkeypatch):
    monkeypatch.setattr(fi, "_ask_vision", lambda parts: '{"ok": false, "problema": "es un perro"}')
    assert fi.judge("un gato", PNG) == (False, "es un perro")
    monkeypatch.setattr(fi, "_ask_vision", lambda parts: '{"ok": true, "problema": ""}')
    assert fi.judge("un gato", PNG) == (True, "")
    monkeypatch.setattr(fi, "_ask_vision", lambda parts: None)
    assert fi.judge("un gato", PNG)[0] is None
    monkeypatch.setattr(fi, "_ask_vision", lambda parts: "no sé")
    assert fi.judge("un gato", PNG)[0] is None


@pytest.mark.parametrize("text,kind", [
    ("You're requesting generations too quickly. Try again later.", "too_fast"),
    ("We noticed some unusual activity", "blocked"),
    ("This prompt might violate our policies", "refused"),
    ("Your prompt contains a prominent person", "refused"),
    ("You've reached your daily limit for Nano Banana 3", "limit"),
    ("Alcanzaste el límite diario", "limit"),
    ("Something went wrong", "failed"),
])
def test_flow_errors_are_classified(text, kind):
    assert fs.classify_error(text) == kind


def test_the_tool_answers_in_spanish(env, monkeypatch):
    from actions import flow_image as tool
    monkeypatch.setattr(fi, "start", lambda request, prompt, aspect: {"status": "started"})
    assert "Flow" in tool.flow_image({"action": "make", "request": "un gato", "prompt": "a cat"})
    monkeypatch.setattr(fi, "start", lambda request, prompt, aspect: {"status": "busy"})
    assert "Ya estoy" in tool.flow_image({"action": "make", "request": "un gato"})
    assert "Decime" in tool.flow_image({"action": "make"})
    monkeypatch.setattr(fi, "login", lambda: "abrí")
    assert tool.flow_image({"action": "login"}) == "abrí"
    assert "No estoy" in tool.flow_image({"action": "status"})


def test_the_prompt_defaults_to_the_request(env, monkeypatch):
    from actions import flow_image as tool
    seen = {}
    monkeypatch.setattr(fi, "start", lambda request, prompt, aspect: seen.update(p=prompt, a=aspect) or {"status": "started"})
    tool.flow_image({"action": "make", "request": "un gato naranja"})
    assert seen == {"p": "un gato naranja", "a": "1:1"}


def test_the_tool_is_declared():
    from core.tool_declarations import TOOL_DECLARATIONS
    from core.tool_registry import get_all_tool_names
    decl = next(d for d in TOOL_DECLARATIONS if d["name"] == "flow_image")
    assert "Flow" in decl["description"] and "imagen" in decl["description"].lower()
    assert "flow_image" in get_all_tool_names()


def test_the_daily_cap_of_the_best_model_moves_to_the_next(monkeypatch):
    used = []

    def gen(self, prompt, aspect, model):
        used.append(model)
        if model == fs.MODELS[0]:
            raise fs.FlowError("limit", "tope diario")
        return [PNG]
    monkeypatch.setattr(fs.FlowSite, "_generate", gen)
    assert fs.FlowSite(page=None).generate("a cat") == [PNG]
    assert used == [fs.MODELS[0], fs.MODELS[1]]


def test_other_errors_do_not_switch_models(monkeypatch):
    used = []

    def gen(self, prompt, aspect, model):
        used.append(model)
        raise fs.FlowError("too_fast", "muy seguido")
    monkeypatch.setattr(fs.FlowSite, "_generate", gen)
    with pytest.raises(fs.FlowError):
        fs.FlowSite(page=None).generate("a cat")
    assert used == [fs.MODELS[0]]


class _Page:
    def __init__(self, url, visible=()):
        self.url = url
        self.visible = set(visible)

    def get_by_role(self, role, name=None):
        page = self

        class Loc:
            def __init__(self):
                self.hits = [n for n in page.visible if name.search(n)]

            def count(self):
                return len(self.hits)

            def nth(self, i):
                class Item:
                    def is_visible(self):
                        return True
                return Item()
        return Loc()


@pytest.mark.parametrize("url,visible,signed", [
    ("https://flow.google.com/about", (), False),
    ("https://accounts.google.com/v3/signin", (), False),
    ("https://flow.google.com/", ("Crear con Google Flow",), False),
    ("https://flow.google.com/", ("Sign in",), False),
    ("https://flow.google.com/project/abc", ("New project",), True),
])
def test_a_signed_out_flow_is_recognised(url, visible, signed):
    assert fs.FlowSite(_Page(url, visible))._signed_in() is signed


def test_a_wrong_pollinations_image_is_fixed_too(env):
    env["use"](FakeSite([fs.FlowError("not_signed_in", "sin sesión")]),
               verdicts=[(False, "el sillón es naranja"), (True, "")])
    r = fi.make("un gato en un sillón azul", "a cat on a blue sofa", "16:9")
    assert r["backend"] == "pollinations" and r["attempts"] == 2
    assert env["fallback"] == ["a cat on a blue sofa", "a cat on a blue sofa | fixed: el sillón es naranja"]


# ── regressions from the independent check ──

class _Proc:
    pid = 777


def _fake_playwright(monkeypatch, connect):
    import sys
    import types

    class PW:
        class chromium:
            connect_over_cdp = staticmethod(connect)

        def stop(self):
            pass

    mod = types.ModuleType("playwright.sync_api")
    mod.sync_playwright = lambda: types.SimpleNamespace(start=lambda: PW())
    monkeypatch.setitem(sys.modules, "playwright.sync_api", mod)


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(fs, "STATE", tmp_path / "flow_browser.json")
    monkeypatch.setattr(fs, "PROFILE", tmp_path / "profile")
    killed = []
    monkeypatch.setattr(fs, "_kill", killed.append)
    return killed


def test_a_chrome_she_started_is_closed_even_when_attaching_fails(state, monkeypatch):
    monkeypatch.setattr(fs, "_chrome_path", lambda: "chrome.exe")
    monkeypatch.setattr(fs.subprocess, "Popen", lambda argv, **kw: _Proc())
    alive = {"n": 0}

    def fake_alive(port):
        alive["n"] += 1
        return alive["n"] > 1  # not running before, answering after the launch
    monkeypatch.setattr(fs, "_alive", fake_alive)

    def connect(url, timeout=0):
        raise RuntimeError("connect timed out")
    _fake_playwright(monkeypatch, connect)
    with pytest.raises(RuntimeError):
        with fs.session():
            pass
    assert state == [777]
    assert fs._load_state().get("port") is None


def test_login_reopens_a_running_window_in_front(state, monkeypatch):
    fs._save_state(port=5555, pid=4444, visible=False)
    launched = []
    monkeypatch.setattr(fs, "_alive", lambda port: port == 5555 and not state)
    monkeypatch.setattr(fs, "launch", lambda visible, url=fs.HOME_URL: launched.append((visible, url)) or (6000, True))
    assert "Te abrí Chrome" in fs.open_login()
    assert state == [4444] and launched == [(True, fs.LOGIN_URL)]


def test_login_waits_while_an_image_is_being_made(monkeypatch):
    monkeypatch.setattr(fi, "status", lambda: {"busy": True, "last": None})
    monkeypatch.setattr(fs, "open_login", lambda: pytest.fail("must not close the job's window"))
    assert "Estoy usando Flow" in fi.login()


def test_a_stale_hidden_window_is_closed_at_startup(state, monkeypatch):
    monkeypatch.setattr(fs, "_alive", lambda port: True)
    fs._save_state(port=5555, pid=4444, visible=False)
    fs.cleanup_stale()
    assert state == [4444] and fs._load_state()["port"] is None


def test_a_dead_saved_pid_is_never_killed_at_startup(state, monkeypatch):
    monkeypatch.setattr(fs, "_alive", lambda port: False)
    fs._save_state(port=5555, pid=999, visible=False)
    fs.cleanup_stale()
    assert state == []
    assert fs._load_state()["port"] is None and fs._load_state()["pid"] is None


def test_the_owners_login_window_is_left_alone_at_startup(state, monkeypatch):
    monkeypatch.setattr(fs, "_alive", lambda port: True)
    fs._save_state(port=5555, pid=4444, visible=True)
    fs.cleanup_stale()
    assert state == [] and fs._load_state()["port"] == 5555


def test_a_repeated_refusal_with_the_same_words_is_still_seen(monkeypatch):
    msg = "This prompt might violate our policies"
    site = fs.FlowSite(page=None)
    calls = {"n": 0}

    def errors():
        calls["n"] += 1
        return [msg] if calls["n"] == 1 else [msg, msg]
    for name, value in {"open_project": lambda: None, "set_image_mode": lambda a, m: None,
                        "_media_ids": lambda: [], "_errors": errors, "_busy": lambda: False,
                        "_find": lambda *a, **k: None}.items():
        monkeypatch.setattr(site, name, value)

    class Box:
        def click(self):
            pass

        def fill(self, text):
            pass

    class Keys:
        def press(self, key):
            pass
    monkeypatch.setattr(site, "_prompt_box", lambda: Box())
    site.page = type("P", (), {"keyboard": Keys()})()
    monkeypatch.setattr(fs, "POLL", 0)
    with pytest.raises(fs.FlowError) as err:
        site._generate("bad", "1:1", fs.MODELS[0])
    assert err.value.kind == "refused"


@pytest.mark.parametrize("answer", ["true", "[]", '"ok"', "null"])
def test_judge_never_raises_on_an_odd_answer(monkeypatch, answer):
    monkeypatch.setattr(fi, "_ask_vision", lambda parts: answer)
    assert fi.judge("un gato", PNG)[0] is None


def test_a_later_flow_error_keeps_the_image_she_already_has(env):
    env["use"](FakeSite([[PNG], fs.FlowError("too_fast", "muy seguido")]),
               verdicts=[(False, "le falta el sombrero")])
    r = fi.make("un gato con sombrero", "a cat with a hat", "1:1")
    assert r["backend"] == "flow" and r["doubt"] == "le falta el sombrero"
    assert env["fallback"] == [] and open(r["path"], "rb").read() == PNG


def test_a_matching_image_beats_one_she_could_not_check(env):
    env["use"](FakeSite([[PNG, JPG]]), verdicts=[(None, "no pude"), (True, "")])
    r = fi.make("x", "x", "1:1")
    assert r["path"].endswith(".jpg") and r["unchecked"] is False


@pytest.mark.parametrize("text", ["This may go against our guidelines", "Va contra nuestras normas",
                                  "I can't generate that", "It may contain harmful content"])
def test_more_refusal_wordings(text):
    assert fs.classify_error(text) == "refused"


@pytest.mark.skipif(fs.os.name != "nt", reason="Windows install folders")
def test_chrome_is_preferred_over_edge_wherever_it_is_installed(tmp_path, monkeypatch):
    pf, local = tmp_path / "pf", tmp_path / "local"
    (pf / "Microsoft/Edge/Application").mkdir(parents=True)
    (pf / "Microsoft/Edge/Application/msedge.exe").write_text("x")
    (local / "Google/Chrome/Application").mkdir(parents=True)
    (local / "Google/Chrome/Application/chrome.exe").write_text("x")
    monkeypatch.setenv("ProgramFiles", str(pf))
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path / "none"))
    monkeypatch.setenv("LocalAppData", str(local))
    assert fs._chrome_path().endswith("chrome.exe")


# ── review R3-001 / R4: the asked shape is never dropped silently ──

def _image(w, h):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 80, 20)).save(buf, "PNG")
    return buf.getvalue()


@pytest.mark.parametrize("w,h,aspect,ok", [
    (1376, 768, "16:9", True), (1024, 1024, "16:9", False), (768, 1376, "9:16", True),
    (1024, 1024, "1:1", True), (1200, 896, "4:3", True), (1376, 768, "1:1", False),
])
def test_the_shape_of_an_image_is_measured(w, h, aspect, ok):
    assert fs.shape_matches(_image(w, h), aspect) is ok


class _Ratio:
    def __init__(self, label):
        self.label = label
        self.clicked = False

    def get_attribute(self, name):
        return self.label

    def inner_text(self):
        return self.label

    def click(self):
        self.clicked = True


def _mode_site(monkeypatch, ratio, choose=True):
    site = fs.FlowSite(page=None)
    found = {"settings": object(), "image_mode": object(), "remove_command": object(), "agent": None,
             "model_button": None, "aspect_button": ratio}

    class Btn:
        def click(self):
            pass
    monkeypatch.setattr(site, "_find", lambda key, **kw: (Btn() if found.get(key) is not None and key != "aspect_button" else found.get(key)))
    monkeypatch.setattr(site, "_choose", lambda text: choose)
    monkeypatch.setattr(site, "_fail", lambda why: (_ for _ in ()).throw(fs.FlowError("changed", why)))

    class Keys:
        def press(self, key):
            pass
    site.page = type("P", (), {"keyboard": Keys()})()
    return site


def test_a_missing_shape_control_fails_instead_of_guessing(monkeypatch):
    site = _mode_site(monkeypatch, ratio=None)
    with pytest.raises(fs.FlowError) as err:
        site.set_image_mode("16:9", fs.MODELS[0])
    assert err.value.kind == "changed" and "16:9" in err.value.message


def test_a_shape_missing_from_the_menu_fails(monkeypatch):
    site = _mode_site(monkeypatch, ratio=_Ratio("Aspect ratio: 1:1"), choose=False)
    with pytest.raises(fs.FlowError) as err:
        site.set_image_mode("16:9", fs.MODELS[0])
    assert err.value.kind == "changed"


def test_an_already_chosen_shape_is_kept(monkeypatch):
    ratio = _Ratio("Aspect ratio: 16:9")
    site = _mode_site(monkeypatch, ratio=ratio)
    site.set_image_mode("16:9", fs.MODELS[0])
    assert ratio.clicked is False


def test_an_image_in_another_shape_is_not_announced_as_done(monkeypatch):
    site = fs.FlowSite(page=None)
    ids = iter([[], ["m1"], ["m1"]])
    for name, value in {"open_project": lambda: None, "set_image_mode": lambda a, m: None,
                        "_media_ids": lambda: next(ids, ["m1"]), "_errors": lambda: [], "_busy": lambda: False,
                        "_find": lambda *a, **k: None, "_image_bytes": lambda m: _image(1024, 1024)}.items():
        monkeypatch.setattr(site, name, value)

    class Box:
        def click(self):
            pass

        def fill(self, text):
            pass

    class Keys:
        def press(self, key):
            pass
    monkeypatch.setattr(site, "_prompt_box", lambda: Box())
    site.page = type("P", (), {"keyboard": Keys()})()
    monkeypatch.setattr(fs, "POLL", 0)
    with pytest.raises(fs.FlowError) as err:
        site._generate("a wide beach", "16:9", fs.MODELS[0])
    assert err.value.kind == "changed" and "1024x1024" in err.value.message


# ── the real Flow UI (late 2026): settings live in the project's agent panel ──

class _AgentPanel:
    """A project page whose agent panel holds the image defaults."""

    def __init__(self, shown_aspect=None):
        self.clicks = []
        self.chosen = None
        self.shown_aspect = shown_aspect  # what the summary shows (None: the chosen one)

    def button(self, key):
        panel = self

        class Btn:
            def click(self, timeout=None):
                panel.clicks.append(key)

            def get_attribute(self, name):
                return "false"

            def inner_text(self):
                if key != "image_defaults":
                    return key
                aspect = panel.shown_aspect or panel.chosen or "16:9"
                return f"Valores predeterminados de imagen Nano Banana 3, {aspect}, 1 resultado"
        return Btn()


def _agent_site(monkeypatch, panel):
    site = fs.FlowSite(page=None)
    keys = {"agent_settings", "confirm_never", "image_defaults", "aspect_button", "one_result", "back"}
    monkeypatch.setattr(site, "_find", lambda key, **kw: panel.button(key) if key in keys else None)

    def choose(text):
        panel.clicks.append(f"choose:{text}")
        if ":" in text:
            panel.chosen = text
        return True
    monkeypatch.setattr(site, "_choose", choose)
    monkeypatch.setattr(site, "_prompt_box", lambda timeout=15: object() if panel.clicks[-1:] == ["back"] else None)
    monkeypatch.setattr(site, "_fail", lambda why: (_ for _ in ()).throw(fs.FlowError("changed", why)))

    class Keys:
        def press(self, key):
            panel.clicks.append(f"key:{key}")
    site.page = type("P", (), {"keyboard": Keys()})()
    return site


def test_the_agent_panel_is_set_to_one_image_in_the_asked_shape(monkeypatch):
    panel = _AgentPanel()
    site = _agent_site(monkeypatch, panel)
    site.set_image_mode("3:4", fs.MODELS[0])
    order = [c for c in panel.clicks if not c.startswith("key:")]
    assert order == ["agent_settings", "confirm_never", "image_defaults", f"choose:{fs.MODELS[0]}",
                     "aspect_button", "choose:3:4", "one_result", "back"]
    assert "update" not in panel.clicks  # "Actualizar" there upgrades to a paid plan
    assert site.agent is True


def test_a_shape_the_agent_panel_did_not_keep_fails(monkeypatch):
    panel = _AgentPanel(shown_aspect="16:9")
    site = _agent_site(monkeypatch, panel)
    with pytest.raises(fs.FlowError) as err:
        site.set_image_mode("3:4", fs.MODELS[0])
    assert err.value.kind == "changed" and "3:4" in err.value.message


def test_the_agent_is_told_to_make_only_an_image(monkeypatch):
    site = fs.FlowSite(page=None)
    typed = []
    ids = iter([[], ["m1"]])

    def mode(aspect, model):
        site.agent = True
    for name, value in {"open_project": lambda: None, "set_image_mode": mode,
                        "_media_ids": lambda: next(ids, ["m1"]), "_errors": lambda: [], "_busy": lambda: False,
                        "_find": lambda *a, **k: None, "_image_bytes": lambda m: _image(768, 1024)}.items():
        monkeypatch.setattr(site, name, value)

    class Box:
        def click(self):
            pass

        def fill(self, text):
            typed.append(text)
    monkeypatch.setattr(site, "_prompt_box", lambda timeout=15: Box())

    class Keys:
        def press(self, key):
            pass
    site.page = type("P", (), {"keyboard": Keys()})()
    monkeypatch.setattr(fs, "POLL", 0)
    assert len(site._generate("a sorceress", "3:4", fs.MODELS[0])) == 1
    assert typed and typed[0].startswith(fs.IMAGE_ONLY) and typed[0].endswith("a sorceress")


def test_a_new_project_is_seen_even_when_page_url_is_stale(monkeypatch):
    class Stale:
        url = "https://flow.google.com/"  # the sync API only refreshes it during a call

        def evaluate(self, script):
            return "https://flow.google.com/project/abc?x=1"
    site = fs.FlowSite(Stale())
    monkeypatch.setattr(fs.time, "sleep", lambda s: None)
    assert site._wait_for_project(5) == "https://flow.google.com/project/abc"


def test_the_original_size_download_is_preferred_over_the_tile(monkeypatch):
    site = fs.FlowSite(page=None)
    monkeypatch.setattr(site, "_download_full", lambda media_id: b"full-size")
    assert site._image_bytes("m1") == b"full-size"


def test_the_tile_is_used_when_the_download_fails(monkeypatch):
    class Img:
        def get_attribute(self, name):
            return "data:image/png;base64," + base64.b64encode(b"tile").decode()

    class Loc:
        first = Img()

    class Page:
        def locator(self, css):
            return Loc()
    site = fs.FlowSite(Page())
    monkeypatch.setattr(site, "_download_full", lambda media_id: None)
    assert site._image_bytes("m1") == b"tile"


class _MenuPage:
    """A page whose menu items show up only after a few looks (Flow's menu animates in)."""

    def __init__(self, items, appear_after=0):
        self.items = items  # (role, name, box, fails)
        self.looks = 0
        self.appear_after = appear_after
        self.clicked = []

    def get_by_role(self, role, name=None):
        page = self
        if role == page.items[0][0]:
            page.looks += 1
        ready = page.looks > page.appear_after
        hits = [it for it in page.items if ready and it[0] == role and name.search(it[1])]

        class Item:
            def __init__(self, it):
                self.it = it

            def is_visible(self):
                return True

            def bounding_box(self):
                return self.it[2]

            def click(self, timeout=None):
                if self.it[3]:
                    raise RuntimeError("another element intercepts pointer events")
                page.clicked.append(self.it[1])

        class Loc:
            def count(self):
                return len(hits)

            def nth(self, i):
                return Item(hits[i])
        return Loc()


def _menu_site(monkeypatch, page):
    site = fs.FlowSite(page)
    monkeypatch.setattr(fs.time, "sleep", lambda s: None)
    return site


def test_a_menu_option_that_appears_late_is_still_chosen(monkeypatch):
    page = _MenuPage([("menuitemradio", "1:1 Perfil", {"width": 114, "height": 36}, False)],
                     appear_after=3)
    assert _menu_site(monkeypatch, page)._choose("1:1") is True
    assert page.clicked == ["1:1 Perfil"]


def test_a_hidden_radio_is_skipped_for_the_visible_option(monkeypatch):
    page = _MenuPage([("radio", "Nano Banana 3", {"width": 1, "height": 1}, True),
                      ("menuitemradio", "Nano Banana 3", {"width": 200, "height": 40}, False)])
    assert _menu_site(monkeypatch, page)._choose("Nano Banana 3") is True
    assert page.clicked == ["Nano Banana 3"]


def test_an_option_that_never_appears_is_not_chosen(monkeypatch):
    page = _MenuPage([("radio", "16:9", {"width": 100, "height": 30}, False)])
    site = _menu_site(monkeypatch, page)
    clock = iter(range(0, 1000))
    monkeypatch.setattr(fs.time, "time", lambda: next(clock))
    assert site._choose("1:1") is False
    assert page.clicked == []


def test_every_image_notice_is_also_written_to_the_log(capsys, monkeypatch):
    heard = []
    monkeypatch.setattr(fi, "_notifier", heard.append)
    fi._notify("Listo, tu imagen está en C:/x.jpg")
    assert heard == ["Listo, tu imagen está en C:/x.jpg"]
    assert "[IMAGEN] Listo, tu imagen está en C:/x.jpg" in capsys.readouterr().out


# ── watching her work ──

def _launch_argv(state, monkeypatch, shown):
    argvs = []
    monkeypatch.setattr(fs, "_chrome_path", lambda: "chrome.exe")
    monkeypatch.setattr(fs.subprocess, "Popen", lambda argv, **kw: argvs.append(argv) or _Proc())
    alive = {"n": 0}

    def fake_alive(port):
        alive["n"] += 1
        return alive["n"] > 1
    monkeypatch.setattr(fs, "_alive", fake_alive)
    monkeypatch.setattr(fs, "show_browser", lambda: shown)
    fs.launch(visible=False)
    return " ".join(argvs[0])


def test_a_job_window_works_out_of_sight_by_default(state, monkeypatch):
    assert "--window-position=-2400,-2400" in _launch_argv(state, monkeypatch, shown=False)


def test_a_job_window_is_on_screen_when_he_wants_to_watch(state, monkeypatch):
    argv = _launch_argv(state, monkeypatch, shown=True)
    assert "--window-position=-2400" not in argv and "--window-position=60,40" in argv
    assert fs._load_state()["visible"] is False  # still a job window: closed after the job


def _cdp(monkeypatch, pages):
    sent = []
    monkeypatch.setattr(fs, "_alive", lambda port: port == 5555)

    def fake_json(port, path):
        if path == "/json/list":
            return pages
        return {"webSocketDebuggerUrl": "ws://127.0.0.1:5555/devtools/browser/x"}
    monkeypatch.setattr(fs, "_cdp_json", fake_json)

    def fake_call(ws, calls):
        sent.extend(calls)
        return [{"windowId": 9} if m == "Browser.getWindowForTarget" else {} for m, _ in calls]
    monkeypatch.setattr(fs, "_cdp_call", fake_call)
    return sent


def test_the_working_window_is_brought_onto_the_screen(state, monkeypatch):
    fs._save_state(port=5555, pid=4444, visible=False)
    sent = _cdp(monkeypatch, [{"type": "page", "id": "home", "url": "https://flow.google.com/"},
                              {"type": "page", "id": "job", "url": "https://flow.google.com/project/abc"}])
    assert fs.move_window(True) is True
    assert ("Browser.getWindowForTarget", {"targetId": "job"}) in sent
    bounds = [p["bounds"] for m, p in sent if m == "Browser.setWindowBounds"]
    assert bounds[0] == {"windowState": "normal"} and bounds[-1]["left"] == 60
    assert ("Target.activateTarget", {"targetId": "job"}) in sent


def test_the_window_goes_back_out_of_sight(state, monkeypatch):
    fs._save_state(port=5555, pid=4444, visible=False)
    sent = _cdp(monkeypatch, [{"type": "page", "id": "job", "url": "https://flow.google.com/project/abc"}])
    assert fs.move_window(False) is True
    assert [p["bounds"] for m, p in sent if m == "Browser.setWindowBounds"][-1]["left"] == -2400
    assert not any(m == "Target.activateTarget" for m, _ in sent)


def test_no_window_to_move_when_chrome_is_closed(state, monkeypatch):
    monkeypatch.setattr(fs, "_alive", lambda port: False)
    assert fs.move_window(True) is False


def test_a_broken_devtools_answer_never_raises(state, monkeypatch):
    fs._save_state(port=5555, pid=4444, visible=False)
    monkeypatch.setattr(fs, "_alive", lambda port: True)
    monkeypatch.setattr(fs, "_cdp_json", lambda port, path: (_ for _ in ()).throw(OSError("refused")))
    assert fs.move_window(True) is False


def _watch(monkeypatch, busy):
    saved, moved = [], []
    monkeypatch.setattr(fs, "set_show_browser", saved.append)
    monkeypatch.setattr(fs, "move_window", lambda shown: moved.append(shown) or True)
    monkeypatch.setattr(fi, "status", lambda: {"busy": busy, "last": None})
    return saved, moved


def test_show_during_a_job_brings_the_window_and_keeps_showing(monkeypatch):
    from actions.flow_image import flow_image
    saved, moved = _watch(monkeypatch, busy=True)
    answer = flow_image({"action": "show"})
    assert saved == [True] and moved == [True]
    assert "pantalla" in answer and "clic" in answer


def test_show_between_jobs_only_remembers_it(monkeypatch):
    from actions.flow_image import flow_image
    saved, moved = _watch(monkeypatch, busy=False)
    assert "próxima" in flow_image({"action": "show"})
    assert saved == [True] and moved == []


def test_hide_goes_back_to_working_out_of_sight(monkeypatch):
    from actions.flow_image import flow_image
    saved, moved = _watch(monkeypatch, busy=True)
    assert "escondida" in flow_image({"action": "hide"})
    assert saved == [False] and moved == [False]


def test_the_show_setting_is_read_from_her_config(monkeypatch):
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "load_api_keys", lambda: {"flow_show_browser": True})
    assert fs.show_browser() is True
    monkeypatch.setattr(cm, "load_api_keys", lambda: {})
    assert fs.show_browser() is False


def test_the_show_setting_is_saved_without_losing_other_keys(monkeypatch):
    import memory.config_manager as cm
    stored = {"gemini_api_key": "k"}
    monkeypatch.setattr(cm, "load_api_keys", lambda: dict(stored))
    monkeypatch.setattr(cm, "save_api_keys", lambda keys: stored.update(keys) or True)
    fs.set_show_browser(True)
    assert stored == {"gemini_api_key": "k", "flow_show_browser": True}



# ── saved only when he asks ──

def test_a_new_image_replaces_the_last_preview(env):
    env["use"](FakeSite([[PNG], [JPG]]))
    fi.make("uno", "one", "1:1")
    r = fi.make("dos", "two", "1:1")
    assert [f.name for f in env["preview"].iterdir()] == [r["path"].replace("\\", "/").split("/")[-1]]
    assert open(r["path"], "rb").read() == JPG


def test_save_moves_the_last_image_into_pictures(env):
    env["use"](FakeSite([[JPG]]))
    fi.make("un gato", "a cat", "1:1")
    answer = fi.save_last()
    saved = list(env["dir"].iterdir())
    assert len(saved) == 1 and saved[0].read_bytes() == JPG and saved[0].suffix == ".jpg"
    assert str(saved[0]) in answer and env["opened"][-1] == str(saved[0])
    assert list(env["preview"].iterdir()) == []
    assert "Ya la guardé" in fi.save_last() and len(list(env["dir"].iterdir())) == 1


def test_save_without_an_image_says_so(env):
    assert "No tengo ninguna imagen" in fi.save_last()


def test_save_while_she_is_still_making_it_waits(env, monkeypatch):
    monkeypatch.setattr(fi, "status", lambda: {"busy": True, "last": None})
    assert "Todavía la estoy haciendo" in fi.save_last()


def test_the_tool_saves_on_request(monkeypatch):
    from actions.flow_image import flow_image
    monkeypatch.setattr(fi, "save_last", lambda: "guardada")
    for action in ("save", "guardar", "descargar", "download"):
        assert flow_image({"action": action}) == "guardada"


def test_a_pollinations_copy_is_not_left_on_disk(tmp_path, monkeypatch):
    import actions.image_generator as ig
    monkeypatch.setattr(ig, "_OUTPUT_DIR", tmp_path)

    def fake_generate(prompt, w, h, seed):
        path = tmp_path / "poll.jpg"
        path.write_bytes(JPG)
        return str(path)
    monkeypatch.setattr(ig, "_pollinations_generate", fake_generate)
    assert fi._fallback("a cat", "1:1") == JPG
    assert list(tmp_path.iterdir()) == []


def test_the_downloaded_original_is_not_left_in_a_temp_folder(tmp_path, monkeypatch):
    got = tmp_path / "download.png"
    got.write_bytes(PNG)

    class Download:
        def path(self):
            return str(got)

        def delete(self):
            got.unlink()

    class Page:
        def locator(self, css):
            class L:
                first = type("F", (), {"click": lambda self, timeout=None: None})()
            return L()

        @contextlib.contextmanager
        def expect_download(self, timeout=None):
            yield type("Info", (), {"value": Download()})()

        def evaluate(self, js):
            return "https://flow.google.com/project/abc"

    site = fs.FlowSite(Page())
    button = type("B", (), {"click": lambda self: None})()
    monkeypatch.setattr(site, "_find", lambda key, roles=None, timeout=None: button)
    assert site._download_full("m1") == PNG
    assert not got.exists()
