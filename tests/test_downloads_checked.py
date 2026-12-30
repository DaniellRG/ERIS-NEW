"""She reads only addresses of the internet, and installs only a checked version of herself."""
import hashlib
import http.server
import io
import json
import threading
import zipfile

import pytest

from core import updater
from core.security import safe_get as sg

INSIDE = ["http://127.0.0.1/", "http://localhost:8080/", "http://192.168.0.1/", "http://169.254.169.254/latest/", "http://[::1]/",
          "http://2130706433/", "file:///C:/Windows/win.ini", "ftp://example.com/", "http://", "http://[bad"]


@pytest.fixture
def server():
    """A small machine 'of the house' that counts who reads it."""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if self.path == "/go":
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/secret")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = b"secret" * (1 if self.path != "/big" else 1000)
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", seen
    httpd.shutdown()
    httpd.server_close()


@pytest.mark.parametrize("url", INSIDE)
def test_addresses_of_the_house_are_refused(url):
    with pytest.raises(sg.Refused):
        sg.safe_get(url)


@pytest.mark.parametrize("action", ["fetch", "extract", "links", "images", "text", "metadata", "batch", "js_render"])
def test_no_action_of_the_scraper_reads_the_house(server, monkeypatch, action):
    from actions import web_scraper as w
    monkeypatch.setattr(w, "_record_scrape", lambda *a: None)
    base, seen = server
    out = w.web_scraper({"action": action, "url": base + "/x", "urls": json.dumps([base + "/x"]), "selector": "p"})
    assert seen == [] and "secret" not in str(out)


def test_a_redirect_to_the_house_is_not_followed(server, monkeypatch):
    base, seen = server
    monkeypatch.setattr(sg, "check_ssrf", lambda url: "de casa" if url.endswith("/secret") else None)
    monkeypatch.setattr(sg, "is_private_ip", lambda ip: False)
    with pytest.raises(sg.Refused, match="de casa"):
        sg.safe_get(base + "/go")
    assert seen == ["/go"]


def test_a_name_that_changed_its_machine_is_noticed(server, monkeypatch):
    base, _ = server
    monkeypatch.setattr(sg, "check_ssrf", lambda url: None)  # when it was checked, it was of the internet
    monkeypatch.setattr("requests.utils.get_environ_proxies", lambda *a, **k: {})
    with pytest.raises(sg.Refused, match="red de casa"):
        sg.safe_get(base + "/secret")


def test_a_good_page_is_read_and_a_huge_one_is_cut(server, monkeypatch):
    base, _ = server
    monkeypatch.setattr(sg, "check_ssrf", lambda url: None)
    monkeypatch.setattr(sg, "is_private_ip", lambda ip: False)
    answer = sg.safe_get(base + "/ok")
    assert answer.status_code == 200 and answer.text == "secret" and answer.content == b"secret"
    with pytest.raises(sg.Refused, match="grande"):
        sg.safe_get(base + "/big", max_bytes=100)


# ── the updater ──

GOOD = "https://github.com/someone/eris/releases/download/v9/eris.zip"


def pack(files, links=()):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        for name, text in files.items():
            info = zipfile.ZipInfo(name)
            if name in links:
                info.external_attr = 0o120777 << 16
            z.writestr(info, text)
    return raw.getvalue()


