"""
core/speech/__init__.py — Reconocimiento de voz (STT) para ERIS.

Modelo: OpenJarvis core/speech/. Proporciona backends de speech-to-text
para que Eris pueda escuchar y transcribir audio, complementando el TTS
existente.

Incluye:
  * STTBackend: interfaz base
  * FasterWhisperSTT: backend local rápido (faster-whisper)
  * OpenAIWhisperSTT: backend local (openai-whisper)
  * DeepgramSTT: backend en la nube (Deepgram API)
  * VoiceIO: utilidades de captura y reproducción de audio

Uso típico:
    from core.speech import FasterWhisperSTT
    stt = FasterWhisperSTT(model_size="base", language="es")
    texto = stt.transcribe("audio.wav")
"""

from core.speech.stt import STTBackend, STTResult
from core.speech.faster_whisper import FasterWhisperSTT
from core.speech.openai_whisper import OpenAIWhisperSTT
from core.speech.deepgram import DeepgramSTT
from core.speech.voice_io import VoiceIO, AudioChunk

__all__ = [
    "STTBackend",
    "STTResult",
    "FasterWhisperSTT",
    "OpenAIWhisperSTT",
    "DeepgramSTT",
    "VoiceIO",
    "AudioChunk",
]
