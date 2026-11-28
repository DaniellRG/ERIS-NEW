import sys
sys.path.insert(0, '.')

print('Paso 1: Importando main...')
try:
    import main
    print('OK: main importado')
except Exception as e:
    print(f'Error al importar main: {e}')
    sys.exit(1)

print('Paso 2: Inicializando Eris...')
try:
    from core.controller import get_shared_context
    sc = get_shared_context()
    print('OK: shared_context cargado')
except Exception as e:
    print(f'Error en shared_context: {e}')

print('Paso 3: Iniciando aplicación GUI...')
try:
    from PyQt6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    print('OK: QApplication creado')
except Exception as e:
    print(f'Error al crear QApplication: {e}')
    sys.exit(1)

print('Paso 4: Creando ventana principal...')
try:
    from main import main as main_func
    print('OK: main funcion importada')
except Exception as e:
    print(f'Error al importar main.main: {e}')
    sys.exit(1)

print('Todos los pasos completados exitosamente')