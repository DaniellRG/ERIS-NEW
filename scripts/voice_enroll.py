"""Teach ERIS the owner's voice so the cascade voice ignores the TV and other people.

Run it once from the repo root:  .venv\\Scripts\\python.exe scripts\\voice_enroll.py
It records three phrases with the same microphone ERIS listens with
(``mic_device``), saves the averaged speaker profile to
``data/voice_profiles/owner.json`` (never committed) and downloads the speaker
model the first time. ERIS picks the new profile up without a restart.
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from core import speaker_gate  # noqa: E402
from core.audio_config import mic_opened_rate, resample_int16, resolve_mic  # noqa: E402

MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/"
             "speaker-recongition-models/" + speaker_gate.MODEL_PATH.name)
SECONDS = 5
PHRASES = (
    "Eris, hoy quiero que me ayudes a organizar el día y a revisar mis pendientes.",
    "Me gusta programar de noche, con música tranquila y un buen café al lado.",
    "Eris, abrí el navegador y buscá el clima para mañana en mi ciudad.",
)


def ensure_model() -> None:
    path = speaker_gate.MODEL_PATH
    if path.exists():
        return
    print("Descargando el modelo de voz (28 MB, solo la primera vez)...")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    urllib.request.urlretrieve(MODEL_URL, tmp)
    tmp.replace(path)


def record(seconds: float) -> bytes:
    import sounddevice as sd
    try:
        device = resolve_mic()
    except Exception:
        device = None
    rate = mic_opened_rate() if device is not None else speaker_gate.SAMPLE_RATE
    audio = sd.rec(int(seconds * rate), samplerate=rate, channels=1, dtype="int16", device=device)
    sd.wait()
    data = resample_int16(audio, rate, speaker_gate.SAMPLE_RATE)
    return np.asarray(data, dtype=np.int16).reshape(-1).tobytes()


def main() -> int:
    ensure_model()
    print("Voy a aprender tu voz. Hablá normal, como le hablás a Eris.")
    samples = []
    for i, phrase in enumerate(PHRASES, 1):
        input(f"\n[{i}/{len(PHRASES)}] Presioná Enter y leé en voz alta:\n  \"{phrase}\"")
        print(f"Grabando {SECONDS} segundos...")
        pcm = record(SECONDS)
        level = float(np.sqrt(np.mean(speaker_gate.pcm_to_float(pcm) ** 2)))
        if level < 0.005:
            print("No se escuchó casi nada; revisá el micrófono y volvé a correr el script.")
            return 1
        samples.append(pcm)
    result = speaker_gate.OwnerVoice().enroll(samples)
    if not result["ok"]:
        print(result["error"])
        return 1
    print(f"\nListo: perfil guardado ({result['samples']} grabaciones, "
          f"parecido entre ellas {result['consistency']}).")
    if result["consistency"] < 0.5:
        print("Las grabaciones salieron distintas entre sí; si Eris no te reconoce, repetilo.")
    print("Desde ahora Eris ignora las voces que no son la tuya.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
