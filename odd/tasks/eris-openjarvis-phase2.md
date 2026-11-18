# ERIS — Mejoras fase 2 basadas en OpenJarvis (MCP, credenciales, eventos, registros, agentes)

**Objetivo:** Incorporar a Eris las capacidades faltantes de OpenJarvis: MCP client/servidor, gestión de credenciales por tool, event bus enriquecido, registros decorator-based, loop guard, tool resolver, model catalog, tool annotations, agente deep research y morning digest.

**Rama:** main

**Runner:** python -m pytest tests/ -q + python test_all.py

## Specs

S1. Event bus enriquecido: `core/events.py` con ~40 tipos de evento (inference_start/end, tool_call_start/end, memory_store/retrieve, chat_exchange_completed, agent_turn_start/end, security_alert/block, scheduler_task_start/end, capability_denied, loop_guard_triggered, taint_violation, rate_limited, workflow_start/end, skill_execute_start/end, session_start/end, a2a_task_received/completed, agent_tick_start/end, agent_stall_detected, agent_learning_started/completed, optimize_run_start/end, feedback_received). EventBus thread-safe con subscribe/unsubscribe/publish/history.

S2. Registro decorator-based: `core/registry.py` con RegistryBase genérico y registros tipados: ModelRegistry, EngineRegistry, MemoryRegistry, FactStoreRegistry, AgentRegistry, ToolRegistry, RouterPolicyRegistry, BenchmarkRegistry, ChannelRegistry, LearningRegistry, SkillRegistry, SpeechRegistry, CompressionRegistry, TTSRegistry, ConnectorRegistry, MinerRegistry.

S3. Credential management por tool: `core/credentials.py` con credentials.toml (permisos 0o600), validación de claves por tool, claves opcionales vs requeridas, backup de archivos corruptos, inyección a os.environ, get_tool_credential con fallback a os.environ.

S4. MCP Client: `core/mcp/client.py` con MCPClient que se conecta a servidores MCP vía transporte, handshake initialize, list_tools, call_tool, notify, close. Soporte stdio/HTTP.

S5. MCP Server: `core/mcp/server.py` con MCPServer que expone herramientas de Eris vía JSON-RPC (initialize, tools/list, tools/call), tool annotations (readOnlyHint, destructiveHint), capability policy, rate limiter, agent_id.

S6. Loop Guard: `core/loop_guard.py` con detección de bucles infinitos en agentes autónomos (máximo número de iterations, detección de repetición de acciones).

S7. Tool Resolver: `core/tool_resolver.py` con resolución inteligente de qué tool usar para cada intención del usuario, scoring de herramientas candidatas.

S8. Model Catalog: `core/intelligence/model_catalog.py` con catálogo de modelos, metadatos (proveedor, contexto, costo, capacidades), routing automático.

S9. Tool annotations: metadatos de seguridad para herramientas (readOnlyHint, destructiveHint) integradas en tool declarations y expuestas vía MCP.

S10. Agente Deep Research: `agents/deep_research.py` con investigación autónoma de múltiples pasos, recopilación de fuentes, síntesis narrativa, autoevaluación y regeneración.

S11. Morning Digest Agent: `agents/morning_digest.py` con briefing diario automatizado de email, calendario, salud, noticias, música; recolecta datos de conectores, sintetiza vía LLM, genera audio TTS, guarda artefacto.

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
| T8 | S8 | inline | pending | — |
| T9 | S9 | inline | pending | — |
| T10 | S10 | inline | pending | — |
| T11 | S11 | inline | pending | — |

## Log

L1. Usuario pidió implementar TODO lo de la tabla comparativa OpenJarvis vs Eris (MCP, credenciales, eventos, registros, deep research, loop guard, tool resolver, morning digest, model catalog, tool annotations). (2026-11-18)
