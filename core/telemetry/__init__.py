"""
core/telemetry/__init__.py — Sistema de telemetría avanzada para ERIS.

Proporciona monitoreo detallado de recursos del sistema, incluyendo energía,
GPU, FLOPS, métricas de inferencia y eficiencia.

Modelo: OpenJarvis core/telemetry/.

Uso típico:
    from core.telemetry import TelemetryCollector, EnergyMonitor, GPUMonitor
    collector = TelemetryCollector()
    collector.start()
    metricas = collector.collect()
"""

from core.telemetry.aggregator import TelemetryAggregator
from core.telemetry.batch import TelemetryBatch
from core.telemetry.efficiency import EfficiencyMetrics
from core.telemetry.energy_monitor import EnergyMonitor
from core.telemetry.flops import FLOPSCounter
from core.telemetry.gpu_monitor import GPUMonitor
from core.telemetry.instrumented_engine import InstrumentedEngine
from core.telemetry.itl import ITLMetrics
from core.telemetry.phase_metrics import PhaseMetrics
from core.telemetry.session import TelemetrySession
from core.telemetry.steady_state import SteadyStateMetrics
from core.telemetry.store import TelemetryStore
from core.telemetry.vllm_metrics import vLLMMetrics
from core.telemetry.wrapper import TelemetryWrapper

# ── API simple de métricas (histórico core/telemetry.py) ──
# Se re-exporta aquí para conservar la superficie pública `from core.telemetry import telemetry, Telemetry, ...`.
from core.telemetry.legacy import (
    Counter,
    Gauge,
    Histogram,
    Telemetry,
    get_telemetry,
    telemetry,
    increment,
    set_gauge,
    observe,
    timer,
    export,
)

__all__ = [
    "TelemetryAggregator",
    "TelemetryBatch",
    "EfficiencyMetrics",
    "EnergyMonitor",
    "FLOPSCounter",
    "GPUMonitor",
    "InstrumentedEngine",
    "ITLMetrics",
    "PhaseMetrics",
    "TelemetrySession",
    "SteadyStateMetrics",
    "TelemetryStore",
    "vLLMMetrics",
    "TelemetryWrapper",
    # API simple re-exportada desde legacy.py
    "Counter",
    "Gauge",
    "Histogram",
    "Telemetry",
    "get_telemetry",
    "telemetry",
    "increment",
    "set_gauge",
    "observe",
    "timer",
    "export",
]
