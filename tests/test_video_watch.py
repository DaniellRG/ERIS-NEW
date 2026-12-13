"""ERIS watches and listens to a video (odd/tasks/eris-agent-loop-and-video.md, S5)."""
import shutil
import subprocess

import pytest

import actions.video_analyzer as va

TIKTOK = "https://www.tiktok.com/@carlosai_/video/7705021385134935318"
SEGMENTS = [{"start": 0.5, "end": 2.0, "text": "Un chat te dice cómo se hace."},
            {"start": 3.0, "end": 5.5, "text": "Un agente lo hace."}]


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(va, "VIDEO_CACHE", tmp_path / "video_cache")
    monkeypatch.setattr(va, "HISTORY_FILE", tmp_path / "video_history.json")
    return tmp_path


@pytest.fixture(scope="module")
def sample_video(tmp_path_factory):
    """A real 6 s video with sound, made with the bundled ffmpeg."""
    path = tmp_path_factory.mktemp("media") / "sample.mp4"
    subprocess.run([va.FFMPEG_PATH, "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=6:size=320x240:rate=10",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-shortest",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-y", str(path)],
                   check=True, capture_output=True, timeout=120)
    return path


@pytest.fixture
def seen(monkeypatch, sample_video):
    """Patch the network and the models; keep the real frame extraction."""
    seen = {"info": [], "download": [], "transcribe": [], "vision": []}

    def info(url):
        seen["info"].append(url)
        return {"title": "Chat vs agente", "uploader": "carlosai_", "duration": 6, "description": ""}

    def download(url, workdir):
        seen["download"].append(url)
        target = workdir / "video.mp4"
        shutil.copy(sample_video, target)
        return target

    def transcribe(media, model_size="small"):
        seen["transcribe"].append((str(media), model_size))
        return list(SEGMENTS)

    def vision(parts):
        seen["vision"].append(parts)
        return "[00:01] Tarjeta CHAT. [00:04] Tarjeta AGENTE.", None

    monkeypatch.setattr(va, "_get_video_info", info)
    monkeypatch.setattr(va, "_download_video", download)
    monkeypatch.setattr(va, "_transcribe_segments", transcribe)
    monkeypatch.setattr(va, "_gemini_vision", vision)
    return seen


# ── any link, not only YouTube ─────────────────────────────────────────────────

def test_tiktok_link_is_used_as_given(store, seen):
    out = va.video_analyzer({"action": "info", "url": TIKTOK})
    assert seen["info"] == [TIKTOK]
    assert "Chat vs agente" in out


def test_youtube_link_keeps_its_canonical_url(store, seen):
    va.video_analyzer({"action": "info", "url": "https://youtu.be/dQw4w9WgXcQ"})
    assert seen["info"] == ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"]


def test_text_that_is_not_a_link_is_rejected(store, seen):
    out = va.video_analyzer({"action": "info", "url": "un video de gatos"})
    assert out.startswith("Error") and seen["info"] == []


# ── watch: hears (transcript with times) and sees (frames to vision) ───────────

def test_watch_a_link_hears_and_sees(store, seen):
    out = va.video_analyzer({"action": "watch", "url": TIKTOK})
    assert seen["download"] == [TIKTOK]
    parts = seen["vision"][0]
    images = [p for p in parts if "inline_data" in p]
    assert len(images) == 2
    text = " ".join(p.get("text", "") for p in parts)
    assert "[00:00] Un chat te dice cómo se hace." in text and "[00:03] Un agente lo hace." in text
    assert "Lo que se escucha" in out and "Un agente lo hace." in out
    assert "Lo que se ve" in out and "Tarjeta AGENTE" in out
    workdir = next((store / "video_cache").glob("*/watch"))
    assert (workdir / "summary.md").read_text("utf-8") .count("Tarjeta AGENTE") == 1
    assert "[00:03] Un agente lo hace." in (workdir / "transcript.txt").read_text("utf-8")
    assert len(list((workdir / "frames").glob("*.jpg"))) == 2
    assert not (workdir / "video.mp4").exists()


def test_watch_without_vision_still_gives_transcript_and_frames(store, seen, monkeypatch):
    monkeypatch.setattr(va, "_gemini_vision", lambda parts: (None, "Gemini API key no configurada"))
    out = va.video_analyzer({"action": "watch", "url": TIKTOK})
    assert "Un agente lo hace." in out
    assert "Visión no disponible: Gemini API key no configurada" in out
    assert "frames" in out


def test_watch_a_local_file_does_not_download(store, seen, sample_video):
    out = va.video_analyzer({"action": "watch", "file": str(sample_video)})
    assert seen["download"] == [] and seen["info"] == []
    assert seen["transcribe"][0][0] == str(sample_video)
    assert "Tarjeta CHAT" in out
    assert sample_video.exists()


def test_watch_reports_a_failed_download(store, seen, monkeypatch):
    monkeypatch.setattr(va, "_download_video", lambda url, workdir: "Error: video privado")
    out = va.video_analyzer({"action": "watch", "url": TIKTOK})
    assert out.startswith("Error") and "video privado" in out
    assert seen["vision"] == []


def test_frames_are_spread_over_the_video():
    times = va._frame_times(57)
    assert len(times) == 12
    assert times == sorted(times) and 0 < times[0] and times[-1] < 57
    assert len(va._frame_times(4)) == 1
    assert va._frame_times(0) == [0.0]


