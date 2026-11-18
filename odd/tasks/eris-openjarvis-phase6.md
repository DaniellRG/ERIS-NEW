# ERIS — Mejoras fase 6 basadas en OpenJarvis (Seguridad, Sesiones, Operadores, Skills, STT, Desktop, Deploy)

**Objetivo:** Incorporar a Eris las capacidades faltantes de OpenJarvis: seguridad avanzada (auditoría, guardias de límites, scanner de credenciales/PII, data boundary audit, runtime security, severity policy, subprocess sandbox), sesiones con SQLite y compresión, operadores autónomos, skills gap (dependencias, índice, overlay), backends de TTS (Cartesia, ElevenLabs), escritorio de escritorio (Tauri), despliegue (Docker, scripts).

**Rama:** main

**Runner:** python -m pytest tests/ -q + python test_all.py

## Specs

S1. Seguridad - Tipos (ThreatLevel, RedactionMode, ScanFinding, ScanResult, SecurityEvent, SecurityEventType): `core/security/types.py`
S2. Seguridad - Scanner (SecretScanner, PIIScanner): `core/security/scanner.py`
S3. Seguridad - BoundaryGuard (redact/warn/block outbound content): `core/security/boundary.py`
S4. Seguridad - AuditLogger (SQLite con cadena de hash Merkle): `core/security/audit.py`
S5. Seguridad - CredentialStripper (regex-based credential redaction): `core/security/credential_stripper.py`
S6. Seguridad - DataBoundaryAudit (config settings, local stores, env credentials): `core/security/data_boundary_audit.py`
S7. Seguridad - FilePolicy (sensitive file patterns): `core/security/file_policy.py`
S8. Seguridad - Runtime (agent_security_kwargs, wire_agent_security, execute_secured_tool, authorize_secured_operation): `core/security/runtime.py`
S9. Seguridad - SeverityPolicy (action mapping per threat level): `core/security/severity_policy.py`
S10. Seguridad - SubprocessSandbox (SandboxResult, build_safe_env, kill_process_tree, run_sandboxed): `core/security/subprocess_sandbox.py`
S11. Sesiones - SessionStore SQLite-backed con consolidación y decaimiento: `core/sessions/session.py`
S12. Sesiones - ContextCompression (NONE/LIGHT/MEDIUM/AGGRESSIVE): `core/sessions/compression.py`
S13. Operadores - OperatorManifest, OperatorManager (discover, activate, deactivate, pause, resume, status, run_once, collect_metrics): `core/operators/`
S14. Speech - CartesiaTTS, ElevenLabsTTS: `core/speech/`
S15. Speech - _discovery, _stubs, _tts_discovery: `core/speech/`
S16. Skills - Dependency, DependencyResolver, SkillDependencyInfo: `core/skills/dependency.py`
S17. Skills - SkillIndex, SkillIndexEntry: `core/skills/index.py`
S18. Skills - OverlayManager, OverlayRule: `core/skills/overlay.py`
S19. Desktop - Aplicación de escritorio Tauri (main.rs, Cargo.toml, tauri.conf.json, config.rs): `desktop/src-tauri/`
S20. Deploy - Dockerfile, docker-compose.yml, deploy.sh: `deploy/`
S21. Scripts - scripts/__init__.py con información de scripts de utilidad: `scripts/`

## Tasks

| ID | Spec | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1 | inline | completed | 6a49f81 |
| T2 | S2 | inline | completed | 6a49f81 |
| T3 | S3 | inline | completed | 6a49f81 |
| T4 | S4 | inline | completed | 6a49f81 |
| T5 | S5 | inline | completed | 6a49f81 |
| T6 | S6 | inline | completed | 6a49f81 |
| T7 | S7 | inline | completed | 6a49f81 |
| T8 | S8 | inline | completed | 6a49f81 |
| T9 | S9 | inline | completed | 6a49f81 |
| T10 | S10 | inline | completed | 6a49f81 |
| T11 | S11 | inline | completed | 6a49f81 |
| T12 | S12 | inline | completed | 6a49f81 |
| T13 | S13 | inline | completed | 6a49f81 |
| T14 | S14 | inline | completed | 6a49f81 |
| T15 | S15 | inline | completed | 6a49f81 |
| T16 | S16 | inline | completed | 6a49f81 |
| T17 | S17 | inline | completed | 6a49f81 |
| T18 | S18 | inline | completed | 6a49f81 |
| T19 | S19 | inline | completed | 6a49f81 |
| T20 | S20 | inline | completed | 6a49f81 |
| T21 | S21 | inline | completed | 6a49f81 |

## Log

L1. Usuario pidió implementar TODO lo de la tabla comparativa Fase 6 OpenJarvis vs Eris (seguridad avanzada, sesiones, operadores, skills, speech, deploy, desktop). (2026-11-18)

L2. Implementado todo el fase 6: core/security/ (12 archivos), core/sessions/ (3 archivos), core/operators/ (4 archivos), core/speech/ (6 archivos), core/skills/ (4 archivos), desktop/src-tauri/ (5 archivos), deploy/ (4 archivos), scripts/__init__.py. Commit 6a49f81. Tests: 178 PASS / 0 FAIL / 2 WARN. Todas las pruebas funcionales pasaron. (2026-11-18)
