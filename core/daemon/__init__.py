"""
core/daemon/__init__.paquete de daemon para ERIS.

Proporciona un daemon de sistema con gateway, servicio y expiración de sesiones
para ejecutar Eris como servicio de fondo.

Modelo: OpenJarvis core/daemon/.

Uso típico:
    from core.daemon import DaemonService, DaemonGateway, SessionExpiry
    service = DaemonService()
    service.iniciar()
"""

from core.daemon.service import DaemonService, EstadoDaemon
from core.daemon.gateway import DaemonGateway, RutaGateway
from core.daemon.session_expiry import SessionExpiry, PoliticaExpiracion

__all__ = [
    "DaemonService",
    "EstadoDaemon",
    "DaemonGateway",
    "RutaGateway",
    "SessionExpiry",
    "PoliticaExpiracion",
]
