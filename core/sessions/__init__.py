"""
core/sessions/__init__.py — Gestión de sesiones con compresión para ERIS.

Proporciona sesiones de usuario con estado persistente, compresión de
contexto y expiración automática.

Modelo: OpenJarvis core/sessions/.

Incluye:
  * Session: una sesión de usuario con estado y metadatos
  * SessionManager: gestor de sesiones (crear, obtener, expirar, comprimir)
  * ContextCompression: compresión de contexto de sesión para ahorrar memoria

Uso típico:
    from core.sessions import SessionManager, ContextCompression
    mgr = SessionManager()
    session = mgr.create_session(user_id='usuario1')
    session.set('ultima_consulta', 'Hola Eris')
    mgr.compress_session(session.session_id)
"""

from core.sessions.session import Session, SessionManager
from core.sessions.compression import ContextCompression, CompressionLevel

__all__ = [
    "Session",
    "SessionManager",
    "ContextCompression",
    "CompressionLevel",
]
