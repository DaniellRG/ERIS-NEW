import sys
sys.path.insert(0, '.')
from core.audio_config import get_config
cfg = get_config()
print("=== CONFIGURACIÓN ACTUAL ===")
print(f"tts_backend: {cfg.get('tts_backend')}")
print(f"tts_voice: {cfg.get('tts_voice')}")
print(f"voicebox_api_url: {cfg.get('voicebox_api_url')}")
print()
print("Configuración completa de voz:")
for k, v in cfg.items():
    if 'tts' in k.lower() or 'voice' in k.lower() or 'audio' in k.lower():
        print(f"  {k}: {v}")