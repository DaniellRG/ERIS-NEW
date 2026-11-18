"""
core/memory/__init__.py — Sistema de memoria formal para ERIS.

Proporciona un sistema de memoria con extracción, servicio y almacén
para gestionar información semántica, episódica y de trabajo.

Modelo: OpenJarvis core/memory/.

Uso típico:
    from core.memory import MemoryService, MemoryExtractor, MemoryStore
    store = MemoryStore()
    service = MemoryService(store)
    extractor = MemoryExtractor()
"""

from core.memory.extractor import MemoryExtractor, ExtractedMemory
from core.memory.service import MemoryService, MemoryQuery
from core.memory.store import MemoryStore, StoredMemory

__all__ = [
    "MemoryExtractor",
    "ExtractedMemory",
    "MemoryService",
    "MemoryQuery",
    "MemoryStore",
    "StoredMemory",
]
