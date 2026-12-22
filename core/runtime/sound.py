"""sounddevice, or None without PortAudio; moved verbatim from main.py (T4 slice 4)."""
try:
    import sounddevice as sd
except Exception as e:  # ImportError, OSError, or PortAudioError when no sound server runs
    sd = None
    print(f"[AUDIO] sounddevice disabled: {e}")
