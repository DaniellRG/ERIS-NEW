"""
core/sandbox/__init__.py — Ejecución aislada (sandbox) para ERIS.

Proporciona un entorno de ejecución aislado para código no confiable,
incluyendo soporte WASM, control de montaje de sistemas de archivos y
ejecución con restricciones.

Modelo: OpenJarvis core/sandbox/.

Incluye:
  * SandboxRunner: ejecutor de código aislado
  * MountSecurity: control de montaje de sistemas de archivos
  * WasmRunner: ejecutor de módulos WebAssembly

Uso típico:
    from core.sandbox import SandboxRunner
    runner = SandboxRunner()
    result = runner.run_code('print("Hola desde sandbox")', language='python')
    print(result.output)
"""

from core.sandbox.runner import SandboxRunner, SandboxResult
from core.sandbox.mount_security import MountSecurity, MountPolicy
from core.sandbox.wasm_runner import WasmRunner, WasmModule

__all__ = [
    "SandboxRunner",
    "SandboxResult",
    "MountSecurity",
    "MountPolicy",
    "WasmRunner",
    "WasmModule",
]
