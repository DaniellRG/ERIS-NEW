# ERIS — Mejoras fase 3 basadas en OpenJarvis (Workflow, A2A, Taint, Rate Limiter, SSRF, Signing, DB, PDF, Image, Browser)

**Objetivo:** Incorporar a Eris las capacidades faltantes de OpenJarvis: motor de workflows, protocolo A2A, taint tracking, rate limiter, protección SSRF, firma Ed25519, herramienta de consulta DB, extracción de PDF, procesamiento de imágenes y navegador web.

**Rama:** main

**Runner:** python -m pytest tests/ -q + python test_all.py

## Specs

S1. Workflow Engine: `core/workflow/` con tipos (NodeType: agent/tool/condition/parallel/loop/transform), WorkflowNode, WorkflowEdge, WorkflowResult, builder, engine y graph para encadenar agentes y herramientas en flujos complejos.

S2. A2A Protocol: `core/a2a/` con AgentCard, A2ATask (state machine: submitted/working/input-required/completed/canceled/failed), A2ARequest/A2AResponse (JSON-RPC 2.0), cliente y servidor A2A, herramienta A2A para comunicación entre agentes.

S3. Taint Tracking: `core/security/taint.py` con etiquetas PII/SECRET/USER_PRIVATE/EXTERNAL, sink policy por herramienta, detección automática de taint en texto, propagación de taint y declassify con razón de auditoría.

S4. Rate Limiter: `core/security/rate_limiter.py` con token bucket thread-safe por clave (agent_id:tool_name), configuración requests_per_minute y burst_size.

S5. SSRF Protection: `core/security/ssrf.py` con bloqueo de IPs privadas/reservadas, endpoints de metadata cloud (169.254.169.254, etc.), IPs disfrazadas (decimal/hex/octal), fail-closed por defecto.

S6. Ed25519 Signing: `core/security/signing.py` con generación de keypair, firma/verificación de datos y manifiestos, carga/guardado de claves base64.

S7. DB Query Tool: `tools/db_query.py` con ejecución de SQL contra SQLite y PostgreSQL, modo read-only (solo SELECT/EXPLAIN/PRAGMA/DESCRIBE/SHOW), bloqueo de palabras clave de escritura, formateo de resultados como tabla.

S8. PDF Extract Tool: `tools/pdf_extract.py` con extracción de texto de PDFs usando pdfplumber, selección de páginas, límite de caracteres, validación de archivo sensible.

S9. Image Tool: `tools/image_tool.py` con procesamiento básico de imágenes (redimensionar, convertir, extraer metadatos).

S10. Browser Tool: `tools/browser.py` con navegación web, extracción de accessibility tree, scrape de contenido.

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

## Log

L1. Usuario pidió implementar TODO lo de la tabla comparativa OpenJarvis vs Eris (workflow, A2A, taint, rate limiter, SSRF, signing, db query, pdf extract, image, browser). (2026-11-18)
