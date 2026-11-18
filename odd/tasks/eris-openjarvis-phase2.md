# ERIS — Mejoras fase 2 basadas en OpenJarvis (MCP, credenciales, eventos, registros, agentes)

**Objetivo:** Incorporar a Eris las capacidades faltantes de OpenJarvis: MCP client/servidor, gestión de credenciales por tool, event bus enriquecido, registros decorator-based, loop guard, tool resolver, model catalog, tool annotations, agente deep research y morning digest.

**Rama:** main

**Runner:** python -m pytest tests/ -q + python test_all.py

## Specs

S1. Event bus enriquecido: `core/events.py` con 52 tipos de evento, Event dataclass, historial opcional, retrocompatibilidad con API on/off/emit.

S2. Registro decorator-based: `core/registry.py` con RegistryBase genérico y registros tipados (ModelRegistry, EngineRegistry, MemoryRegistry, AgentRegistry, ToolRegistry, ConnectorRegistry, TTSRegistry, SkillRegistry, etc.)

S3. Credential management por tool: `core/credentials.py` con credentials.toml (0o600), validación de claves por tool, opcional vs requerido, backup de archivos corruptos.

S4. MCP Client: `core/mcp/client.py` con handshake initialize, list_tools, call_tool, notify, close.

S5. MCP Server: `core/mcp/server.py` con JSON-RPC (initialize, tools/list, tools/call), tool annotations, capability policy, rate limiter.

S6. Loop Guard: `core/loop_guard.py` con detección de bucles infinitos (max_iterations, max_repeats).

S7. Tool Resolver: `core/tool_resolver.py` con scoring de palabras clave y resolutores personalizados.

S8. Model Catalog: `core/intelligence/model_catalog.py` con catálogo de modelos, metadatos, routing automático.

S9. Tool annotations: `core/tool_annotations.py` con readOnlyHint, destructiveHint por herramienta.

S10. Agente Deep Research: `agents/deep_research.py` con investigación multi-paso, autoevaluación y regeneración.

S11. Morning Digest Agent: `agents/morning_digest.py` con briefing diario, recolección de fuentes, síntesis LLM, TTS opcional, artefacto JSON.

## Tasks

| ID | Spec | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1 | inline | completed | 5aa1186 |
| T2 | S2 | inline | completed | 5aa1186 |
| T3 | S3 | inline | completed | 5aa1186 |
| T4 | S4 | inline | completed | 5aa1186 |
| T5 | S5 | inline | completed | 5aa1186 |
| T6 | S6 | inline | completed | 5aa1186 |
| T7 | S7 | inline | completed | 5aa1186 |
| T8 | S8 | inline | completed | 5aa1186 |
| T9 | S9 | inline | completed | 5aa1186 |
| T10 | S10 | inline | completed | 5aa1186 |
| T11 | S11 | inline | completed | 5aa1186 |

## Log

L1. Usuario pidió implementar TODO lo de la tabla comparativa OpenJarvis vs Eris (MCP, credenciales, eventos, registros, deep research, loop guard, tool resolver, morning digest, model catalog, tool annotations). (2026-11-18)

L2. Implementado todo el fase 2: events.py, registry.py, credentials.py, core/mcp/ (4 archivos), loop_guard.py, tool_resolver.py, intelligence/model_catalog.py, tool_annotations.py, agents/deep_research.py, agents/morning_digest.py. Commit 5aa1186. Tests: 178 PASS / 0 FAIL / 2 WARN. (2026-11-18)
