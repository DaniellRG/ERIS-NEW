"""Google Flow (flow.google.com) driven in the installed Chrome, for images.

Google refuses a sign-in in a browser that Playwright launched (navigator.webdriver
is true), so ERIS starts the installed Chrome as a plain process with its own
profile (``data/flow_browser/``, per PC) and a debugging port on 127.0.0.1, and
attaches to it with Playwright ``connect_over_cdp``. The owner signs in once by
hand (``open_login``); ERIS never types a password. A Chrome started for one job
is closed when the job ends, so the port does not stay open.

Flow's page changes often: every label and selector it uses is in ``UI``/``CSS``
below. When a step cannot find its control the page is kept as
``data/flow/last_error.png`` and the job fails with ``FlowError("changed")``.
Ideas from GTAI-1/flow-mcp (ISC) and ffroliva/gflow-cli (MIT); no code copied.
"""
from __future__ import annotations

import base64
import contextlib
from collections import Counter
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PROFILE = BASE / "data" / "flow_browser"
STATE = BASE / "memory" / "flow_browser.json"
ERROR_SHOT = BASE / "data" / "flow" / "last_error.png"
HOME_URL = "https://flow.google.com/"
LOGIN_URL = "https://accounts.google.com/ServiceLogin?continue=https%3A%2F%2Fflow.google.com%2F"

MODELS = ("Nano Banana 3", "Nano Banana 2.1", "Nano Banana 2 Lite")
GENERATE_TIMEOUT = 180   # seconds for one generation
POLL = 2.0
START_WAIT = 20          # seconds for Chrome's debugging port to answer

# Every label Flow shows (accessible names, English and Spanish), in one place.
UI = {
    "projects_tab": r"^(projects|proyectos)$",
    "new_project": r"new project|nuevo proyecto",
    "dismiss": r"^(get started|next|got it|close|dismiss|no thanks|comenzar|empezar|siguiente|entendido|cerrar|no, gracias)$",
    "settings": r"settings trigger|configuraci[oó]n",
    "image_mode": r"^(image|imagen)$",
    "remove_command": r"remove command|quitar comando",
    "agent": r"^(agent|agente)$",
    "model_button": r"select model family|familia de modelos",
    "aspect_button": r"^(aspect ratio|relaci[oó]n de aspecto)",
    "submit": r"start generation|iniciar generaci[oó]n|^generate$|^generar$",
    "sign_in": r"^(sign in|iniciar sesi[oó]n|acceder)$",
    # the agent panel of a project (Flow since late 2026)
    "agent_settings": r"^(configuraci[oó]n del agente|agent settings)$",
    "confirm_never": r"^(nunca|never)\b",
    "image_defaults": r"valores predeterminados de imagen|image defaults",
    "one_result": r"^x1$",
    "back": r"^(atr[aá]s|back)$",
    "prompt_box": r"qu[eé] quieres crear|what do you want to create",
    # the image viewer: the tile is a small preview, the download menu has the original size
    "download": r"descargar contenido multimedia|^download",
    "original_size": r"^1K|tama[ñn]o original|original size",
    "viewer_back": r"volver a la p[aá]gina anterior|go back|^back$",
    "landing": r"create with (google )?flow|crear con (google )?flow",  # signed-out home (/about)
}
CSS = {
    "prompt": "textarea, [contenteditable='true'], [role='textbox']",
    "tile_img": "img[data-media-id]",
    "error": ".error-message-text",
}
_PROGRESS_RE = re.compile(r"\b\d{1,3}\s?%")
# Flow's agent can also make videos (which cost credits); every prompt it gets asks for one image.
IMAGE_ONLY = "Make one image only, not a video. "


