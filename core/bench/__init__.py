"""
core/bench/__init__.py — Sistema de benchmarking para ERIS.

Proporciona herramientas de benchmarking para medir latencia, throughput,
consumo de energía y estadísticas de rendimiento del sistema.

Modelo: OpenJarvis core/bench/.

Uso típico:
    from core.bench import LatencyBenchmark, ThroughputBenchmark, EnergyBenchmark
    lat = LatencyBenchmark()
    resultado = lat.ejecutar(funcion_a_medir)
"""

from core.bench.latency import LatencyBenchmark, LatencyResult
from core.bench.throughput import ThroughputBenchmark, ThroughputResult
from core.bench.energy import EnergyBenchmark, EnergyResult
from core.bench._stats import StatsCalculator

__all__ = [
    "LatencyBenchmark",
    "LatencyResult",
    "ThroughputBenchmark",
    "ThroughputResult",
    "EnergyBenchmark",
    "EnergyResult",
    "StatsCalculator",
]
