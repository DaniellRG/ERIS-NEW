import sys
sys.path.insert(0, '.')

from PyQt6.QtWidgets import QApplication
from PyQt6.QtWebEngineWidgets import QWebEngineView

# Crear aplicacion Qt
app = QApplication(sys.argv)

# Importar y crear la ventana principal de Eris
from main import ErisUI
win = ErisUI()
win.show()

print("Eris se ha iniciado correctamente")
print("Configuracion de voz:")
print("  - Backend TTS: voicebox")
print(f"  - Voz: voz Eris (8e88fd71-3700-4d31-a8ce-89e5cf499331)")
print("  - URL VoiceBox: http://127.0.0.1:17493")
print("")
print("Eris esta ejecutandose. Cierra la ventana para salir.")

sys.exit(app.exec())