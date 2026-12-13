"""
core/prompt/time_context.py — Contexto temporal para prompts de ERIS.

Proporciona información de tiempo actual (fecha, hora, día de la semana,
estación, zona horaria) para incluir en prompts de forma dinámica.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class InformacionTiempo:
    """Información de tiempo actual para prompts."""

    fecha: str
    hora: str
    dia_semana: str
    mes: str
    anio: int
    estacion: str
    zona_horaria: str
    es_fin_de_semana: bool
    es_dia_laboral: bool


class TimeContext:
    """Proporciona información de tiempo actual para prompts."""

    @staticmethod
    def obtener_actual(zona_horaria: str = "local") -> InformacionTiempo:
        """Obtiene la información de tiempo actual."""
        ahora = datetime.datetime.now()

        # Mapear mes a nombre
        nombres_meses = [
            "enero", "febrero", "marzo", "abril", "mayo", "junio",
            "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
        ]
        nombres_dias = [
            "lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo",
        ]

        # Determinar estación (hemisferio sur - Argentina)
        mes = ahora.month
        if mes in (12, 1, 2):
            estacion = "verano"
        elif mes in (3, 4, 5):
            estacion = "otoño"
        elif mes in (6, 7, 8):
            estacion = "invierno"
        else:
            estacion = "primavera"

        dia_semana_idx = ahora.weekday()  # 0=lunes, 6=domingo
        es_fin_de_semana = dia_semana_idx >= 5
        es_dia_laboral = dia_semana_idx < 5

        return InformacionTiempo(
            fecha=ahora.strftime("%d/%m/%Y"),
            hora=ahora.strftime("%H:%M:%S"),
            dia_semana=nombres_dias[dia_semana_idx],
            mes=nombres_meses[mes - 1],
            anio=ahora.year,
            estacion=estacion,
            zona_horaria=zona_horaria,
            es_fin_de_semana=es_fin_de_semana,
            es_dia_laboral=es_dia_laboral,
        )

    @staticmethod
    def formatear_para_prompt(info: InformacionTiempo) -> str:
        """Formatea la información de tiempo como texto para incluir en un prompt."""
        partes = [
            f"Fecha: {info.fecha}",
            f"Hora: {info.hora}",
            f"Día: {info.dia_semana}",
            f"Mes: {info.mes} {info.anio}",
            f"Estación: {info.estacion}",
            f"Zona horaria: {info.zona_horaria}",
        ]
        if info.es_fin_de_semana:
            partes.append("Es fin de semana")
        else:
            partes.append("Es día laboral")
        return "\n".join(partes)

    @staticmethod
    def inyectar_en_variables(variables: dict[str, Any], zona_horaria: str = "local") -> dict[str, Any]:
        """Inyecta información de tiempo en un diccionario de variables."""
        info = TimeContext.obtener_actual(zona_horaria)
        variables["fecha_actual"] = info.fecha
        variables["hora_actual"] = info.hora
        variables["dia_semana_actual"] = info.dia_semana
        variables["mes_actual"] = info.mes
        variables["anio_actual"] = str(info.anio)
        variables["estacion_actual"] = info.estacion
        variables["zona_horaria_actual"] = info.zona_horaria
        variables["contexto_tiempo"] = TimeContext.formatear_para_prompt(info)
        return variables


__all__ = ["TimeContext", "InformacionTiempo"]