@pytest.fixture
def her(tmp_path, monkeypatch):
    base = tmp_path / "eris"
    for name, text in {"core/version.py": "V=1\n", "main.py": "old\n", "memory/mine.json": "{}", ".git/config": "x"}.items():
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        (base / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(updater, "_BASE_DIR", base)
    monkeypatch.setattr(updater, "_get_repo", lambda: "someone/eris")
    monkeypatch.setattr(updater, "_is_busy", lambda: False)
    monkeypatch.setattr(updater, "_verify_integrity", lambda: [])
    web = {}

    class Answer(io.BytesIO):
        def __init__(self, url):
            super().__init__(web[url])
            self.url = web.get("end", "https://objects.githubusercontent.com/x")

        def geturl(self):
            return self.url

    def urlopen(request, timeout=0):
        url = getattr(request, "full_url", request)
        if url not in web:
            raise OSError("404")
        return Answer(url)
    monkeypatch.setattr(updater.urllib.request, "urlopen", urlopen)

    def publish(data, sha=True):
        web[GOOD] = data
        if sha:
            web[GOOD + ".sha256"] = (hashlib.sha256(data).hexdigest() + "  eris.zip").encode()
    return base, publish, web


NEW = {"eris/core/version.py": "V=2\n", "eris/main.py": "new\n", "eris/extra.py": "x\n", "eris/memory/mine.json": "stolen",
       "eris/Memory/mine.json": "stolen", "eris/.git/config": "evil", "eris/config/api_keys.json": "evil"}


def test_a_checked_version_is_installed(her):
    base, publish, _ = her
    publish(pack(NEW))
    ok, said = updater.apply_update(GOOD)
    assert ok, said
    assert (base / "main.py").read_text() == "new\n" and (base / "extra.py").exists()
    assert (base / "memory" / "mine.json").read_text() == "{}" and (base / ".git" / "config").read_text() == "x"
    assert not (base / "config").exists()


@pytest.mark.parametrize("wrong", ["no hash", "other hash", "github hash", "other end"])
def test_what_cannot_be_checked_is_not_installed(her, wrong):
    base, publish, web = her
    publish(pack(NEW), sha=wrong != "no hash")
    if wrong == "other hash":
        web[GOOD + ".sha256"] = b"0" * 64
    if wrong == "other end":
        web["end"] = "https://evil.com/x"
    ok, said = updater.apply_update(GOOD, sha256="1" * 64 if wrong == "github hash" else "")
    assert not ok, said
    assert (base / "main.py").read_text() == "old\n" and not (base / "extra.py").exists()


@pytest.mark.parametrize("url", ["http://github.com/someone/eris/releases/download/v9/eris.zip", "https://evil.com/eris.zip",
                                 "https://github.com/other/eris/releases/download/v9/eris.zip",
                                 "https://github.com@evil.com/someone/eris/releases/download/v9/eris.zip",
                                 "https://github.com/someone/eris/releases/download/../../../../other/x.zip",
                                 "https://github.com/someone/eris/archive/main.zip", "file:///C:/x.zip"])
def test_only_a_release_of_the_repo(her, url):
    base, _, web = her
    data = pack(NEW)
    web[url], web[url + ".sha256"] = data, hashlib.sha256(data).hexdigest().encode()
    assert not updater.apply_update(url)[0] and (base / "main.py").read_text() == "old\n"


@pytest.mark.parametrize("name", ["eris/../../out.py", "/out.py", "C:/out.py", "eris/..\\..\\out.py", "eris/link"])
def test_a_zip_never_leaves_its_folder(her, tmp_path, name):
    base, publish, _ = her
    publish(pack({**NEW, name: "evil"}, links=("eris/link",)))
    ok, said = updater.apply_update(GOOD)
    assert not ok and "sale de su carpeta" in said
    assert not list(tmp_path.rglob("out.py")) and (base / "main.py").read_text() == "old\n"


@pytest.mark.parametrize("how", ["integrity", "disk"])
def test_a_version_that_fails_is_undone(her, monkeypatch, how):
    base, publish, _ = her
    publish(pack(NEW))
    if how == "integrity":
        monkeypatch.setattr(updater, "_verify_integrity", lambda: ["main.py no compila"])
    else:
        real, target = updater.shutil.copy2, str(base / "main.py")

        def copy2(src, dst, **k):
            if str(dst) == target and "eris_update_" in str(src):
                raise OSError("disco lleno")
            return real(src, dst, **k)
        monkeypatch.setattr(updater.shutil, "copy2", copy2)
    ok, said = updater.apply_update(GOOD)
    assert not ok and "anterior" in said
    assert (base / "main.py").read_text() == "old\n" and (base / "core" / "version.py").read_text() == "V=1\n"
    assert not (base / "extra.py").exists()


def test_a_backup_name_is_only_a_name(her):
    assert not updater.rollback("../../x")[0]
