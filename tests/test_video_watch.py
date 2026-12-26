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
    monkeypatch.setattr(va, "_ocr_frame", lambda path: "")  # Windows OCR is tested below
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


@pytest.fixture(params=["watch", "grounding"])
def eye(request):
    """Both ways she looks at an image: describing it and deciding a click."""
    from core import screen_grounding as sg
    return va._gemini_vision_remote if request.param == "watch" else sg._ask_gemini


def test_a_vision_model_that_hangs_hands_the_turn_on_and_rests(vision_http, eye, monkeypatch):
    import requests
    calls = []

    def post(url, json=None, timeout=None, headers=None):
        calls.append(url)
        if "m1" in url:
            raise requests.exceptions.ReadTimeout("slow")
        return _Resp(200, "ok")
    monkeypatch.setattr(requests, "post", post)
    assert eye([{"text": "x"}]) == ("ok", None)
    assert eye([{"text": "x"}]) == ("ok", None)
    assert ["m1" in c for c in calls] == [True, False, False]


def test_a_busy_vision_model_is_not_asked_again_at_once(vision_http, eye):
    calls, script = vision_http
    script(_Resp(503), _Resp(200, "uno"), _Resp(200, "dos"))
    assert eye([{"text": "x"}]) == ("uno", None)
    assert eye([{"text": "x"}]) == ("dos", None)
    assert ["m1" in c["url"] for c in calls] == [True, False, False]


def test_with_every_vision_model_resting_nobody_is_asked(vision_http, eye):
    calls, script = vision_http
    script(_Resp(503), _Resp(503), _Resp(429))
    eye([{"text": "x"}])
    answer, why = eye([{"text": "x"}])
    assert answer is None and "ningún modelo de visión" in why and len(calls) == 3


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


# ── scene cuts and on-screen text (eris-foundations S8) ───────────────────────

def test_frames_follow_the_scene_cuts():
    times = va._pick_times(60, cuts=[7.0, 21.5, 40.0], max_frames=6)
    assert len(times) == 6 and times == sorted(times)
    for cut in (7.0, 21.5, 40.0):
        assert any(cut < t <= cut + 1.0 for t in times)  # just after each cut
    assert all(abs(a - b) >= 1.5 for a, b in zip(times, times[1:]))


def test_many_cuts_are_thinned_to_the_limit():
    cuts = [i * 2.0 for i in range(1, 40)]
    times = va._pick_times(80, cuts=cuts, max_frames=12)
    assert len(times) == 12 and times == sorted(times)
    assert times[0] < 10 and times[-1] > 70  # spread over the whole video


def test_without_cuts_the_frames_stay_spread():
    assert va._pick_times(57, cuts=[], max_frames=12) == va._frame_times(57)


def test_scene_cuts_come_from_ffmpeg(tmp_path):
    """A clip that jumps from black to white at 2 s has one cut there."""
    clip = tmp_path / "cut.mp4"
    subprocess.run([va.FFMPEG_PATH, "-v", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=160x120:d=2:r=10",
                    "-f", "lavfi", "-i", "color=c=white:s=160x120:d=2:r=10",
                    "-filter_complex", "[0][1]concat=n=2:v=1", "-pix_fmt", "yuv420p", "-y", str(clip)],
                   check=True, capture_output=True, timeout=120)
    cuts = va._scene_cuts(clip)
    assert len(cuts) == 1 and 1.8 <= cuts[0] <= 2.2


def test_on_screen_text_reaches_vision_and_the_answer(store, seen, monkeypatch):
    texts = iter(["PASO 1: instalar", "PASO 2: configurar"])  # the sample gives 2 frames
    monkeypatch.setattr(va, "_ocr_frame", lambda path: next(texts, ""))
    out = va.video_analyzer({"action": "watch", "url": TIKTOK})
    sent = " ".join(p.get("text", "") for p in seen["vision"][0])
    assert "PASO 1: instalar" in sent and "PASO 2: configurar" in sent
    assert "Texto en pantalla (2)" in out


def test_the_same_text_on_two_frames_is_listed_once(store, seen, monkeypatch):
    monkeypatch.setattr(va, "_ocr_frame", lambda path: "PASO 1: instalar")
    out = va.video_analyzer({"action": "watch", "url": TIKTOK})
    assert "Texto en pantalla (1)" in out and out.count("PASO 1: instalar") == 1


def test_ocr_can_be_turned_off(store, seen, monkeypatch):
    called = []
    monkeypatch.setattr(va, "_ocr_frame", lambda path: called.append(path) or "X")
    va.video_analyzer({"action": "watch", "url": TIKTOK, "ocr": "false"})
    assert called == []


def test_ocr_frame_uses_the_windows_reader(monkeypatch, tmp_path):
    import actions.ocr_reader as ocr
    monkeypatch.setattr(ocr, "_ocr_image", lambda path: {"text": "  Hola   mundo \n"})
    assert va._ocr_frame(tmp_path / "f.jpg") == "Hola mundo"
    monkeypatch.setattr(ocr, "_ocr_image", lambda path: (_ for _ in ()).throw(OSError("x")))
    assert va._ocr_frame(tmp_path / "f.jpg") == ""
