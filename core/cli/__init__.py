"""
core/cli/__init__.py — CLI completo para ERIS.

Proporciona una interfaz de línea de comandos con 40+ subcomandos para
administrar, diagnosticar y operar Eris desde la terminal.

Modelo: OpenJarvis core/cli/.

Uso típico:
    python -m core.cli doctor
    python -m core.cli scan
    python -m core.cli chat "Hola Eris"
    python -m core.cli config --set tts_backend voicebox
"""

from core.cli.main import CLI, main

__all__ = ["CLI", "main"]
