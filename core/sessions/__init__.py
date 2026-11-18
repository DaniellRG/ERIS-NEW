"""
core/sessions/__init__.py — Gestión de sesiones con compresión para ERIS.

Proporciona sesiones de usuario con estado persistente, compresión de
contexto y expiración automática.

Modelo: OpenJarvis core/sessions/.

Uso típico:
    from core.sessions import SessionManager, ContextCompression
    mgr = SessionManager()
    session = mgr.create_session(user_id='usuario1')
    session.set('ultima_consulta', 'Hola Eris')
    mgr.compress_session(session.session_id)
"""

from core.sessions.session import Session, SessionIdentity, SessionMessage, SessionStore
from core.sessions.compression import ContextCompression, CompressionLevel

__all__ = [
    "Session",
    "SessionIdentity",
    "SessionMessage",
    "SessionStore",
    "ContextCompression",
    "CompressionLevel",
]