class FlowError(Exception):
    """kind: not_signed_in, no_browser, changed, timeout, too_fast, blocked, limit, refused, failed."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


stopping = threading.Event()  # he does not want the image any more (flow_images.cancel)


def _go_on() -> None:
    if stopping.is_set():
        raise FlowError("stopped", "lo paraste")


def classify_error(text: str) -> str:
    t = (text or "").lower()
    if re.search(r"too quickly|demasiado r[aá]pido|muy seguido", t):
        return "too_fast"
    if re.search(r"unusual activity|actividad (inusual|sospechosa)", t):
        return "blocked"
    if re.search(r"polic|violat|prominent|safety|infring|guideline|harmful|inappropriate|"
                 r"can.?t (generate|create)|cannot (generate|create)|pol[ií]tica|normas|pautas|"
                 r"no est[aá] permitid|no puedo (generar|crear)|da[ñn]in|inapropiad", t):
        return "refused"
    if re.search(r"limit|quota|l[ií]mite|cuota|tope", t):
        return "limit"
    return "failed"


def image_size(data: bytes) -> str:
    try:
        import io
        from PIL import Image
        w, h = Image.open(io.BytesIO(data)).size
        return f"{w}x{h}"
    except Exception:
        return "?"


def shape_matches(data: bytes, aspect: str, tolerance: float = 0.04) -> bool:
    """The image has the asked shape (width/height within 4%); unknown sizes pass."""
    try:
        import io
        from PIL import Image
        w, h = Image.open(io.BytesIO(data)).size
        aw, ah = (int(x) for x in aspect.split(":"))
    except Exception:
        return True
    want = aw / ah
    return abs((w / h) - want) / want <= tolerance


# ── Chrome with its own profile ──

def _chrome_path() -> str | None:
    """Installed Chrome (any install location) first, Edge as backup."""
    if os.name == "nt":
        roots = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")]
        for rel in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
            for root in roots:
                p = Path(root) / rel
                if root and p.exists():
                    return str(p)
        return None
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(**changes) -> None:
    data = _load_state()
    data.update(changes)
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _alive(port) -> bool:
    if not port:
        return False
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/json/version", timeout=1.5) as r:
            return b"Browser" in r.read()
    except Exception:
        return False


def _kill(pid) -> None:
    """Close ERIS's Flow Chrome (the process ERIS started, with its children)."""
    if not pid:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.kill(int(pid), 15)
    except Exception:
        pass


def close_ours() -> None:
    """Close the Flow Chrome ERIS started and forget its port."""
    state = _load_state()
    if state.get("pid"):
        _kill(state["pid"])
    _save_state(port=None, pid=None, visible=None)


def cleanup_stale() -> None:
    """At startup: a hidden job window left by a crash or an exit mid-job is closed."""
    state = _load_state()
    if not state.get("port"):
        return
    if not _alive(state["port"]):
        # nothing answers: after a reboot that pid may belong to another program
        _save_state(port=None, pid=None, visible=None)
    elif not state.get("visible"):
        close_ours()


def launch(visible: bool, url: str = HOME_URL) -> tuple[int, bool]:
    """(port, started_now). Reuses ERIS's Flow Chrome when it is already open."""
    state = _load_state()
    port = state.get("port")
    if _alive(port):
        return int(port), False
    chrome = _chrome_path()
    if not chrome:
        raise FlowError("no_browser", "no encontré Chrome ni Edge instalados")
    port = _free_port()
    PROFILE.mkdir(parents=True, exist_ok=True)
    argv = [chrome, f"--user-data-dir={PROFILE}", f"--remote-debugging-port={port}",
            "--no-first-run", "--no-default-browser-check",
            "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
            "--disable-background-timer-throttling"]
    if not visible:  # a job window: out of sight unless he wants to watch; a normal window for Google
        where = SHOWN_BOUNDS if show_browser() else HIDDEN_BOUNDS
        argv += [f"--window-position={where['left']},{where['top']}",
                 f"--window-size={where['width']},{where['height']}"]
    argv.append(url)
    try:
        proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        raise FlowError("no_browser", "no pude abrir Chrome")
    _save_state(port=port, pid=proc.pid, visible=bool(visible))
    deadline = time.time() + START_WAIT
    while time.time() < deadline:
        if _alive(port):
            return port, True
        time.sleep(0.5)
    close_ours()
    raise FlowError("no_browser", "Chrome no respondió; si quedó abierta una ventana de Flow, "
                    "cerrala y probá de nuevo")


# ── watching her work ──

SHOWN_BOUNDS = {"left": 60, "top": 40, "width": 1280, "height": 900}
HIDDEN_BOUNDS = {"left": -2400, "top": -2400, "width": 1280, "height": 900}


def show_browser() -> bool:
    """True when the owner asked to watch her make images (``flow_show_browser``)."""
    with contextlib.suppress(Exception):
        from memory.config_manager import load_api_keys
        return bool(load_api_keys().get("flow_show_browser"))
    return False


