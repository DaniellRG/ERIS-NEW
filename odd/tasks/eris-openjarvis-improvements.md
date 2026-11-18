# ERIS — Mejoras basadas en OpenJarvis (comparativa y optimización)

**Objetivo:** Analizar OpenJarvis (github.com/open-jarvis/OpenJarvis) e incorporar a Eris las capacidades que le faltan o que puede optimizar: detección de prompt injection, guardrails de inferencia, RBAC granular, traces/telemetría, conectores OAuth, scheduler general, pre-commit hooks y licencia.

**Rama:** main

**Runner:** python -m pytest tests/ -q + python test_all.py

## Specs

S1. Agregar Prompt Injection Scanner a Eris (modelo: OpenJarvis injection_scanner.py) que detecte system prompt override, shell/code injection, exfiltration, jailbreak (DAN), delimiter injection y chat template injection.

S2. Implementar Guardrails Engine para el motor de inferencia de Eris (modelo: OpenJarvis GuardrailsEngine) con modos WARN/REDACT/BLOCK, escaneo de PII y secrets en input y output, y publicación de eventos de seguridad.

S3. Mejorar core/permission_gate.py con RBAC capabilities granulares (modelo: OpenJarvis CapabilityPolicy): capabilities file:read, file:write, network:fetch, code:execute, memory:read, memory:write, channel:send, tool:invoke, schedule:create, system:admin; default-deny opcional; agent policies con grants y denies explícitos.

S4. Agregar sistema de traces y telemetría a Eris (modelo: OpenJarvis traces/ y telemetry/) para rastrear ejecución de herramientas, llamadas LLM y métricas de rendimiento.

S5. Agregar conectores OAuth para Gmail y Calendar a Eris (modelo: OpenJarvis connectors/ y presets morning-digest).

S6. Agregar scheduler de tareas general a Eris (modelo: OpenJarvis scheduler/) para ejecución programada de agentes y flujos.

S7. Agregar .pre-commit_config.yaml y LICENSE (Apache 2.0) al repositorio de Eris.

## Tasks

| ID | Spec | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1 | inline | pending | — |
| T2 | S2 | inline | pending | — |
| T3 | S3 | inline | pending | — |
| T4 | S4 | inline | pending | — |
| T5 | S5 | inline | pending | — |
| T6 | S6 | inline | pending | — |
| T7 | S7 | inline | pending | — |
| T8 | S1-S7 | inline | pending | — |

## Log

L1. Usuario pidió analizar OpenJarvis y compararlo con Eris, encontrar fallos, agregar lo que falte, mejorar partes malas y optimizar Eris. (2026-11-18)
