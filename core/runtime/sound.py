"""sounddevice, or None without PortAudio; moved verbatim from main.py (T4 slice 4)."""
try:
    import sounddevice as sd
except (ImportError, OSError):
    sd = None
    print("[AUDIO] sounddevice disabled (no PortAudio): PortAudio library not found")
