import urllib.request
import json

try:
    req = urllib.request.Request('http://127.0.0.1:17493/profiles')
    with urllib.request.urlopen(req, timeout=5) as resp:
        data = resp.read().decode('utf-8')
    print('VoiceBox ESTA CORRIENDO en el puerto 17493')
    print('Perfiles de voz disponibles:')
    profiles = json.loads(data)
    for p in profiles:
        pid = p.get('id', 'sin ID')
        pname = p.get('name', 'sin nombre')
        print(f'  - {pname} (ID: {pid[:8]}...)')
except Exception as e:
    print('VoiceBox NO esta corriendo en el puerto 17493')
    print(f'Error: {e}')
    print()
    print('Para que Eris hable con tu voz, necesitas:')
    print('1. Abrir la aplicacion VoiceBox en tu computadora')
    print('2. Asegurarte de que este escuchando en el puerto 17493')