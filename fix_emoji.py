import sys
sys.path.insert(0, '.')

# Leer el archivo
with open('core/tts_engine.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Reemplazar el emoji de advertencia por [!]
content = content.replace('⚠️', '[!]')

# Escribir de vuelta
with open('core/tts_engine.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("Reemplazo completado")