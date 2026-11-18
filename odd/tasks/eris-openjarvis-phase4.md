# ERIS — Mejoras fase 4 basadas en OpenJarvis (Channels, Evals, Learning, Skills, STT, System, Templates, Sandbox, Sessions, Analytics)

**Objetivo:** Incorporar a Eris las capacidades faltantes de OpenJarvis: canales de mensajería multi-plataforma, framework de evaluación, auto-aprendizaje, gestión formal de skills, reconocimiento de voz (STT), orquestador de sistema, plantillas de agentes, sandbox WASM, gestión de sesiones con compresión y analytics con redaction de PII.

**Rama:** main

**Runner:** python -m pytest tests/ -q + python test_all.py

## Specs

S1. Channels: `core/channels/` con conector base (ChannelConnector, ChannelMessage, ChannelError) y conectores para Slack, Telegram, Discord, WhatsApp, Matrix, IRC, XMPP, email y webhook. Interfaz común: send_message, receive_messages, is_authenticated, authenticate.

S2. Evals: `core/evals/` con framework completo: EvalCase, EvalResult, EvalRun, EvalStatus (tipos); exact_match, contains, fuzzy_match, llm_judge (scorers); Dataset, EvalDataset (carga JSON/JSONL); EvalTracker, ConsoleTracker (trackers); EvalRunner (ejecutor); CLI para ejecutar evaluaciones desde terminal.

S3. Learning: `core/learning/` con LearningOrchestrator (ciclo de aprendizaje, feedback, métricas, optimización), AdaptiveRouter (enrutamiento adaptativo de intenciones), ParameterOptimizer (ajuste de hiperparámetros), IncrementalTrainer (entrenamiento incremental), SpecSearch (búsqueda de especificaciones/patrones).

S4. Skills: `core/skills/` con sistema formal: Skill, SkillManifest, SkillStatus (tipos); SkillParser (parser SKILL.md); SkillLoader (carga desde directorios); SkillManager (registro, activación, desactivación); SkillImporter (importación desde directorio/ZIP); SkillExecutor (ejecución segura); SkillSecurityValidator (validación de permisos); SkillToolAdapter (adaptar a herramientas Eris); SkillToolTranslator (traducción bidirectiva de declaraciones).

S5. Speech STT: `core/speech/` con STTBackend, STTResult (tipos); FasterWhisperSTT, OpenAIWhisperSTT, DeepgramSTT (backends); VoiceIO, AudioChunk (E/S de voz).

S6. System: `core/system/` con SystemBuilder (constructor fluido), SystemCore (núcleo, registro de componentes), SystemBundle, BundleRegistry (bundles predefinidos: basic, security, voice_full), Protocol, ProtocolRegistry (protocolos de comunicación), SystemOrchestrator (ciclo de vida, monitoreo, health check).

S7. Templates: `core/templates/` con AgentTemplate, AgentTemplateRegistry (plantillas: research_agent, coder_agent, assistant_agent, analyst_agent, deep_research_agent).

S8. Sandbox: `core/sandbox/` con SandboxRunner, SandboxResult (ejecución aislada Python); MountSecurity, MountPolicy, MountRule (control de montaje de FS); WasmRunner, WasmModule, WasmExecutionResult (WASM, modo simulado si no hay wasmtime).

S9. Sessions: `core/sessions/` con Session, SessionManager (sesiones con TTL, expiración, compresión), ContextCompression, CompressionLevel (compresión de contexto: none, light, medium, aggressive).

S10. Analytics: `core/analytics/` con AnalyticsClient (envío de eventos, redaction PII, batching), AnalyticsAggregator (contadores, gauges, eventos), AnalyticsBridge (puente bus de eventos → analytics), IdentityManager, AnonymousIdentity (identidad anónima), AnalyticsEvents, EventCategory (tipos de evento), PIIRedaction, RedactionRule (redacción de emails, teléfonos, DNI, tarjetas, claves API, IPs, tokens).

## Tasks

| ID | Spec | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1 | inline | completed | pendiente |
| T2 | S2 | inline | completed | pendiente |
| T3 | S3 | inline | completed | pendiente |
| T4 | S4 | inline | completed | pendiente |
| T5 | S5 | inline | completed | pendiente |
| T6 | S6 | inline | completed | pendiente |
| T7 | S7 | inline | completed | pendiente |
| T8 | S8 | inline | completed | pendiente |
| T9 | S9 | inline | completed | pendiente |
| T10 | S10 | inline | completed | pendiente |

## Log

L1. Usuario pidió implementar TODO lo de la tabla comparativa Fase 4 OpenJarvis vs Eris (channels, evals, learning, skills, STT, system, templates, sandbox, sessions, analytics). (2026-11-18)

L2. Implementado todo el fase 4: core/channels/ (10 archivos), core/evals/ (7 archivos), core/learning/ (6 archivos), core/skills/ (10 archivos), core/speech/ (6 archivos), core/system/ (6 archivos), core/templates/ (2 archivos), core/sandbox/ (4 archivos), core/sessions/ (3 archivos), core/analytics/ (7 archivos). Tests: 178 PASS / 0 FAIL / 2 WARN. Todas las pruebas funcionales pasaron. (2026-11-18)
