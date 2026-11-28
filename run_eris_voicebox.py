import sys
sys.path.insert(0, '.')

# Importar QtWebEngineWidgets ANTES de crear QApplication (requerido por PyQt6)
from PyQt6.QtWebEngineWidgets import QWebEngineView

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer

print("Iniciando Eris con voz de VoiceBox...")

# Crear aplicación Qt
app = QApplication(sys.argv)

# Importar y crear la ventana principal de Eris
from main import ErisUI
win = ErisUI()
win.show()

print("Eris se ha iniciado correctamente con voz de VoiceBox")
print("Configuración:")
print("  - Backend TTS: voicebox")
print("  - Voz: voz Eris (8e88fd71-3700-4d31-a8ce-89e5cf499331)")
print("  - URL: http://127.0.0.1:17493")
print("")
print("Eris está ejecutándose. Cierra la ventana para salir.")

# Ejecutar el bucle de eventos
sys.exit(app.exec())