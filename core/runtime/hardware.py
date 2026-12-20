"""Hardware awareness at startup, moved verbatim from main.py (T4 slice 4).

Importing it inspects the machine once (after ``configure_gpu()``), prints the
tier, GPU and RAM, and builds ``HW_CONTEXT_TEXT`` for the Live system prompt.
"""
import os

from core.hardware_profiler import HardwareProfiler, build_hardware_context
HW_PROFILE = HardwareProfiler.inspect_system()

_gpu_info = HW_PROFILE["gpu"]
if not _gpu_info["has_dedicated"] or _gpu_info["brand"] != "NVIDIA":
    os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"
    os.environ["MESA_NO_ERROR"] = "1"
    os.environ["QT_XCB_GL_INTEGRATION"] = "none"

print(f"[ERIS Hardware Awareness] Tier: {HW_PROFILE['performance_profile']['tier']}")
print(f"[ERIS Hardware Awareness] GPU: {_gpu_info['brand']} ({_gpu_info['model']})")
print(f"[ERIS Hardware Awareness] RAM: {HW_PROFILE['ram']['total_gb']} GB | CPU Cores: {HW_PROFILE['cpu']['cores_logical']}")

HW_CONTEXT_TEXT = build_hardware_context(HW_PROFILE)