# ── the existing local analysis keeps working through the shared vision call ──

def test_local_action_still_sends_frames_to_vision(store, seen, sample_video):
    out = va.video_analyzer({"action": "local", "file": str(sample_video)})
    assert "AI Analysis" in out and "Tarjeta CHAT" in out
    assert any("inline_data" in p for p in seen["vision"][0])


@pytest.mark.parametrize("value, kept", [(True, True), ("true", True), ("false", False), ("0", False)])
def test_keep_video_reads_text_values(store, seen, value, kept):
    va.video_analyzer({"action": "watch", "url": TIKTOK, "keep_video": value})
    workdir = next((store / "video_cache").glob("*/watch"))
    assert (workdir / "video.mp4").exists() is kept


# ── vision walks the model chain when a model is busy or unavailable ──────────

class _Resp:
    def __init__(self, status, text=""):
        self.status_code = status
        self._text = text

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self._text}]}}]}


@pytest.fixture
def vision_http(monkeypatch):
    import requests

    import core.model_config as mc
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "get_gemini_key", lambda: "test-key")
    monkeypatch.setattr(mc, "chain", lambda role: ["m1", "m2", "m3"])
    calls = []

    def script(*replies):
        it = iter(replies)

        def post(url, json=None, timeout=None, headers=None):
            calls.append({"url": url, "headers": headers})
            return next(it)
        monkeypatch.setattr(requests, "post", post)
    return calls, script


@pytest.mark.parametrize("busy", [503, 429, 404, 500])
def test_vision_falls_to_the_next_model(vision_http, busy):
    calls, script = vision_http
    script(_Resp(busy), _Resp(200, "Se ve una tarjeta"))
    assert va._gemini_vision([{"text": "x"}]) == ("Se ve una tarjeta", None)
    assert ["m1" in calls[0]["url"], "m2" in calls[1]["url"]] == [True, True]


def test_vision_bad_request_does_not_try_other_models(vision_http):
    calls, script = vision_http
    script(_Resp(400))
    answer, why = va._gemini_vision([{"text": "x"}])
    assert answer is None and "400" in why and len(calls) == 1


def test_vision_reports_when_every_model_failed(vision_http):
    calls, script = vision_http
    script(_Resp(503), _Resp(503), _Resp(429))
    answer, why = va._gemini_vision([{"text": "x"}])
    assert answer is None and "m1" in why and "m3" in why and len(calls) == 3


def test_vision_key_travels_in_a_header_not_the_url(vision_http):
    calls, script = vision_http
    script(_Resp(200, "ok"))
    va._gemini_vision([{"text": "x"}])
    assert "test-key" not in calls[0]["url"]
    assert calls[0]["headers"] == {"x-goog-api-key": "test-key"}


# ── verifier advisories (L5) ───────────────────────────────────────────────────

def test_info_without_duration_does_not_crash(store, monkeypatch):
    monkeypatch.setattr(va, "_get_video_info", lambda url: {"title": "Clip", "duration": None})
    out = va.video_analyzer({"action": "info", "url": TIKTOK})
    assert "Clip" in out and "0:00" in out


def test_watch_ignores_leftovers_of_a_failed_download(store, seen, monkeypatch, sample_video):
    key, _ = va._video_ref(TIKTOK)
    workdir = store / "video_cache" / key / "watch"
    workdir.mkdir(parents=True)
    (workdir / "video.f137.mp4").write_bytes(b"broken fragment")

    def download(url, wd):
        assert not list(wd.glob("video.*")), "leftovers must be cleared before downloading"
        target = wd / "video.mp4"
        shutil.copy(sample_video, target)
        return target
    monkeypatch.setattr(va, "_download_video", download)
    out = va.video_analyzer({"action": "watch", "url": TIKTOK})
    assert "Tarjeta CHAT" in out


# ── the `local` action keeps its original messages (review R3-001) ────────────

def test_local_without_key_keeps_its_message(store, sample_video, monkeypatch):
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "get_gemini_key", lambda: "")
    out = va.video_analyzer({"action": "local", "file": str(sample_video)})
    assert "Gemini API key not configured. Showing frames only." in out


def test_local_empty_answer_keeps_its_message(store, sample_video, vision_http):
    calls, script = vision_http
    script(_Resp(200, ""))
    out = va.video_analyzer({"action": "local", "file": str(sample_video)})
    assert "Gemini returned empty response." in out


def test_local_without_gemini_modules_keeps_its_message(store, sample_video, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "memory.config_manager", None)
    out = va.video_analyzer({"action": "local", "file": str(sample_video)})
    assert "Could not import Gemini modules. Frame extraction only." in out


def test_local_answer_without_candidates_keeps_its_message(store, sample_video, vision_http, monkeypatch):
    import requests
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "get_gemini_key", lambda: "k")

    class NoCandidates(_Resp):
        def json(self):
            return {"promptFeedback": {"blockReason": "SAFETY"}}
    monkeypatch.setattr(requests, "post", lambda *a, **k: NoCandidates(200))
    out = va.video_analyzer({"action": "local", "file": str(sample_video)})
    assert "Gemini error:" in out and "SAFETY" in out
