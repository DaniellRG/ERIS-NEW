import sys
sys.path.insert(0, '.')
import traceback

try:
    import main
    print("Eris importado correctamente")
    
    # Intentar ejecutar main.main()
    print("Ejecutando main.main()...")
    main.main()
    print("main.main() completado")
except SystemExit as e:
    print(f"SystemExit: {e}")
except Exception as e:
    print(f"Error: {e}")
    traceback.print_exc()