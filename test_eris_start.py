import sys
sys.path.insert(0, '.')
print('Importando core.events...')
from core.events import EventBus
print('OK: core.events')

print('Importando core.tts_engine...')
from core.tts_engine import synthesize
print('OK: core.tts_engine')

print('Importando core.audio_config...')
from core.audio_config import get_config
cfg = get_config()
print(f'OK: core.audio_config - backend={cfg.get("tts_backend")}')
print(f'tts_voice: {cfg.get("tts_voice")}')

print('Importando core.controller...')
from core.controller import get_shared_context
sc = get_shared_context()
print('OK: core.controller')

print('Todo OK - todos los modulos importan correctamente')