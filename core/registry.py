"""
core/registry.py — Registro decorator-based para descubrimiento de componentes.

Modelo: OpenJarvis core/registry.py. Proporciona registros tipados y aislados
por clase para registros de modelos, motores de inferencia, backends de
memoria, agentes, herramientas, políticas de enrutado, canales, skills, TTS,
conectores, etc.

Cada subclase de RegistryBase tiene su propio almacenamiento aislado, así que
los registros en un tipo nunca se filtran a otro.

Uso:
    from core.registry import ToolRegistry, AgentRegistry, ModelRegistry

    @ToolRegistry.register("web_search")
    class WebSearchTool:
        ...

    tool = ToolRegistry.get("web_search")
    instance = ToolRegistry.create("web_search", arg1=val1)
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict, Generic, Tuple, Type, TypeVar

if TYPE_CHECKING:
    from core.agents.base import BaseAgent
    from core.engine.base import InferenceEngine
    from core.memory.store import FactStore
    from core.memory.backend import MemoryBackend

T = TypeVar("T")


class RegistryBase(Generic[T]):
    """Clase base genérica de registro con almacenamiento aislado por clase."""

    @classmethod
    def _entries(cls) -> Dict[str, T]:
        attr_name = f"_registry_entries_{cls.__name__}"
        storage = getattr(cls, attr_name, None)
        if storage is None:
            storage: Dict[str, T] = {}
            setattr(cls, attr_name, storage)
        return storage

    @classmethod
    def register(cls, key: str) -> Callable[[T], T]:
        """Decorador que registra *entry* bajo *key*."""

        def decorator(entry: T) -> T:
            entries = cls._entries()
            if key in entries:
                raise ValueError(f"{cls.__name__} ya tiene una entrada para '{key}'")
            entries[key] = entry
            return entry

        return decorator

    @classmethod
    def register_value(cls, key: str, value: T) -> T:
        """Registra imperativamente un *valor* bajo *key*."""
        entries = cls._entries()
        if key in entries:
            raise ValueError(f"{cls.__name__} ya tiene una entrada para '{key}'")
        entries[key] = value
        return value

    @classmethod
    def get(cls, key: str) -> T:
        """Recupera la entrada para *key*, levantando KeyError si falta."""
        try:
            return cls._entries()[key]
        except KeyError as exc:
            raise KeyError(f"{cls.__name__} no tiene una entrada para '{key}'") from exc

    @classmethod
    def create(cls, key: str, *args: Any, **kwargs: Any) -> Any:
        """Busca *key* e instancia la entrada con los argumentos dados."""
        entry = cls.get(key)
        if not callable(entry):
            raise TypeError(
                f"{cls.__name__} entrada '{key}' no es invocable y no puede instanciarse"
            )
        return entry(*args, **kwargs)

    @classmethod
    def items(cls) -> Tuple[Tuple[str, T], ...]:
        """Devuelve todos los pares (key, entry) como tupla."""
        return tuple(cls._entries().items())

    @classmethod
    def keys(cls) -> Tuple[str, ...]:
        """Devuelve todas las claves registradas como tupla."""
        return tuple(cls._entries().keys())

    @classmethod
    def contains(cls, key: str) -> bool:
        """Verifica si *key* está registrado."""
        return key in cls._entries()

    @classmethod
    def clear(cls) -> None:
        """Elimina todas las entradas (útil en tests)."""
        cls._entries().clear()


# ---------------------------------------------------------------------------
# Registros tipados — uno por tipo de componente
# ---------------------------------------------------------------------------


class ModelRegistry(RegistryBase[Any]):
    """Registro para objetos ModelSpec."""


class EngineRegistry(RegistryBase[Type["InferenceEngine"]]):
    """Registro para backends de motor de inferencia."""


class MemoryRegistry(RegistryBase[Type["MemoryBackend"]]):
    """Registro para backends de memoria / recuperación."""


class FactStoreRegistry(RegistryBase[Type["FactStore"]]):
    """Registro para backends de fact store de memoria automática."""


class AgentRegistry(RegistryBase[Type["BaseAgent"]]):
    """Registro para implementaciones de agentes."""


class ToolRegistry(RegistryBase[Any]):
    """Registro para especificaciones de herramientas."""


class RouterPolicyRegistry(RegistryBase[Any]):
    """Registro para implementaciones de políticas de enrutado."""


class BenchmarkRegistry(RegistryBase[Any]):
    """Registro para implementaciones de benchmarks."""


class ChannelRegistry(RegistryBase[Any]):
    """Registro para implementaciones de canales."""


class LearningRegistry(RegistryBase[Any]):
    """Registro para políticas de aprendizaje."""


class SkillRegistry(RegistryBase[Any]):
    """Registro para manifiestos de skills."""


class SpeechRegistry(RegistryBase[Any]):
    """Registro para backends de síntesis de voz."""


class CompressionRegistry(RegistryBase[Any]):
    """Registro para estrategias de compresión de contexto."""


class TTSRegistry(RegistryBase[Any]):
    """Registro para backends de texto-a-voz."""


class ConnectorRegistry(RegistryBase[Any]):
    """Registro para conectores de fuentes de datos (Gmail, Slack, etc.)."""


class MinerRegistry(RegistryBase[Any]):
    """Registro para proveedores de minería (Pearl, vLLM, etc.)."""


__all__ = [
    "RegistryBase",
    "AgentRegistry",
    "BenchmarkRegistry",
    "ChannelRegistry",
    "CompressionRegistry",
    "ConnectorRegistry",
    "EngineRegistry",
    "FactStoreRegistry",
    "LearningRegistry",
    "MemoryRegistry",
    "MinerRegistry",
    "ModelRegistry",
    "RouterPolicyRegistry",
    "SkillRegistry",
    "SpeechRegistry",
    "TTSRegistry",
    "ToolRegistry",
]