def set_show_browser(on: bool) -> None:
    from memory.config_manager import load_api_keys, save_api_keys
    keys = load_api_keys()
    keys["flow_show_browser"] = bool(on)
    save_api_keys(keys)


def _cdp_json(port, path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}{path}", timeout=3) as r:
        return json.loads(r.read().decode("utf-8"))


def _cdp_call(ws_url: str, calls: list) -> list:
    """Send DevTools commands to the browser, one after another; their results in order."""
    from websockets.sync.client import connect
    results = []
    with connect(ws_url, open_timeout=5, close_timeout=2, max_size=None) as ws:
        for n, (method, params) in enumerate(calls, 1):
            ws.send(json.dumps({"id": n, "method": method, "params": params}))
            while True:
                answer = json.loads(ws.recv(timeout=5))
                if answer.get("id") == n:
                    break
            if "error" in answer:
                raise FlowError("changed", f"Chrome no aceptó {method}")
            results.append(answer.get("result") or {})
    return results


def move_window(shown: bool) -> bool:
    """Put the working Flow window on the screen (shown) or back out of sight.

    Works from any thread while a job runs: it talks to Chrome's own debugging port,
    not to the job's Playwright session. False when no Flow Chrome is open."""
    port = _load_state().get("port")
    if not _alive(port):
        return False
    try:
        pages = [t for t in _cdp_json(port, "/json/list") if t.get("type") == "page"]
        if not pages:
            return False
        job = next((t for t in pages if "/project/" in (t.get("url") or "")), pages[-1])
        ws = _cdp_json(port, "/json/version")["webSocketDebuggerUrl"]
        window = _cdp_call(ws, [("Browser.getWindowForTarget", {"targetId": job["id"]})])[0]["windowId"]
        bounds = SHOWN_BOUNDS if shown else HIDDEN_BOUNDS
        calls = [("Browser.setWindowBounds", {"windowId": window, "bounds": {"windowState": "normal"}}),
                 ("Browser.setWindowBounds", {"windowId": window, "bounds": dict(bounds)})]
        if shown:
            calls.append(("Target.activateTarget", {"targetId": job["id"]}))
        _cdp_call(ws, calls)
        return True
    except Exception:
        return False


def open_login() -> str:
    """Open Flow's Chrome on Google's sign-in page for the owner (visible)."""
    if _alive(_load_state().get("port")):
        close_ours()  # an old or hidden window: reopen it in front, on the sign-in page
    try:
        launch(visible=True, url=LOGIN_URL)
    except FlowError as exc:
        return f"No pude abrir Chrome para Flow: {exc.message}."
    return ("Te abrí Chrome en la página de Google. Entrá con tu cuenta secundaria, esperá a ver "
            "Flow y después cerrá esa ventana. Tu contraseña la escribís vos: yo no la veo ni la guardo.")


@contextlib.contextmanager
def session(visible: bool = False):
    """A FlowSite on a new tab of ERIS's Flow Chrome; a Chrome it started is always closed."""
    port, started = launch(visible)
    pw = browser = page = None
    try:
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}", timeout=20000)
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.new_page()
        yield FlowSite(page)
    finally:
        with contextlib.suppress(Exception):
            if page is not None:
                page.close()
        if started:
            with contextlib.suppress(Exception):
                if browser is not None:
                    browser.new_browser_cdp_session().send("Browser.close")
            close_ours()
        with contextlib.suppress(Exception):
            if browser is not None:
                browser.close()
        with contextlib.suppress(Exception):
            if pw is not None:
                pw.stop()


# ── the page ──

