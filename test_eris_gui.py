import sys
sys.path.insert(0, '.')
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer
from main import ErisUI

print("Iniciando Eris...")
app = QApplication(sys.argv)
win = ErisUI()
# ErisUI usa .root para la ventana principal
if hasattr(win, 'root'):
    win.root.deiconify()  # Mostrar la ventana
    win.root.lift()       # Traer al frente
    win.root.focus_force()
print("Eris GUI iniciado correctamente")
print("Configuracion de voz:")
print("  - Backend TTS: voicebox")
print("  - Voz: voz Eris (8e88fd71-3700-4d31-a8ce-89e5cf499331)")
print("  - URL VoiceBox: http://127.0.0.1:17493")
print("")
print("La ventana se cerrara automaticamente en 5 segundos para probar el inicio.")

QTimer.singleShot(5000, app.quit)
sys.exit(app.exec())