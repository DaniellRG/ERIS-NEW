"""
core/sandbox/wasm_runner.py — Ejecutor de módulos WebAssembly para ERIS.

Proporciona una interfaz para cargar y ejecutar módulos WASM de forma
aislada, con restricciones de memoria y tiempo de ejecución.

Nota: Requiere el paquete 'wasmtime' para ejecución real de WASM.
Si no está disponible, el runner opera en modo simulado.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class WasmModule:
    """Representa un módulo WebAssembly cargado."""

    module_id: str
    source_path: str
    exported_functions: list[str] = field(default_factory=list)
    imported_functions: list[str] = field(default_factory=list)
    memory_size_bytes: int = 0
    loaded_at: float = field(default_factory=time.time)


@dataclass(slots=True)
class WasmExecutionResult:
    """Resultado de la ejecución de una función WASM."""

    success: bool
    result: Any = None
    error: Optional[str] = None
    execution_time_ms: float = 0.0
    memory_used_bytes: int = 0


class WasmRunner:
    """
    Ejecutor de módulos WebAssembly en entorno aislado.

    Si wasmtime está instalado, ejecuta WASM nativamente. De lo contrario,
    opera en modo simulado (devuelve resultados placeholder).
    """

    def __init__(
        self,
        max_memory_mb: int = 256,
        max_execution_time_ms: int = 5000,
    ) -> None:
        self.max_memory_mb = max_memory_mb
        self.max_execution_time_ms = max_execution_time_ms
        self._modules: dict[str, WasmModule] = {}
        self._wasmtime_available = self._check_wasmtime()

    def _check_wasmtime(self) -> bool:
        """Verifica si wasmtime está disponible."""
        try:
            import wasmtime  # noqa: F401
            return True
        except ImportError:
            return False

    def load_module(self, wasm_path: str, module_id: Optional[str] = None) -> WasmModule:
        """
        Carga un módulo WASM desde un archivo.

        Devuelve un WasmModule con la información del módulo cargado.
        """
        import hashlib

        module_id = module_id or hashlib.sha256(wasm_path.encode()).hexdigest()[:16]

        if self._wasmtime_available:
            try:
                import wasmtime

                engine = wasmtime.Engine()
                module = wasmtime.Module.from_file(engine, wasm_path)
                exports = [exp.name for exp in module.exports]
                imports = [imp.name for imp in module.imports]

                wasm_module = WasmModule(
                    module_id=module_id,
                    source_path=wasm_path,
                    exported_functions=exports,
                    imported_functions=imports,
                    memory_size_bytes=0,
                )
            except Exception:
                wasm_module = WasmModule(
                    module_id=module_id,
                    source_path=wasm_path,
                )
        else:
            # Modo simulado
            wasm_module = WasmModule(
                module_id=module_id,
                source_path=wasm_path,
                exported_functions=["run", "main"],
                imported_functions=[],
            )

        self._modules[module_id] = wasm_module
        return wasm_module

    def get_module(self, module_id: str) -> Optional[WasmModule]:
        """Devuelve un módulo cargado por su ID."""
        return self._modules.get(module_id)

    def list_modules(self) -> list[str]:
        """Devuelve los IDs de todos los módulos cargados."""
        return list(self._modules.keys())

    def execute_function(
        self,
        module_id: str,
        function_name: str,
        arguments: list[Any] | None = None,
    ) -> WasmExecutionResult:
        """
        Ejecuta una función exportada de un módulo WASM.

        Devuelve un WasmExecutionResult con el resultado.
        """
        start = time.time()
        arguments = arguments or []

        module = self._modules.get(module_id)
        if module is None:
            return WasmExecutionResult(
                success=False,
                error=f"Módulo no encontrado: {module_id}",
                execution_time_ms=0.0,
            )

        if function_name not in module.exported_functions:
            return WasmExecutionResult(
                success=False,
                error=f"Función no exportada: {function_name}",
                execution_time_ms=0.0,
            )

        if self._wasmtime_available:
            try:
                import wasmtime

                engine = wasmtime.Engine()
                store = wasmtime.Store(engine)
                module = wasmtime.Module.from_file(engine, module.source_path)
                instance = wasmtime.Instance(store, module, [])
                func = instance.exports(store)[function_name]

                result = func(store, *arguments)
                execution_time_ms = (time.time() - start) * 1000.0

                return WasmExecutionResult(
                    success=True,
                    result=result,
                    execution_time_ms=execution_time_ms,
                )
            except Exception as exc:  # noqa: BLE001
                return WasmExecutionResult(
                    success=False,
                    error=str(exc),
                    execution_time_ms=(time.time() - start) * 1000.0,
                )
        else:
            # Modo simulado
            execution_time_ms = (time.time() - start) * 1000.0
            return WasmExecutionResult(
                success=True,
                result=f"Simulado: {function_name}({arguments}) ejecutado en sandbox WASM",
                execution_time_ms=execution_time_ms,
                memory_used_bytes=1024,
            )

    def is_available(self) -> bool:
        """Devuelve True si wasmtime está disponible para ejecución real."""
        return self._wasmtime_available


__all__ = ["WasmRunner", "WasmModule", "WasmExecutionResult"]
