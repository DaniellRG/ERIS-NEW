import sys
sys.path.insert(0, '.')
import traceback

try:
    import main
    print('OK: main importado')
    
    # Intentar ejecutar main.main()
    print('Ejecutando main.main()...')
    try:
        main.main()
        print('main.main() completado')
    except Exception as e:
        print(f'ERROR en main.main(): {e}')
        traceback.print_exc()
except Exception as e:
    print(f'Error al importar main: {e}')
    traceback.print_exc()