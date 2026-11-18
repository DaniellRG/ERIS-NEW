"""
sdk.py — SDK de ERIS para desarrollo de integraciones externas.

Proporciona una interfaz de programación (SDK) para que desarrolladores
externos puedan integrarse con Eris, crear herramientas personalizadas,
agentes y conectores.

Modelo: OpenJarvis src/openjarvis/sdk.py.

Uso típico:
    from sdk import ErisSDK
    sdk = ErisSDK(api_url="http://localhost:8080", token="mi_token")
    resultado = sdk.ejecutar_herramienta("web_search", {"query": "hola"})
"""

from __future__ import annotations

import json
import urllib.request
import urllib.error
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ResultadoSDK:
    """Resultado de una operación del SDK."""

    exito: bool
    datos: Any = None
    error: str | None = None
    codigo_http: int | None = None


class ErisSDK:
    """SDK de Eris para integración externa."""

    def __init__(
        self,
        api_url: str = "http://127.0.0.1:8080",
        token: str | None = None,
        tiempo_espera: float = 30.0,
    ) -> None:
        self.api_url = api_url.rstrip("/")
        self.token = token
        self.tiempo_espera = tiempo_espera
        self._sesion_activa = False

    def _encabezados(self) -> dict[str, str]:
        """Devuelve los encabezados HTTP para las peticiones."""
        encabezados = {"Content-Type": "application/json"}
        if self.token:
            encabezados["Authorization"] = f"Bearer {self.token}"
        return encabezados

    def _peticion(
        self,
        metodo: str,
        ruta: str,
        datos: dict[str, Any] | None = None,
    ) -> ResultadoSDK:
        """Realiza una petición HTTP a la API de Eris."""
        url = f"{self.api_url}{ruta}"
        try:
            datos_bytes = None
            encabezados = self._encabezados()
            if datos is not None:
                datos_bytes = json.dumps(datos).encode("utf-8")

            solicitud = urllib.request.Request(
                url,
                data=datos_bytes,
                headers=encabezados,
                method=metodo,
            )
            with urllib.request.urlopen(solicitud, timeout=self.tiempo_espera) as respuesta:
                cuerpo = respuesta.read().decode("utf-8")
                try:
                    datos_respuesta = json.loads(cuerpo)
                except Exception:
                    datos_respuesta = cuerpo
                return ResultadoSDK(
                    exito=True,
                    datos=datos_respuesta,
                    codigo_http=respuesta.status,
                )
        except urllib.error.HTTPError as exc:
            try:
                cuerpo = exc.read().decode("utf-8")
            except Exception:
                cuerpo = ""
            return ResultadoSDK(
                exito=False,
                error=cuerpo,
                codigo_http=exc.code,
            )
        except Exception as exc:
            return ResultadoSDK(
                exito=False,
                error=str(exc),
            )

    def autenticar(self, token: str) -> ResultadoSDK:
        """Autentica con la API de Eris usando un token."""
        self.token = token
        return self._peticion("POST", "/api/auth/login", {"token": token})

    def estado_sistema(self) -> ResultadoSDK:
        """Obtiene el estado general del sistema Eris."""
        return self._peticion("GET", "/api/status")

    def listar_herramientas(self) -> ResultadoSDK:
        """Lista todas las herramientas registradas en Eris."""
        return self._peticion("GET", "/api/herramientas")

    def listar_agentes(self) -> ResultadoSDK:
        """Lista todos los agentes registrados en Eris."""
        return self._peticion("GET", "/api/agentes")

    def ejecutar_herramienta(
        self,
        nombre_herramienta: str,
        parametros: dict[str, Any] | None = None,
    ) -> ResultadoSDK:
        """Ejecuta una herramienta registrada en Eris."""
        return self._peticion(
            "POST",
            f"/api/herramientas/{nombre_herramienta}/ejecutar",
            parametros or {},
        )

    def ejecutar_agente(
        self,
        nombre_agente: str,
        mensaje: str,
        contexto: dict[str, Any] | None = None,
    ) -> ResultadoSDK:
        """Ejecuta un agente registrado en Eris con un mensaje."""
        return self._peticion(
            "POST",
            f"/api/agentes/{nombre_agente}/ejecutar",
            {"mensaje": mensaje, "contexto": contexto or {}},
        )

    def crear_sesion(self, usuario_id: str | None = None) -> ResultadoSDK:
        """Crea una nueva sesión en Eris."""
        return self._peticion(
            "POST",
            "/api/sesiones/crear",
            {"usuario_id": usuario_id},
        )

    def obtener_sesion(self, sesion_id: str) -> ResultadoSDK:
        """Obtiene información de una sesión específica."""
        return self._peticion("GET", f"/api/sesiones/{sesion_id}")

    def obtener_estadisticas(self) -> ResultadoSDK:
        """Obtiene estadísticas del sistema Eris."""
        return self._peticion("GET", "/api/telemetry/estadisticas")

    def salud(self) -> ResultadoSDK:
        """Verifica la salud del servidor Eris."""
        return self._peticion("GET", "/api/salud")


__all__ = ["ErisSDK", "ResultadoSDK"]
