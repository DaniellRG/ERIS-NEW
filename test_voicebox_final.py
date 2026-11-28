import sys
import asyncio
sys.path.insert(0, '.')
from core.audio_config import get_config
from core.tts_engine import synthesize

# Verificar configuración
cfg = get_config()
print("=== CONFIGURACIÓN DE VOZ ===")
print(f"tts_backend: {cfg.get('tts_backend')}")
print(f"tts_voice: {cfg.get('tts_voice')}")
print(f"voicebox_api_url: {cfg.get('voicebox_api_url')}")
print()

# Probar síntesis de voz con VoiceBox
print("Probando síntesis de voz con VoiceBox...")
try:
    pcm = asyncio.run(synthesize("Hola, soy Eris hablando con mi voz clonada de VoiceBox.", backend='voicebox', voice='8e88fd71-3700-4d31-a8ce-89e5cf499331'))
    if pcm:
        print(f"¡ÉXITO! Se generaron {len(pcm)} bytes de audio PCM")
        print(f"Duración aproximada: {len(pcm) / (24000 * 2):.2f} segundos")
        print()
        print("Tu voz de VoiceBox está configurada correctamente en Eris.")
    else:
        print("ERROR: No se generó audio")
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()