class FlowSite:
    def __init__(self, page):
        self.page = page
        self.step = ""
        self.agent = False  # True when the project's agent panel took the settings

    def _name(self, key):
        return re.compile(UI[key], re.I)

    def _find(self, key, roles=("button",), timeout=6000):
        """First visible control with that accessible name, or None."""
        end = time.time() + timeout / 1000
        while True:
            for role in roles:
                loc = self.page.get_by_role(role, name=self._name(key))
                try:
                    for i in range(min(loc.count(), 6)):
                        item = loc.nth(i)
                        if item.is_visible():
                            return item
                except Exception:
                    pass
            if time.time() >= end:
                return None
            time.sleep(0.3)

    def _fail(self, why: str):
        with contextlib.suppress(Exception):
            ERROR_SHOT.parent.mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(ERROR_SHOT))
        raise FlowError("changed", f"la página de Flow cambió: {why} (guardé una captura en data/flow)")

    def _dismiss(self):
        for _ in range(3):
            btn = self._find("dismiss", timeout=800)
            if btn is None:
                return
            with contextlib.suppress(Exception):
                btn.click(timeout=2000)
            time.sleep(0.4)

    def _signed_in(self) -> bool:
        url = self.page.url
        if "accounts.google.com" in url or "/about" in url:
            return False
        if self._find("landing", roles=("button", "link"), timeout=800) is not None:
            return False
        return self._find("sign_in", roles=("button", "link"), timeout=1500) is None

    def _prompt_box(self, timeout=15):
        named = self.page.get_by_role("textbox", name=self._name("prompt_box"))
        loc = self.page.locator(CSS["prompt"])
        end = time.time() + timeout
        while True:
            for candidates in (named, loc):
                with contextlib.suppress(Exception):
                    for i in range(min(candidates.count(), 6)):
                        if candidates.nth(i).is_visible():
                            return candidates.nth(i)
            if time.time() >= end:
                return None
            time.sleep(0.4)

    def open_project(self):
        self.step = "abrir Flow"
        page = self.page
        saved = _load_state().get("project_url")
        page.goto(saved or HOME_URL, wait_until="domcontentloaded", timeout=45000)
        with contextlib.suppress(Exception):
            page.wait_for_load_state("networkidle", timeout=12000)
        if not self._signed_in():
            raise FlowError("not_signed_in", "todavía no iniciaste sesión en Flow; decime "
                            "«Eris, iniciá sesión en Flow» y entrá con tu cuenta secundaria")
        self._dismiss()
        if "/project/" in page.url and self._prompt_box() is not None:
            return
        self.step = "crear un proyecto"
        if "/project/" not in page.url and saved:
            page.goto(HOME_URL, wait_until="domcontentloaded", timeout=45000)
            self._dismiss()
        tab = self._find("projects_tab", roles=("tab",), timeout=2000)
        if tab is not None:
            with contextlib.suppress(Exception):
                tab.click()
        new = self._find("new_project", roles=("button", "link"), timeout=10000)
        if new is None:
            self._fail("no encontré el botón de proyecto nuevo")
        new.click()
        url = self._wait_for_project(45)
        if not url:
            self._fail("el proyecto nuevo no abrió")
        _save_state(project_url=url)
        self._dismiss()

    def _wait_for_project(self, seconds: float) -> str:
        """The new project's address, or "" (asks the page: page.url is stale between calls)."""
        end = time.time() + seconds
        while True:
            url = ""
            with contextlib.suppress(Exception):
                url = self.page.evaluate("location.href") or ""
            url = url or self.page.url
            if "/project/" in url:
                return url.split("?")[0]
            if time.time() >= end:
                return ""
            time.sleep(0.5)

    def _choose(self, text: str, timeout: float = 5.0) -> bool:
        """Click an option whose name contains text in an open menu.

        Flow's menus animate in, so the options are looked for until timeout. A visually
        hidden radio input (about 1 px; its label takes the click) is skipped."""
        pattern = re.compile(re.escape(text), re.I)
        end = time.time() + timeout
        while True:
            for role in ("radio", "menuitemradio", "option", "menuitem", "button"):
                loc = self.page.get_by_role(role, name=pattern)
                with contextlib.suppress(Exception):
                    for i in range(min(loc.count(), 6)):
                        item = loc.nth(i)
                        if not item.is_visible():
                            continue
                        box = item.bounding_box() or {}
                        if box and (box.get("width", 0) < 4 or box.get("height", 0) < 4):
                            continue
                        with contextlib.suppress(Exception):
                            item.click(timeout=2000)
                            return True
            if time.time() >= end:
                return False
            time.sleep(0.3)

    def _click_label(self, text: str) -> bool:
        """Click a visible <label> that contains text (Flow's model choices)."""
        with contextlib.suppress(Exception):
            loc = self.page.locator("label", has_text=text)
            for i in range(min(loc.count(), 6)):
                if loc.nth(i).is_visible():
                    loc.nth(i).click(timeout=3000)
                    return True
        return False

    def _agent_defaults(self, aspect: str, model: str) -> bool:
        """Set the agent panel: never ask before generating, the model, the shape and one result.

        False when the project has no agent panel (an older Flow page)."""
        page = self.page
        panel = self._find("agent_settings", timeout=4000)
        if panel is None:
            return False
        self.step = "abrir la configuración del agente"
        panel.click()
        never = self._find("confirm_never", roles=("radio", "button"), timeout=4000)
        if never is not None and (never.get_attribute("aria-checked") or "").lower() != "true":
            never.click()  # otherwise the agent waits for a confirmation nobody gives
        self.step = "abrir los valores de imagen"
        defaults = self._find("image_defaults", timeout=4000)
        if defaults is None:
            self._fail("no encontré los valores predeterminados de imagen")
        defaults.click()
        time.sleep(0.6)
        self.step = "elegir el modelo"
        if not (self._choose(model) or self._click_label(model)):
            self._fail(f"no encontré el modelo {model}")
        self.step = "elegir la relación de aspecto"
        ratio = self._find("aspect_button", timeout=4000)
        if ratio is None:
            self._fail(f"no encontré dónde elegir la forma {aspect}")
        ratio.click()
        time.sleep(0.4)
        if not self._choose(aspect):
            page.keyboard.press("Escape")
            self._fail(f"no encontré la forma {aspect} en el menú")
        time.sleep(0.4)
        one = self._find("one_result", roles=("radio", "button"), timeout=2000)
        if one is not None:
            one.click()
        # The values apply at once. The panel's "Actualizar" button sells a paid plan: never press it.
        self.step = "volver al chat del agente"
        time.sleep(0.6)
        kept = False
        for _ in range(4):
            if self._prompt_box(timeout=1) is not None:
                break
            summary = self._find("image_defaults", timeout=1500)
            if summary is not None:
                with contextlib.suppress(Exception):
                    kept = kept or aspect in summary.inner_text()
            back = self._find("back", timeout=1500)
            if back is None:
                break
            back.click()
            time.sleep(0.8)
        if not kept:
            self._fail(f"Flow no guardó la forma {aspect}")
        if self._prompt_box(timeout=3) is None:
            self._fail("no pude volver a la caja del prompt")
        self.agent = True
        return True

    def set_image_mode(self, aspect: str, model: str):
        self.step = "elegir el modo Imagen"
        page = self.page
        if self._agent_defaults(aspect, model):
            return
        image_ok = False
        settings = self._find("settings", timeout=4000)
        if settings is not None:
            settings.click()
            image = self._find("image_mode", roles=("radio", "tab", "button", "menuitemradio"), timeout=3000)
            if image is not None:
                image.click()
                image_ok = True
        if not image_ok:
            box = self._prompt_box()
            if box is None:
                self._fail("no encontré la caja del prompt")
            if self._find("remove_command", timeout=500) is None:
                box.click()
                box.fill("/image")
                time.sleep(0.8)
                page.keyboard.press("Enter")
            image_ok = self._find("remove_command", timeout=3000) is not None
        if not image_ok:
            self._fail("no encontré el modo Imagen")
        agent = self._find("agent", roles=("switch", "checkbox"), timeout=800)
        if agent is not None:
            with contextlib.suppress(Exception):
                if agent.is_checked():
                    agent.click()
        self.step = "elegir el modelo"
        pick = self._find("model_button", timeout=2500)
        if pick is not None:
            pick.click()
            self._choose(model)
            page.keyboard.press("Escape")
        self.step = "elegir la relación de aspecto"
        ratio = self._find("aspect_button", timeout=4000)
        if ratio is None:
            self._fail(f"no encontré dónde elegir la forma {aspect}")
        if aspect.lower() not in (ratio.get_attribute("aria-label") or ratio.inner_text()).lower():
            ratio.click()
            chosen = self._choose(aspect)
            page.keyboard.press("Escape")
            if not chosen:
                self._fail(f"no encontré la forma {aspect} en el menú")

    def _media_ids(self) -> list:
        with contextlib.suppress(Exception):
            return self.page.locator(CSS["tile_img"]).evaluate_all(
                "els => els.map(e => e.getAttribute('data-media-id'))")
        return []

    def _errors(self) -> list:
        with contextlib.suppress(Exception):
            return [t.strip() for t in self.page.locator(CSS["error"]).all_inner_texts() if t.strip()]
        return []

    def _busy(self) -> bool:
        with contextlib.suppress(Exception):
            text = self.page.locator("main").inner_text(timeout=2000)
            return bool(_PROGRESS_RE.search(text))
        return False

    def _download_full(self, media_id: str) -> bytes | None:
        """The image at its original size, through the viewer's download menu (None if it fails)."""
        page = self.page
        data = None
        try:
            page.locator(f'{CSS["tile_img"]}[data-media-id="{media_id}"]').first.click(timeout=5000)
            button = self._find("download", timeout=8000)
            if button is not None:
                button.click()
                item = self._find("original_size", roles=("menuitem", "menuitemradio", "button"), timeout=4000)
                if item is not None:
                    with page.expect_download(timeout=60000) as info:
                        item.click()
                    data = Path(info.value.path()).read_bytes() or None
                    with contextlib.suppress(Exception):
                        info.value.delete()  # Playwright's temp copy; only the preview stays
                else:
                    page.keyboard.press("Escape")
        except Exception:
            data = None
        with contextlib.suppress(Exception):  # back to the project grid
            if "/edit/" in (page.evaluate("location.href") or ""):
                back = self._find("viewer_back", timeout=2000)
                if back is not None:
                    back.click()
                else:
                    page.go_back()
                page.locator(CSS["tile_img"]).first.wait_for(timeout=10000)
        return data

    def _image_bytes(self, media_id: str) -> bytes | None:
        full = self._download_full(media_id)
        if full:
            return full
        img = self.page.locator(f'{CSS["tile_img"]}[data-media-id="{media_id}"]').first
        src = img.get_attribute("src") or ""
        if src.startswith("data:"):
            return base64.b64decode(src.split(",", 1)[1])
        if src:
            with contextlib.suppress(Exception):
                b64 = self.page.evaluate(
                    """async (u) => { const r = await fetch(u, {credentials: 'include'});
                       if (!r.ok) return null; const b = new Uint8Array(await r.arrayBuffer());
                       let s = ''; for (let i = 0; i < b.length; i += 32768)
                         s += String.fromCharCode.apply(null, b.subarray(i, i + 32768));
                       return btoa(s); }""", src)
                if b64:
                    return base64.b64decode(b64)
        with contextlib.suppress(Exception):
            return img.screenshot()
        return None

    def generate(self, prompt: str, aspect: str = "1:1") -> list:
        """Images (bytes) for one prompt; the Nano Banana 3 daily cap moves to 2.1."""
        try:
            return self._generate(prompt, aspect, MODELS[0])
        except FlowError as exc:
            if exc.kind != "limit":
                raise
            return self._generate(prompt, aspect, MODELS[1])

    def _generate(self, prompt: str, aspect: str, model: str) -> list:
        try:
            self.open_project()
            self.set_image_mode(aspect, model)
            self.step = "escribir el prompt"
            prompt = " ".join(prompt.split())  # a newline would submit early
            if self.agent:
                prompt = IMAGE_ONLY + prompt
            before = set(self._media_ids())
            old_errors = Counter(self._errors())
            box = self._prompt_box()
            if box is None:
                self._fail("no encontré la caja del prompt")
            box.click()
            if self._find("remove_command", timeout=300) is None:
                box.fill(prompt)
            else:
                self.page.keyboard.type(" " + prompt, delay=5)
            self.step = "generar"
            submit = self._find("submit", timeout=3000)
            _go_on()
            if submit is not None:
                submit.click()
            else:
                self.page.keyboard.press("Enter")
            end = time.time() + GENERATE_TIMEOUT
            new = []
            while time.time() < end:
                time.sleep(POLL)
                _go_on()
                fresh = list((Counter(self._errors()) - old_errors).elements())
                if fresh:
                    raise FlowError(classify_error(fresh[0]), f"Flow dijo: «{fresh[0][:200]}»")
                new = [m for m in self._media_ids() if m and m not in before]
                if new and not self._busy():
                    break
            if not new:
                raise FlowError("timeout", "Flow tardó más de 3 minutos y no mostró la imagen")
            self.step = "bajar la imagen"
            images = [b for b in (self._image_bytes(m) for m in dict.fromkeys(new)) if b]
            if not images:
                self._fail("no pude bajar la imagen")
            shaped = [b for b in images if shape_matches(b, aspect)]
            if not shaped:
                raise FlowError("changed", f"Flow hizo la imagen con otra forma ({image_size(images[0])}), "
                                f"no {aspect}")
            return shaped
        except FlowError:
            raise
        except Exception as exc:
            self._fail(f"{self.step}: {type(exc).__name__}")
