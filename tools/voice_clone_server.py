"""Local voice server for ERIS's cloned voice (Qwen3-TTS via faster-qwen3-tts).

Runs in its own environment (the one with CUDA torch and faster-qwen3-tts),
started by core/voice_clone_client.ensure_server(). Only the standard library is
imported at module level, so tests can load it with a fake engine.

    POST /speak  {"text": "..."}  -> 200 raw PCM int16 mono 24 kHz, streamed as generated
    GET  /health                  -> {"ok": true, "ready": bool}

Binds 127.0.0.1 only. /speak needs the per-launch token in X-ERIS-Voice-Token,
a JSON body, and no Origin header (a browser page cannot make ERIS talk).
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SAMPLE_RATE = 24000
MAX_TEXT_CHARS = 2000
MAX_BODY_BYTES = 16384


def build_server(engine, token: str, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    """HTTP server around an engine with `.ready` and `.stream(text) -> iterable of PCM bytes`."""
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, fmt, *args):  # keep the console quiet
            pass

        def _json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != "/health":
                return self._json(404, {"error": "not found"})
            health = {"ok": True, "ready": bool(engine.ready), "pid": os.getpid(), "ppid": os.getppid()}
            if getattr(engine, "error", None):
                health["error"] = str(engine.error)
            self._json(200, health)

        def do_POST(self):
            # Read before any refusal: closing with unread bytes cuts the connection on Windows
            # and the caller never sees the answer.
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            body = self.rfile.read(length) if 0 < length <= MAX_BODY_BYTES else b""
            if self.path != "/speak":
                return self._json(404, {"error": "not found"})
            if self.headers.get("Origin"):
                return self._json(403, {"error": "browser requests are not allowed"})
            if not hmac.compare_digest(self.headers.get("X-ERIS-Voice-Token", ""), token):
                return self._json(401, {"error": "bad token"})
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                return self._json(415, {"error": "application/json required"})
            if not 0 < length <= MAX_BODY_BYTES:
                return self._json(400, {"error": "bad body size"})
            try:
                text = json.loads(body).get("text")
            except Exception:
                return self._json(400, {"error": "invalid json"})
            if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
                return self._json(400, {"error": f"text must be 1-{MAX_TEXT_CHARS} characters"})
            if not engine.ready:
                return self._json(503, {"error": "voice model still loading"})
            with lock:  # one GPU, one utterance at a time
                chunks = iter(engine.stream(text.strip()))
                try:
                    first = next(chunks, b"")
                except Exception as exc:
                    return self._json(500, {"error": f"synthesis failed: {type(exc).__name__}"})
                self.send_response(200)
                self.send_header("Content-Type", f"audio/L16; rate={SAMPLE_RATE}; channels=1")
                self.end_headers()
                try:
                    if first:
                        self.wfile.write(first)
                    for chunk in chunks:
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass  # ERIS stopped listening (interrupted reply)
                except Exception as exc:
                    print(f"[voice] synthesis stopped: {exc}", file=sys.stderr, flush=True)

    return ThreadingHTTPServer((host, port), Handler)


class QwenCloneEngine:
    """faster-qwen3-tts with a fixed reference voice. Loads in the background."""

    def __init__(self, ref_audio: str, ref_text: str, language: str, model_id: str):
        self.ready = False
        self.error = None
        self._args = (ref_audio, ref_text, language, model_id)
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        try:
            from faster_qwen3_tts import FasterQwen3TTS  # only in the voice environment
            self._model = FasterQwen3TTS.from_pretrained(self._args[3])
            for _ in self._gen("Hola, ya estoy lista."):  # capture CUDA graphs, cache the voice
                pass
        except Exception as exc:  # /health reports it; ERIS keeps using Edge
            self.error = f"{type(exc).__name__}: {exc}"[:300]
            print(f"[voice] model failed to load: {self.error}", file=sys.stderr, flush=True)
            return
        self.ready = True
        print("[voice] ready", flush=True)

    def _gen(self, text):
        ref_audio, ref_text, language, _ = self._args
        return self._model.generate_voice_clone_streaming(
            text=text, language=language, ref_audio=ref_audio, ref_text=ref_text, chunk_size=8)

    def stream(self, text):
        import numpy as np
        for chunk, _sr, _timing in self._gen(text):
            audio = np.clip(np.asarray(chunk, dtype=np.float32).reshape(-1), -1.0, 1.0)
            yield (audio * 32767.0).astype("<i2").tobytes()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ref-audio", required=True)
    parser.add_argument("--ref-text", required=True)
    parser.add_argument("--language", default="Spanish")
    parser.add_argument("--model", default="Qwen/Qwen3-TTS-12Hz-0.6B-Base")
    parser.add_argument("--port", type=int, default=8771)
    args = parser.parse_args()
    token = os.environ.get("ERIS_VOICE_TOKEN", "")
    if len(token) < 32:
        print("[voice] ERIS_VOICE_TOKEN missing", file=sys.stderr)
        return 2
    engine = QwenCloneEngine(args.ref_audio, args.ref_text, args.language, args.model)
    server = build_server(engine, token, port=args.port)
    print(f"[voice] listening on 127.0.0.1:{args.port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
