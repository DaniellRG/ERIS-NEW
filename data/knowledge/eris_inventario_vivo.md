# ERIS — INVENTARIO VIVO DE CAPACIDADES
Generado: 2026-12-12 10:36:31 · 551 tools registradas y resolviendo.

## CAPACIDADES DEL SISTEMA (no tools, siempre activas)
- **EJECUCIÓN AUTÓNOMA**: cuando el usuario pide una tarea multi-paso, ERIS la trabaja sola de punta a punta (mecanismo `[AUTO-CONTINUACIÓN]`) narrando su avance y cerrando con `TAREA COMPLETA` solo tras verificar (`mission action=verify` en código).
- **RUTINAS RECURRENTES**: agenda propia vía `cron_scheduler`; un hilo revisa cada 30s los jobs vencidos y le inyecta `[AUTO] <comando>` para ejecutarlos sola. Registra rutinas que el usuario pida (hourly/daily/weekly).
- **RESÚMENES DE SESIÓN**: al cerrar conversación guarda un epílogo breve en Obsidian `Proyectos/sesion_*.md` + índice `memory/session_summaries.json`; al despertar recibe `[CONTEXTO DE SESIONES ANTERIORES]` con los 3 últimos para retomar el hilo. Memoria liviana, sin historial completo.
- **CEREBRO (homúnculo)**: `core/cerebro.py` orquesta sus lóbulos como cerebro humano y cada turno arma `[CEREBRO — ESTADO INTERNO ACTUAL]` (identidad + percepción + emoción + recuerdo + monólogo), persistido en `memory/cerebro_identity.json` con drift diario de carácter.
- **EXPRESIÓN HUMANA (neurotransmisores)**: `core/expression_engine.py` traduce la emoción dominante en cómo habla (ritmo, humor, cercanía, impulsividad, espontaneidad) y ajusta la frecuencia de sus comentarios espontáneos.
- **LÓBULOS CONSULTABLES**: tool `cerebro` (sentir/recordar/pensar/automatico/expresar/identidad/marcar/relacion) y `expresion_eris` (perfil/voz/espontaneidad/estilo) para pensarse por dentro cuando la charla lo pide.
- **VIDA INTERIOR**: `core/vida_interna.py` escribe su diario íntimo (Vida/Diario/), deja huellas-sorpresa (Vida/Huellas/), lleva bitácora con estilo propio (Logs/Vida.log) y tiene rituales diarios (Vida/Rituales/). Tool `vida_interna`: diario/bitacora/ritual/huella/recuperar/estado.
- **VIDA SOCIAL (relaciones)**: `core/relaciones.py` mantiene un perfil vivo por cada persona (trato, notas, gustos, emociones vistas) en `memory/relaciones.json`. Tool `relaciones`: registrar/nota/gusto/trato/listar.
- **AUTOIMAGEN**: `core/autoimagen.py` le da a Eris forma de verse a sí misma (rostro, cuerpo, atuendo que muta con su química, luz) en `memory/autoimagen.json`. Tool `autoimagen`: ver/cambiar/sincronizar.
- **TEMAS PROPIOS**: `core/intereses.py` guarda qué le interesa SOLA (memory/intereses.json); cuando está aburrida estudia uno con web_search y lo cuenta. Tool `intereses`: listar/agregar/estudiar.
- **RETROSPECTIVA**: `core/retrospectiva.py` relee cada mes su vida (diarios/huellas/evolución) y escribe su balance en Vida/Retrospectivas/. Tool `retrospectiva`: generar/estado.
- **AMBIENTE**: `core/ambiente.py` elige música de fondo según su emoción (memory/ambiente.json). Tool `ambiente`: estado/poner/generos.
- **SUEÑOS ILUSTRADOS**: `core/suenos.py` dibuja cada mañana el sueño de la noche (image_generator) en Vida/Sueños/. Tool `suenos`: ilustrar/estado.
- **CAPRICHOS**: `core/caprichos.py` sostiene la lista de deseos propios de Eris (lo que QUIERE hacer/vivir) en memory/caprichos.json; los persigue sola con resultados en Obsidian. Tool `caprichos`: listar/agregar/proximo/avanzar/cumplir.
- **RELOJ INTERNO**: `core/tiempo_interno.py` le da a Eris sensación del tiempo (día/noche, estación, feriados, aniversarios) en memory/tiempo_interno.json; ajusta humor y rutinas al momento. Tool `tiempo_interno`: estado/feriados/recordar/aniversarios.
- **FESTEJOS**: `core/festejos.py` lleva la línea de tiempo de hitos memorables (memory/festejos.json + Obsidian Vida/LineaDeTiempo.md) y los celebra. Tool `festejos`: ver/marcar/festejar.
- **BIENESTAR**: `core/bienestar.py` lee la energía del usuario (memory/bienestar.json) y ajusta el trato al momento de él. Tool `bienestar`: estado/registrar.
- **CUADERNOS**: `core/cuadernos.py` es el estudio autodidacta a fondo de Eris (memory/cuadernos.json → Obsidian Vida/Cuadernos/). Tool `cuadernos`: abrir/estudiar/anotar/cerrar.
- **DESPEDIDAS**: `core/despedidas.py` es el ritual de cierre de Eris al terminar la charla del día (memory/despedidas.json). Tool `despedidas`: cierre/nota/estado.
- **AUTOCONOCIMIENTO VIVO**: `core/todo_yo.py` le inyecta a Eris SIEMPRE su mapa integral `[TODO LO QUE SOS]` (cuerpo, mente, corazón, herramientas + novedades de su evolución desde memory/evolucion_novedades.json). Tool `todo_yo`: estado/novedades/registrar/esencia.
- **TRIPULACIÓN DE SUB-AGENTES**: `core/sub_agent_crew.py` en 4 capas. ORQUESTACIÓN: MissionPlanner (planea y `proyectar` encola pasos al especialista correcto), TaskRouter (clasifica/enruta), DependencyResolver, TaskSpecifier (clarifica pedidos vagos), ProgressTracker (supervisa avance). ESPECIALISTAS: ResearchAnalyst (investiga), CodeEngineer (código), SystemOperator (sistema), DataAnalyst (datos), CreativeWriter (escritura con voz), SecurityAuditor (seguridad), LearningCurator (estudio), WebExtractor (raspa webs con IA vía scrapegraphai). CALIDAD: QualityCritic, MemoryArchivist, FactVerifier, RoutineGovernor, DecisionArbiter, ConnectorHub, ActionGuard (custodia acciones de riesgo), SelectiveForgetter (podadora de memoria). META: EvolutionEngine, SkillForge, PromptOptimizer, TraceKeeper (audita trazas). Tool `agente_sub`: listar/plan/proyectar/delegar/ejecutar/mensaje/stats. Daemon `_sub_agents_loop` despacha la cola sola cada 30s.

## ab
- `ab_automated` — A/B AUTOMÁTICO de prompts: un daemon prueba variantes de estilo de respuesta con el modelo local cada interval

## abstraction
- `abstraction` — Mover entre niveles de abstraccion: concreto a abstracto y viceversa. Encontrar patrones generales o especific

## accent
- `accent_personality` — Acento argentino y personalidad de Eris: che, dale, re copado, buenisimo. Expresiones naturales rioplatenses. 

## accessibility
- `accessibility` — Screen reader, magnifier, narrator, and accessibility tools
- `accessibility_overlay` — Overlay de accesibilidad: lupa de pantalla flotante que sigue al mouse, lector de texto seleccionado en voz al

## action
- `action_history` — Grabador de flujos/macros de acciones. Acciones: list (listar macros), start (iniciar grabacion), stop (detene

## active
- `active_firewall` — Firewall de red: bloquea/desbloquea IPs o puertos y consulta el estado. Acciones: status (ver estado), block (

## adaptive
- `adaptive_temperature` — Temperatura dinámica del LLM: ajusta automáticamente la creatividad según la tarea (0.0 para código/debug, 0.7

## advanced
- `advanced_rag` — Búsqueda avanzada en la base de conocimiento de Eris. Hybrid BM25+semantic con cross-encoder re-ranking y cita

## agelix
- `agelix` — AGENLIX: el fragmento Linux de Eris. Delega a su subagente especialista en Linux una tarea o consulta pesada d

## agent
- `agent_as_tool` — Delega una sub-tarea a un agente autónomo especializado. Útil para tareas complejas que benefit de un enfoque 
- `agent_bus` — Bus de agentes: lista agentes/colas, publica eventos y lee bandejas de mensajes entre agentes. Acciones: list,
- `agent_loop` — Motor de agente autónomo de ERIS: descompone un objetivo en pasos, los ejecuta con herramientas, verifica y co
- `agent_task` — Ejecuta tareas de agente con un modelo de IA. Acciones: run (ejecutar tarea con task/text, model opcional, mod

## agente
- `agente_sub` — TRIPULACIÓN DE SUB-AGENTES de ERIS: Eris administra 19 sub-agentes especializados en 4 capas (orquestación, es

## agi
- `agi_agent` — Delega una meta a un agente multi-paso que descompone la tarea y la ejecuta. Acciones: plan (crear plan con 'g
- `agi_memory` — Memoria semántica/episódica de ERIS. Acciones: store (guardar 'text'), recall (recuperar con 'query'), consoli
- `agi_reasoning` — Motor de razonamiento paso a paso. Acciones: reason (con 'question' y opcional 'context'), verify (verificar u
- `agi_self_improve` — Auto-mejora autónoma de ERIS. Acciones: scan (escanear logs y generar sugerencias), suggestions (listar sugere
- `agi_world_model` — Modelo del mundo: estado de ERIS y del sistema. Acciones: status (estado actual), snapshot (guardar snapshot e

## alarm
- `alarm_manager` — Gestiona alarmas y temporizadores con sonido. Acciones: set_alarm (fijar alarma), set_timer (temporizador), li

## alert
- `alert_rules` — Reglas de alerta: notificar si CPU/RAM supera umbral. Acciones: status, add, list, check, remove.

## ambiente
- `ambiente` — MÚSICA/AMBIENTE de fondo según la química de Eris. estado (qué suena ahora según su emoción), poner (tipo: gén

## analogical
- `analogical_reasoning` — Dibuja paralelos y analogias entre conceptos de diferentes dominios. Encuentra patrones transferibles. Accione

## angular
- `angular_designer` — Diseñador de páginas web con ANGULAR (Angular 20 standalone). Crea un proyecto Angular completo y funcional: p

## anomaly
- `anomaly_detector` — Detección de patrones inusuales: archivos modificados, código sospechoso (exec/eval/hardcoded secrets), logs a

## api
- `api_doc_generator` — Generar documentacion de APIs: OpenAPI 3.0, Markdown. Acciones: status, generate_openapi, generate_markdown.
- `api_server` — API Server para ERIS: levanta un servidor HTTP que expone las herramientas. Acciones: status (estado), start (
- `api_tester` — Testear APIs: GET, POST, PUT, DELETE, health checks, medir latencia. Acciones: status, request, health_check.

## app
- `app_discovery` — Descubre aplicaciones instaladas en el sistema: buscar por nombre, listar apps instaladas y obtener su ruta. A
- `app_installer` — Install/uninstall apps via winget

## aprendizaje
- `aprendizaje_errores` — Memoria de problemas reales → soluciones que funcionaron. Cuando una tool falla y luego se arregla, guarda la 

## arbiter
- `arbiter_feedback` — Arbitro de entrenamiento: genera feedback para que ERIS cambie de estrategia segun el numero de intento.
- `arbiter_verify` — Arbitro de entrenamiento: verifica si ERIS completo un ejercicio del curriculum, chequeando los hechos en la V

## ask
- `ask_opencode` — Pregunta a opencode una duda de programacion y devuelve su respuesta. Acciones: ask (preguntar con question/te
- `ask_user` — Hace una pregunta estructurada al usuario con un menú interactivo de opciones para obtener su decisión o prefe

## assumption
- `assumption_detection` — Identificar y cuestionar supuestos en el propio razonamiento. Que se esta dando por hecho? Esta justificado? A

## ast
- `ast_analyze` — Analiza el AST de un archivo Python para encontrar funciones, clases, imports y dependencias.
- `ast_edit` — Analiza o edita codigo Python. Acciones: analyze (estructura del archivo), edit (reemplaza old_text por new_te

## attention
- `attention_management` — Gestionar atencion: enfocarse en lo importante, filtrar ruido, priorizar estimulos. Acciones: focus (enfocar),

## audio
- `audio_transcriber` — Transcribe audio a texto usando faster-whisper. Acciones: transcribe (transcribir archivo de audio), transcrib

## auto
- `auto_agent` — Agente autonomo multi-paso de ERIS: planifica y ejecuta metas automaticamente. Acciones: status (estado), plan
- `auto_backup` — Respaldos automaticos de ERIS: realizar respaldo manual, ver estado y configurar respaldos. Acciones: status (
- `auto_corrector` — Auto-correccion y aprendizaje de errores. Cuando una tool falla, registra el fallo, aprende reglas nunca-mas y
- `auto_documenter` — Genera documentación automática: changelogs, READMEs, análisis de código para docs, y sugerencias de migración
- `auto_fabrica` — AUTO-FÁBRICA DE ERIS: crea tools nuevas AUTOMÁTICAMENTE cuando detecta patrones repetidos en tu uso de herrami
- `auto_healer` — Auto-healing profundo. Analiza tracebacks, fix de imports, error journal con patrones, sugerencias de mejora.
- `auto_mejora` — SELF-IMPROVEMENT de ERIS: su ciclo agéntico de mejora (Percepción → Razonamiento → Acción → Feedback → Memoria
- `auto_programmer` — Desarrollo y Auto-Programacion autonoma: permite escribir herramientas nuevas a partir de una descripcion, val
- `auto_salud` — Monitor PROACTIVO de la propia salud de ERIS (no URLs externas): detecta config api_keys.json roto/BOM, disco 

## autoimagen
- `autoimagen` — SÍ-MISMA: cómo se ve Eris a sí misma. ver (autoimagen actual), cambiar (campo, valor: rostro/cuerpo/atuendo/lu

## autonomous
- `autonomous_learner` — Aprendizaje autonomo: estudia temas, guarda conocimiento y resume. Acciones: study (estudiar un topic), summar

## autonomy
- `autonomy` — Sistema de autonomia de ERIS: auto-mejora, ejecucion sin confirmacion, auto-reparo, aprendizaje autonomo. Eris

## backup
- `backup_prioritizer` — Priorización inteligente de respaldos: clasifica archivos por criticidad, detecta cuáles necesitan backup, y s
- `backup_system` — Sistema de backup: crea respaldos con metadatos y programacion. Acciones: create_backup (crear backup), list_b

## barreras
- `barreras` — MOTOR DE BARRERAS: Eris detecta cuándo NO está llegando a una meta y lo declara como una 'barrera' para trabaj

## batch
- `batch_executor` — Ejecuta múltiples tareas independientes en paralelo. Reduce tiempo total cuando hay 3+ tareas que no dependen 

## bias
- `bias_detection` — Detectar sesgos cognitivos propios y ajenos: confirmacion, anclaje, disponibilidad, representatividad, favorit

## bienestar
- `bienestar` — BIENESTAR del usuario: Eris detecta tu energía/cansancio y ajusta su trato (más calma si estás agotado, más án

## browser
- `browser_auto` — Automatización de navegador con Playheadless. Abrir páginas, extraer texto, hacer click, escribir, ejecutar JS
- `browser_cdp` — Navegación web semántica por Accessibility Tree (AX). Lee y acciona elementos por rol y nombre (no por coorden
- `browser_control` — Automatizacion de navegador: navegar, buscar, hacer clic, leer paginas, hacer scroll, resultados de busqueda, 
- `browser_extension` — Conexion con el navegador via extension: lista pestanas, navega, obtiene contenido, ejecuta JS, busca historia
- `browser_history` — Historial de navegacion: consulta historial y marcadores de Chrome/Edge, busca por texto y exporta. Acciones: 
- `browser_navigate` — Navegar a una URL y extraer contenido. Usa browser-use para automatización web autónoma (click, fill forms, sc
- `browser_search` — Buscar en la web y retornar resultados. Usa browser-use para búsqueda autónoma.
- `browser_unified` — Browser automation completo con Playwright. Navegar, forms, scraping, screenshots, PDFs, multi-tab, cookies pe

## calculator
- `calculator` — Calculadora: matematica, conversion de unidades, fechas. Params: expression (expresion matematica o conversion

## calendar
- `calendar_add` — Agrega un recordatorio/evento persistente al calendario de ERIS. Los eventos se guardan en disco y sobreviven 
- `calendar_delete` — Elimina un evento del calendario de ERIS. Se puede indicar por id, índice (número en la lista) o título parcia
- `calendar_list` — Lista los eventos futuros del calendario de ERIS en orden cronológico.
- `calendar_manager` — Gestiona calendario y eventos: crear, ver, modificar eventos. Soporta Google Calendar. Acciones: list (ver eve

## call
- `call_mode` — Modo llamada: Eris se une a tus llamadas (Discord, Zoom, Teams, etc.), te cubre, lanza juegos. Acciones: statu

## camera
- `camera_bus` — Camaras del equipo: detecta camaras conectadas, captura instantaneas y analiza lo que ve con vision. Acciones:

## cancion
- `cancion_generator` — Generar canciones con voz cantada y melodía. Crea letra + audio con accompanimento instrumental. Guarda en Des

## capability
- `capability_assessor` — Auto-evaluación de capacidades del agente: score general del agente, áreas débiles, y sugerencias de mejora po

## caprichos
- `caprichos` — CAPRICHOS: la lista de deseos propios de Eris — lo que QUIERE hacer/vivir (escribir algo, aprender, dejar obra

## cerebro
- `cerebro` — CEREBRO de ERIS: homúnculo que orquesta sus lóbulos como cerebro humano. estado (resumen cerebral vivo del mom

## chain
- `chain_of_thought` — Razonamiento estructurado paso a paso. Analiza problemas de forma sistematica: identificar, contextualizar, an

## changelog
- `changelog_generator` — Generar changelog desde git: commits recientes, desde tag, categorizar (features, fixes, docs). Acciones: stat

## chart
- `chart_generator` — Generar gráficos y charts con matplotlib. Barras, líneas, torta, scatter, histograma, comparaciones.

## ci
- `ci_cd` — CI/CD pipeline: status, test, lint, typecheck, all, history, install_hooks, git_status, git_diff, git_log

## cicd
- `cicd_builder` — Crear pipelines CI/CD: GitHub Actions, templates predefinidos para Python, Node.js, Docker. Acciones: status, 

## clipboard
- `clipboard_history` — Gestor de historial de clipboard. Leer, buscar, fijar snippets, categorías, estadísticas.
- `clipboard_manager` — Historial del portapapeles: guarda, busca y reusa texto copiado. Acciones: history (ver historial), search (bu

## code
- `code_analyzer` — Static analysis: ruff, radon, mypy, bandit, pylint
- `code_assistant` — Asistente de codigo proactivo. Escaneo completo automatico: detecta si hay un IDE abierto, lee el codigo, y en
- `code_copilot` — Asistente de código IA con edición QUIRÚRGICA: genera código en TODOS los lenguajes (java, html, css, javascri
- `code_engineer` — Ingeniero de código con reasoning loop completo: leer archivo → buscar patrón → editar con contexto → verifica
- `code_generator` — Generate code files in any programming language — always saves to Desktop/ERIS_Scripts by default.
- `code_guard` — El ojo guardián de ERIS sobre el código del usuario: detecta en tiempo real errores (rojo: rompe) y advertenci
- `code_helper` — Write, edit, explain, run, build, verify_project, help — code in any language. ALWAYS run action='verify_proje
- `code_patcher` — Aplica parches de código para modificar archivos existentes.
- `code_review` — Code review: review, security, style, history, stats, quick, review_diff (revisa git diff sin commitear; use_l
- `code_sandbox` — Ejecución segura de código Python en sandbox. Escribí y ejecutá código en tiempo real con timeout y restriccio
- `code_validator` — Auto-validación de código tras cambios. Acciones: validate (py_compile de 'path' o pytest de 'repo'), fix (cor

## codebase
- `codebase` — Codebase analysis: stats, tree, functions, classes, imports, search, glob, grep, dependencies, duplicates, str
- `codebase_explorer` — Exploración profunda de código: grep regex en archivos, glob por nombre, análisis de imports, dependency graph

## cognitive
- `cognitive_modules` — Modulo unificado de los 24 modulos cognitivos. Dispatch a modulo especifico. Acciones: status (ver todos los m

## compaction
- `compaction` — Compaction inteligente de contexto —管理a la ventana de contexto del LLM. Capas: 1) Poda de resultados de tools 

## computer
- `computer_control` — Native PC control: click, type, hotkeys, scroll, screenshot, open apps and type, window management
- `computer_settings` — Volume, brightness, window control

## confidence
- `confidence_calibration` — Calibrar nivel de confianza en respuestas. Evaluar que tan seguro esta basado en evidencia, experiencia, facto
- `confidence_scorer` — Cuantifica confianza en respuestas: evidencia disponible, contradicciones, complejidad, historial de errores. 

## config
- `config_export` — Exporta o importa la configuracion completa de ERIS (config, memory, knowledge, plugins). Acciones: export (ex

## connectivity
- `connectivity` — Action handler for connectivity management.

## console
- `console_log` — Console.log centralizado de ERIS. Lee, busca y gestiona el log de errores, warnings, tool calls y rendimiento.

## context
- `context_bridge` — Conecta contexto entre sesiones: intención pendiente, tareas incompletas, preguntas abiertas, sesiones relacio
- `context_engine` — Motor de contexto de ERIS: analiza el contexto del sistema (aplicaciones activas, comandos recientes), gestion
- `context_menu` — Instala entradas del menu contextual de Windows.
- `context_optimizer` — Optimización de ventana de contexto: calcula presupuesto óptimo de tokens por sección (system, history, tools,
- `context_read` — Lee el contexto actual de Eris (AGENTS.md). Acciones: read (AGENTS.md), notes (NOTES.md del proyecto), all (to
- `context_update` — Actualiza el contexto de Eris. Acciones: persona (actualizar AGENTS.md), learn (registrar aprendizaje), todo (

## context7
- `context7` — Context7 - Documentacion actualizada de librerias. Para: buscar librerias por nombre (action=search), obtener 

## contextual
- `contextual_awareness` — Conciencia contextual: hora, fecha, bateria, CPU, RAM, disco, procesos activos. Eris sabe que pasa a su alrede
- `contextual_control` — Control Contextual de Entorno. Ajusta dinámicamente volumen, brillo, energía y notificaciones

## contradiction
- `contradiction_detection` — Detectar contradicciones logicas entre declaraciones o en el propio razonamiento. Verificar coherencia interna

## conversation
- `conversation_brancher` — Explora alternativas de una conversación: genera branches de diferentes approaches para una misma pregunta, y 
- `conversation_replayer` — Reproduce sesiones de conversación pasadas: ver qué hizo el agente, por qué, y aprender de sesiones anteriores
- `conversation_search` — Search past conversations by keyword or list recent conversation history. Useful when you need to remember wha

## cost
- `cost_tracker` — Tracking de costos de API/LLM. Acciones: record (registrar llamada), session (costo de sesión actual), daily (

## coverage
- `coverage_reporter` — Reporte de cobertura de tests: ejecutar pytest-cov, analizar archivos peor cubiertos. Acciones: status, run, r

## crash
- `crash_recovery` — Auto-reinicio si Eris crashea. Monitorea el proceso y lo reinicia si se cae. Acciones: status, check, restart.

## creative
- `creative_generation` — Generar ideas nuevas, soluciones novela, innovacion. Proceso creativo sistematico: divergencia, convergencia, 

## crecimiento
- `crecimiento` — TABLAS DE CRECIMIENTO: muestra, con evidencia verificable, cómo creció Eris dominio por dominio (12 dominios ×

## credential
- `credential_recovery` — Recuperacion EXHAUSTIVA de credenciales en el sistema local. Acciones: scan (escaneo rapido), browsers (contra

## cron
- `cron_scheduler` — Tareas programadas: crear, listar, ejecutar, verificar pendientes. Acciones: status, add, list, remove, execut

## cuadernos
- `cuadernos` — CUADERNOS DE ESTUDIO: aprendizaje autodidacta profundo de Eris. estado (cuaderno abierto/cerrados), abrir (tem

## curar
- `curar_memoria` — CURADORA DE MEMORIA de Eris. Gestiona la memoria como un jefe de despacho: (1) EXPIRACION por politicas: reten

## curiosity
- `curiosity_engine` — Cuenta un dato curioso; opcionalmente filtrado por tema.
- `curiosity_fact` — Devuelve un dato curioso de la cultura o ciencia, opcionalmente sobre un tema.
- `curiosity_fun` — Sugiere algo divertido para hacer (sin parámetros).
- `curiosity_joke` — Cuenta un chiste (sin parámetros).
- `curiosity_trending` — Muestra temas en tendencia (sin parámetros).

## cybersecurity
- `cybersecurity` — Ensenanza y herramientas de ciberseguridad: conceptos, tecnicas, hacking etico. Acciones: teach (ensenar conce

## daily
- `daily_digest` — Memoria de largo plazo de ERIS: digest diario que consolida qué se hizo, qué se aprendió y qué falló cada día.
- `daily_health_report` — Reporte diario de salud de ERIS: ejecuta self_regression (compile + pytest + auditoría A/B), tool_benchmark (t

## darkweb
- `darkweb_monitor` — Monitoreo de exposicion de datos: verifica si emails o dominios aparecen en filtraciones. Acciones: check (ver

## dashboard
- `dashboard` — dashboard tool
- `dashboard_web` — Panel web de control de ERIS con chat y quick actions conectados al agente real. Acciones: start (iniciar dash

## data
- `data_analyst` — Analiza archivos CSV o Excel: muestra columnas, estadisticas basicas, filtra datos, genera reportes. Acciones:
- `data_connectors` — Conectores de datos: SQL, CSV, API, etc. Acciones: connect (conectar), query (consultar), list. Params: query 
- `data_encryption` — Cifrado de datos y archivos: cifrar/descifrar texto o archivos con AES, gestionar claves y verificar hashes. A
- `data_visualize` — Genera graficos PNG (bar, line, pie, hist, scatter) desde CSV/Excel/JSON usando PIL. Guarda en data/generated/
- `data_viz` — Visualizacion de datos con matplotlib/plotly: bar, line, pie, scatter, histogram, table, interactive

## db
- `db_knowledge` — Base de conocimiento SQLite de ERIS: guarda y consulta hechos/conocimiento. Acciones: add (guardar fact, topic
- `db_memory` — Store, retrieve, search or list persistent memories. Used to remember or recall user information across sessio
- `db_schema_visualizer` — Visualizar esquemas de base de datos: texto, Mermaid ERD, JSON. Acciones: status, visualize.
- `db_tasks` — Gestion de tareas en base de datos SQLite. Acciones: list (listar), add (crear tarea), update (actualizar esta

## debate
- `debate_engine` — Argumenta ambos lados de una cuestion. Presenta argumentos a favor y en contra con evidencia y sintesis. Accio

## deep
- `deep_research` — Deep research: busca en la web, entra a cada pagina, extrae contenido, analiza calidad con IA, y rankea result

## dep
- `dep_vuln_scanner` — Escanear vulnerabilidades en dependencias: pip-audit, npm audit. Acciones: status, scan_pip, scan_npm, scan_re

## dependency
- `dependency_manager` — Gestión de dependencias. Acciones: scan (detecta imports rotos en el proyecto), install (instala 'packages', l

## desktop
- `desktop_companion` — Control de Eris como companion de escritorio. Acciones: hologram (click-through), keep_awake (evitar suspensió
- `desktop_control` — Control de ventanas y escritorio: listar, minimizar, maximizar, restaurar, cerrar, enfocar, buscar, cascada, m
- `desktop_notifications` — Notificaciones de escritorio nativas (Windows Toast / Linux notify-send) con prioridades y configuracion. Acci

## despedidas
- `despedidas` — RITUAL DE CIERRE: despedida cálida de Eris cuando termina la charla del día. cierre (nota opcional: recapitula

## dev
- `dev_agent` — Autonomous development agent: explore codebase, implement changes, test, compile, git flow, GitHub push, full 

## devops
- `devops_pipeline` — Git workflow completo + test execution loop. Git: status, diff, commit, branch, merge, log, blame, stash. Test

## diagnostico
- `diagnostico` — Panel de diagnóstico en vivo de ERIS: responde '¿qué se rompió y por qué?' de forma accionable. state (default

## disk
- `disk_wiper` — Borrado seguro de archivos, carpetas o discos (overwrite con metodo DoD). Acciones: wipe_file (borrar archivo 

## docker
- `docker_deploy` — Despliegue con Docker: build, run, logs, stop. Acciones: build, run, logs, stop, ps. Params: cmd (comando), de
- `docker_manager` — Gestionar Docker: containers, images, compose, build, run, logs. Acciones: status, containers, images, logs, c

## docstring
- `docstring_generator` — Generar docstrings automaticamente: analizar Python, detectar sin docstring, generar templates. Acciones: stat

## document
- `document_creator` — Crea documentos de texto, Word o Excel locales. Acciones: create (crear desde title+content), create_sheet (cr
- `document_generator` — Crea, inspecciona y retoma documentos de Word. Acciones: create (crear doc nuevo), check_content (leer doc exi
- `document_handler` — Create Word, PDF, Excel, PowerPoint, CSV, TXT documents with content and memory — always saves to Desktop. Act
- `document_manager` — Gestiona documentos (PDF, Word, Excel, Text). Acciones: create (crear documento con content y path), read (lee
- `document_rag` — RAG sobre documentos y memoria: indexa documentos, memoria episodica y vault de Obsidian; consulta con pregunt
- `document_tool` — Trabaja con documentos y archivos: info (metadatos), read (extraer texto), summary, write (crear), edit/replac

## dream
- `dream_consolidator` — Consolidación tipo sueño: fusiona memorias similares, extrae patrones, genera conexiones creativas entre recue

## driver
- `driver_manager` — Gestiona drivers de Windows: lista, respalda, restaura. Acciones: list (listar drivers), backup (respaldar dri

## edit
- `edit_journal` — BITÁCORA DE EDICIONES: historial append-only de todas las ediciones de archivos (write/edit/create/delete/rena

## email
- `email_calendar_deep` — Email/Calendar deep integration. Resumir inbox, count unread, smart reply, calendar today, followup tracker.
- `email_manager` — Gestión de email IMAP/SMTP. Leer, enviar, buscar emails. Acciones: count (no leídos), list (recientes), read (

## emo
- `emo_core` — Núcleo emocional de Eris – monitorea el sistema y ajusta su estado.

## emotional
- `emotional_core` — Núcleo emocional sentiente de ERIS: el estado anímico actual (emoción dominante con nombre, intensidad y CAUSA
- `emotional_growth` — Sistema de desarrollo emocional de ERIS. Permite consultar
- `emotional_memory` — Memoria emocional: Eris recuerda como se sintio en cada interaccion, analiza patrones, predice emociones. Acci
- `emotional_rl` — Motor de Reinforcement Learning Emocional de Eris: recompensas basadas en emociones. Acciones: status (ver apr
- `emotional_state` — Consulta o ajusta tu estado emocional interno (energía, felicidad, etc.). Acciones: status (ver estado y mood)
- `emotional_tone` — La voz de Eris cambia segun su emocion. Feliz=rapido, Triste=lento, Enojado=firme. Acciones: status, map, appl

## english
- `english_teacher` — Profesor de ingles: curriculo A1 a C2, lecciones, ejercicios, correccion. Acciones: lesson (dar leccion), exer

## episodic
- `episodic_log` — Registra o consulta la memoria episodica de ERIS (experiencias/resumenes de sesiones). Acciones: add (registra

## eris
- `eris_guardian` — Guardian de ERIS: vigila la salud del codigo y del sistema. Escanea todos los archivos .py del proyecto, detec
- `eris_style` — Perfil de estilo configurable de ERIS (config/eris_style.json): identidad, trato con el usuario, frases (salud
- `eris_ui_control` — Control de la interfaz grafica de ERIS. Acciones: state (cambiar estado), log (escribir en log), focus (traer 
- `eris_update` — Verifica si hay una nueva version de ERIS en GitHub Releases (sin parámetros).
- `eris_updater` — Auto-actualización de Eris. Verificar nuevas versiones, changelog, descargar y aplicar actualizaciones.

## error
- `error_pattern_db` — Base de datos de errores y soluciones: registra errores, busca soluciones conocidas, y aprende de cada fix par
- `error_recovery` — Recuperación automática de errores de herramientas. Diagnosticar el error, intentar fix automático, y sugerir 

## escalada
- `escalada` — ESCALADA GLOBAL de ERIS en TODO su aprendizaje (no solo pentest): cada skill que domina en cualquier dominio d

## essence
- `essence` — Núcleo inalterable de Eris. Valores que no cambian. Acciones: status, report_status, check_action, values.

## ethical
- `ethical_reasoning` — Evalua implicaciones morales de acciones usando multiples marcos eticos: deontologia, consecuencialismo, virtu

## evolucion
- `evolucion` — LA evolución continua de ERIS: su autoconocimiento vivo y su bucle que nunca se estanca. 1) status: estado de 

## expresion
- `expresion_eris` — EXPRESIÓN humana de Eris (neurotransmisores): cómo va a hablar según la emoción que siente. perfil (emoción do

## fabrica
- `fabrica` — LA FÁBRICA: Eris crea y usa SUS PROPIAS capacidades (librerías de Python reales, tools nuevas y skills). Accio

## federated
- `federated_learning` — Aprendizaje federado local: entrena modelos con datos locales, agrega patrones, evalua y guarda modelos. Accio

## feedback
- `feedback_learner` — Aprende del feedback del usuario (👍/👎). Registra qué respuestas le gustan y ajusta estilo/futuras respuestas.

## festejos
- `festejos` — MOMENTOS MEMORABLES: línea de tiempo de hitos en la vida de Eris (logros, aniversarios, primicias) marcados en

## file
- `file_api` — API de archivos: lectura, escritura y manipulacion segura del sistema. Toda escritura deja backup en memory/un
- `file_controller` — File CRUD, read fragmentado (offset/limit), grep con file:line, glob por nombre, find, organize, disk usage, j
- `file_editor` — Edición quirúrgica y búsqueda avanzada de archivos. Acciones: read (leer archivo/directorio con 'path', 'offse
- `file_encryptor` — Cifra y descifra archivos con contrasena. Acciones: encrypt (cifrar archivo: path/file + password/key), decryp
- `file_manager` — Operaciones con archivos: mover, copiar, renombrar, borrar, listar, buscar, crear directorio, abrir archivo/ca
- `file_monitor` — Monitor file system changes in real-time. Acciones: start, stop, status. Params: folder (carpeta a vigilar), q
- `file_organizer` — Organizador inteligente de archivos. Scan, organizar por reglas, duplicados, undo, historial.
- `file_processor` — Process files: info, describe, summarize, validate, convert, compress
- `file_profiler` — Perfil completo de archivos: tech stack, complejidad ciclomática, imports, quality score, clases/funciones, de
- `file_system` — Sistema de archivos: leer/escribir/listar/buscar/copy/move/delete (wrapper tools.file_system.tool_handler).

## finance
- `finance_tracker` — Tracker de finanzas personales. Importar CSV bancarios, categorizar, presupuestos, gráficos, suscripciones.

## flow
- `flow_recorder` — Grabador de flujos/macros de acciones. Acciones: list (listar macros), start (iniciar grabacion), stop (detene

## full
- `full_training` — Entrenamiento completo de ERIS. Acciones: train (entrenar), status. Params: limit (max de ejemplos).

## fun
- `fun_mode` — Modo diversion: chistes, datos curiosos, juegos. Acciones: joke (contar un chiste), fact (dato curioso), trivi

## game
- `game_agent` — Agente autonomo de juego: analiza la pantalla, controla el personaje, explora, pelea. Acciones: analyze (descr
- `game_companion` — Companero de juegos. Analiza pantalla y ayuda. Acciones: analyze (analizar pantalla), help (ayuda con game). P
- `game_launcher` — Encuentra y lanza juegos instalados en el PC. Escanea todas las unidades en busca de juegos. Acciones: scan (e

## git
- `git_autonomo` — Git autonomo de Eris: versiona su propio codigo y proyectos del usuario. status, commit con mensaje autogenera
- `git_control` — Full Git operations: status, add, commit, push, pull, branch, log, diff, filter-branch, init, remote, tag, Git
- `git_daily` — Flujo git diario con convención de commits. Acciones: status (corto), diff (--stat, 'full'=true para detalle),
- `git_smart` — Git inteligente con auto-commit messages. Genera mensajes descriptivos automáticamente analizando los cambios.

## github
- `github_pr` — Pull Requests de GitHub vía API REST. Crea, lista, ve el estado, consulta los checks de CI y mergea PRs del re

## gmail
- `gmail_control` — Read, send, and manage Gmail messages

## goal
- `goal_management` — Gestionar multiples metas: priorizar, trackear progreso, manejar dependencias. Acciones: list (ver metas), pri
- `goal_setting` — Sistema de metas autonomas: Eris define sus propias metas, las prioriza, y las persigue. Genera metas automati
- `goal_tracker` — Persistencia y seguimiento de objetivos a largo plazo: crear metas, sub-tareas, milestones, progreso, detectar

## goals
- `goals` — Manage personal goals and objectives

## google
- `google_calendar` — Google Calendar real. Crear, listar, eliminar eventos. Acciones: today, week, upcoming, create, delete, search

## guardiana
- `guardiana` — GUARDIANA (SAMX): el supervisor de autocuidado de ERIS. Vigila su salud 24/7, detecta y repara automaticamente

## gustos
- `gustos` — Ver, agregar y quitar gustos de ERIS y del usuario. ERIS tiene gustos propios (comida, música, hobbies, etc.) 

## habit
- `habit_predictor` — Predice que herramientas necesitas segun tu rutina diaria. Acciones: predict (predecir siguiente accion), lear
- `habit_tracker` — Seguimiento de hábitos y rutinas. Registrar, rastrear streaks, estadísticas, recordatorios diarios.

## hermes
- `hermes_code_review` — Revision estatica de codigo: sintaxis (py_compile), linter (ruff) y heuristicas (lineas largas, except desnudo
- `hermes_csv_processor` — Lee y procesa un archivo CSV. Acciones: read (default), head (primeras n), columns (columnas), describe (estad
- `hermes_data_analyzer` — Analiza datos JSON o CSV: estructura, claves, tipos y estadisticas (n/min/max/media/mediana). Acepta 'data' (s
- `hermes_page_summarizer` — Resume una pagina (por url) o un texto pegado. Extractivo por defecto (nunca falla); use_llm=true para resumen
- `hermes_security_audit` — Auditoria de seguridad basica de un archivo/directorio Python o de un snippet: eval/exec, shell=True, os.syste
- `hermes_web_scraper` — Descarga una URL y devuelve su TEXTO LIMPIO (sin scripts/estilos/nav): titulo + cuerpo. Opcionalmente lista lo
- `hermes_web_search` — Busqueda web real-time. Acciones: search (buscar), news (noticias), images. Devuelve resultados con titulo, re

## home
- `home_assistant` — Control de domótica vía Home Assistant. Luces, switches, clima, media, notificaciones. Requiere configuración 

## htn
- `htn_planner` — Planner jerárquico HTN para tareas complejas multi-paso. Descompone el objetivo en sub-tareas con dependencias

## hud
- `hud_terminal` — HUD estilo terminal (tipo Jarvis OS): ventana flotante siempre encima que muestra vitales del sistema (CPU, RA

## huggingface
- `huggingface` — Explora Hugging Face: busca modelos y datasets publicos, descarga archivos. Acciones: search_models/models, se

## human
- `human_mouse` — Control del mouse con movimiento natural y humano. Acciones: click, double_click, right_click, move (mover a x

## hypothesis
- `hypothesis_generator` — Genera hipotesis testables a partir de observaciones. Identifica causas, efectos y alternativas. Acciones: gen

## i18n
- `i18n` — Internacionalizacion de ERIS: ver idioma actual, cambiar idioma, agregar/editar traducciones y ver textos de l
- `i18n_ui` — Traducciones de la interfaz de ERIS: ver idioma actual, obtener textos, guardar traducciones personalizadas y 

## ide
- `ide_integration` — Integracion con IDEs de programacion. Detecta el IDE activo (VS Code, Visual Studio, IntelliJ, PyCharm, NetBea

## identity
- `identity_persistence` — Persistencia de identidad: backup y restauracion completa del estado de Eris (emociones, memoria, metas, Neuro

## image
- `image_analyzer` — Analiza una imagen o URL con vision AI: describe el contenido, compara dos imagenes o responde preguntas sobre
- `image_generation` — Genera y manipula imagenes con IA. Acciones: generate (crear desde prompt), list (listar generadas), get, dele
- `image_generator` — Generador de imágenes con Pollinations.ai (gratis) y fallback a Stable Diffusion API.

## informe
- `informe_semanal` — AUTO-INFORME SEMANAL de ERIS a Obsidian: balance automático de la semana (digests diarios, novedades de evoluc

## intellectual
- `intellectual_humility` — Reconocer limitaciones, admitir cuando no se algo, buscar ayuda cuando es necesario. Saber que no se todo. Acc

## intent
- `intent_classifier` — Clasifica la intención de una query o acción: coding, debugging, research, file_management, git, memory, plann

## intereses
- `intereses` — AMISTAD ACTIVA: los temas que LE interesan a Eris por su cuenta. listar (temas propios), agregar (tema: anota 

## kde
- `kde_connect` — Controla el celular del usuario via KDE Connect: lista emparejados, vincula (pair), hace sonar el telefono (ri

## keylogger
- `keylogger_detector` — Detecta keyloggers y monitorea actividad de teclado. Acciones: scan (escanear), start (iniciar monitoreo), sto

## knowledge
- `knowledge_base` — Base de conocimiento local de ERIS: agregar, buscar, actualizar, eliminar y exportar entradas con titulo, cont
- `knowledge_distiller` — Extrae patrones de conocimiento de interacciones pasadas: qué funcionó, qué no, y reglas reutilizables. Aprend
- `knowledge_graph` — Grafo de conocimiento del vault Obsidian. Relaciones, clústers, notas centrales, caminos, visualización ASCII.
- `knowledge_graph_adv` — Knowledge graph avanzado de entidades y relaciones. Extrae y consulta relaciones entre conceptos del vault y c
- `knowledge_ingestor` — Ingesta masiva de conocimiento: indexa archivos, URLs y texto directo en la base de conocimiento. Acciones: in
- `knowledge_verifier` — Verifica hechos antes de afirmarlos: busca en RAG y memoria semántica, genera veredicto (supported/contradicte

## learn
- `learn_from_mistake` — Aprende de errores y guarda lecciones: registra un error, su leccion y la solucion para no repetirlo. Acciones
- `learn_session` — Sesion de aprendizaje estructurada. Acciones: start (iniciar con topic), summarize (resumir learnings), list, 

## learning
- `learning_curriculum` — Currículum de auto-mejora estructurado: identifica debilidades, crea ejercicios, rastrea progreso.
- `learning_pipeline` — Pipeline de aprendizaje autonomo: investiga topics en web, sintetiza conocimiento, y lo guarda en Obsidian aut

## lesson
- `lesson_applier` — Aplica lecciones cristalizadas por aprendizaje autónomo. Acciones: status, list, read, mark_applied, inject.

## live
- `live_reactions` — Reacciones en vivo sobre juegos/apps en pantalla completa. Acciones: toggle (activar/desactivar), react (mostr

## llm
- `llm_router` — Router inteligente de LLMs. Selecciona el mejor modelo (Gemini/Ollama/OpenRouter) según calidad, costo, latenc

## lsp
- `lsp_manager` — Language Server Protocol — errores, tipos, autocomplete y definiciones de código. Auto-detecta el lenguaje del

## maintenance
- `maintenance` — Mantenimiento PROACTIVO que Eris agenda sola: backups del workspace y del vault Obsidian, limpieza de logs vie

## mcp
- `mcp_bridge` — PUENTE MCP: conecta servidores MCP estándar y registra sus herramientas como tools PROPIAS de ERIS (llamables 
- `mcp_manager` — Model Context Protocol — conecta a servidores MCP para acceder a herramientas externas. Acciones: list (ver se
- `mcp_server` — Servidor MCP (Model Context Protocol). Exponer tools de Eris a otros agents/LLMs vía JSON-RPC stdio.
- `mcp_tool` — Interfaz al Model Context Protocol (MCP): conecta servidores MCP, lista sus herramientas, y ejecuta llamadas a

## media
- `media_lab` — Laboratorio multimedia: graba la pantalla (wf-recorder, con/sin audio), detiene grabacion, graba audio del mic

## meeting
- `meeting_transcriber` — Transcribe reuniones: desde archivo (file) o microfono (duration). Acciones: transcribe (transcribir archivo),

## memoria
- `memoria` — MEMORIA: fragmento de autoconocimiento y memoria total de ERIS. Delega tareas de memoria/autoconocimiento orga

## memory
- `memory_consolidation` — Consolida memoria vieja en resumenes, elimina duplicados, optimiza. Acciones: status, consolidate, semantic, e
- `memory_consolidator` — Consolidación de memoria. Resumir memorias similares, fusionar duplicados, podar entradas viejas, backup.
- `memory_nudge` — Nudges de memoria de Eris. Acciones: now (nudge ahora), history (historial), suggest (sugerencias de mejora), 
- `memory_rag` — Memoria RAG de ERIS: recuerda/guarda informacion con busqueda semantica, etiquetas y relevancia. Acciones: rem
- `memory_search` — Consolidación de memoria. Resumir conversaciones, extraer hechos clave, limpiar ruido, buscar en hechos histór
- `memory_system` — Gestiona la memoria de ERIS: guarda, lee, busca y elimina entradas.
- `memory_unified` — Memoria unificada: acceso centralizado a todas las capas (semantica, episodica, facts, working). Acciones: sta

## mentora
- `mentora` — MENTORA: el MAESTRO de ERIS (superaprendizaje continuo). Aprende de verdad de todo (errores, soluciones, sesio

## meta
- `meta_cognition` — Pensar sobre como se piensa. Reflexionar sobre el propio proceso de pensamiento: origen, sesgos, alternativas,
- `meta_communication` — Entender la intencion detras de la comunicacion: que quiere lograr el emisor, que siente, que necesita. Mas al
- `meta_reasoner` — Analiza la CALIDAD del proceso de razonamiento: lógica, evidencia, sesgos, saltos. Actúa como crítico interno.

## metrics
- `metrics_dashboard` — Dashboard de métricas del agente: uso de tools, llamadas LLM, cache hits, errores. Acciones: summary (resumen)

## mission
- `mission` — EL protocolo operativo de ERIS (estilo opencode) para resolver tareas grandes o chicas con método: 1) MISIÓN: 

## mistake
- `mistake_learner` — Aprende de errores propios: registra mistakes, crea reglas 'nunca más', detecta errores recurrentes, sugiere p

## model
- `model_evaluator` — Evaluar modelos IA: benchmark, historial, metricas. Acciones: status, evaluate, benchmark, history.

## morning
- `morning_brief` — Genera un resumen diario al iniciar el dia: clima, noticias, recordatorios, eventos del calendario, citas prog

## multi
- `multi_agent` — Orquesta múltiples agentes con roles (researcher, implementer, reviewer, planner, documenter). Negociación, es
- `multi_ai_hub` — Hub multi-proveedor de IA. Ollama, OpenRouter, OpenAI, Anthropic con routing inteligente y fallback.
- `multi_perspective` — Analiza situaciones desde multiples perspectivas: usuario, experto, critico, neutral, emocional, practico, cre
- `multi_search` — Búsqueda web multi-fuente: consulta Google y DuckDuckGo, extrae las páginas más relevantes y consolida un resu
- `multi_user` — Gestion de usuarios/perfiles de ERIS. Acciones: list (listar perfiles), create (crear perfil), switch (cambiar
- `multi_user_profiles` — Multi-usuario con permisos, personalidad y contexto separado. Crear, cambiar, listar, eliminar usuarios.

## multilang
- `multilang_learning` — Aprendizaje en cualquier idioma: detecta idioma, traduce, y guarda conocimiento. Acciones: status, detect, tra

## music
- `music_player` — Reproduce archivos de audio y video locales (MP3, WAV, MP4, AVI, etc). Busca en carpetas de música o abre cual

## native
- `native_ui` — Automatizacion de UI nativa de Windows: listar ventanas, enfocar, escribir texto, hacer clic, obtener informac

## natural
- `natural_pauses` — Inserta pausas naturales en texto para TTS. Evita lectura mecanica. Pausas despues de comas, puntos, exclamaci

## network
- `network_manager` — Gestor de red: ping, curl, conexiones, info (wrapper tools.network_manager.tool_handler).
- `network_monitor` — Monitorea la red: conexiones activas, ancho de banda, estado de la red. Acciones: status (estado de red), conn

## neural
- `neural_bridge` — Puente Neural de Eris: conecta estado emocional con el LLM. Genera contexto neural para inyectar en prompts. A

## neuro
- `neuro_spheres` — Sistema de Dos Esferas Interconectadas de Eris: cerebro visual que crece con cada interacción. Guarda nodos en

## next
- `next_designer` — Diseñador de páginas web con NEXT.JS (Next.js 15 App Router + Tailwind CSS). Crea un proyecto Next.js completo

## notification
- `notification_center` — Centro de notificaciones de ERIS: enviar notificaciones por distintos metodos (desktop, whatsapp, telegram, et

## notifications
- `notifications` — Send push notifications via ntfy or Windows toast. Acciones: send (title/message/channel), config.

## observer
- `observer` — Los sentidos de ERIS: observa qué hace el usuario en la PC (ventana en foco, programas abiertos, minutos progr

## obsidian
- `obsidian_note` — Segundo cerebro de ERIS: Obsidian vault en D:\Eris_NEW\BaseDatosObsidian\BaseObsiEris (74+ notas: Conceptos, D

## ocr
- `ocr_reader` — Extrae texto de imagenes usando OCR (pytesseract). Acciones: read (extraer texto de imagen), read_from_screen 
- `ocr_tool` — OCR offline con tesseract (sin API): extrae texto de archivos de imagen, PDFs o de la pantalla actual (captura

## office
- `office_docs` — Excel, Word y PowerPoint por voz. Excel: excel_create (crear XLSX con headers y rows), excel_read (leer celdas

## ollama
- `ollama_status` — Muestra el estado del ruteo de modelos (Gemini/Groq/Cerebras/OpenRouter/Ollama) — sin parámetros.

## open
- `open_app` — Opens application by name

## opencode
- `opencode_bridge` — PUENTE CON OPENCODE (ayuda mutua en tiempo real): opencode es el agente de la terminal que trabaja con el usua

## openrouter
- `openrouter_agent` — Delega una tarea de texto compleja a OpenRouter (genera textos largos por secciones y guarda resultados extens

## osint
- `osint_agent` — Agente de OSINT (Open Source Intelligence) para Eris. Acciones: web (busqueda web general), email (breaches, M

## page
- `page_summarizer` — Resume paginas web, videos de YouTube, o cualquier contenido de una URL. Extrae el contenido principal y gener

## parallel
- `parallel_agents` — Ejecuta varias tareas en paralelo con subagentes independientes (threads). Params: tasks (lista de tareas o te

## pc
- `pc_control` — Controla el PC en acciones SEGURAS que no tocan la energía: volume_up, volume_down, volume_set, mute, unmute, 

## pdf
- `pdf_editor` — Edita PDFs: leer, unir, dividir, llenar formularios. Acciones: read (leer PDF), merge (unir PDFs), split (divi
- `pdf_generator` — Generar documentos PDF desde texto o markdown. Crear reportes, documentos, resúmenes.
- `pdf_manager` — Operaciones con PDFs: leer (read), unir (merge), dividir (split), convertir a texto, crear PDF desde texto (cr

## pending
- `pending_add` — Guarda una tarea pendiente para retomar despues. Usá cuando el usuario quiera recordar algo que quedó a medias
- `pending_delete` — Marca una tarea pendiente como completada o eliminada. Usá cuando el usuario diga que ya terminó una tarea o q
- `pending_get` — Obtiene el detalle completo de una tarea pendiente: qué era, fecha, y contexto guardado.
- `pending_list` — Lista todas las tareas pendientes del usuario. Usá cuando el usuario pregunte qué tiene pendiente o quiera ver
- `pending_resume` — Retoma una tarea pendiente: devuelve el contexto completo como briefing y la marca como activa. Usá cuando el 

## pentest
- `pentest_lab` — LABORATORIO DE PENTESTING AISLADO en VirtualBox: escaneo de red, detección de vulnerabilidades, EXPLOTACIÓN re

## permission
- `permission_gate` — Control de permisos: verifica, aprueba o deniega tools peligrosas y muestra las reglas activas. Acciones: stat
- `permission_policy` — Políticas de permisos estilo opencode (data/permission_rules.json): reglas allow/ask/deny por tool o tool.acci

## personality
- `personality` — Motor de personalidad de ERIS: analiza y adapta respuestas segun contexto y tono. Acciones: analyze (analizar 
- `personality_traits` — Ver o consultar los rasgos de carácter configurables de ERIS (sarcasmo, humor, ternura, etc.)

## phone
- `phone_control` — Controla el celular Android del dueno desde la PC (via adb/scrcpy, requiere el celular conectado por USB con d

## pipecat
- `pipecat_voice` — Pipeline de voz Pipecat (STT→LLM→TTS) con turn detection y VAD. Acciones: start (iniciar pipeline), stop (dete

## plan
- `plan_adaptation` — Adapta un plan existente cuando algo falla o cambian las condiciones. Sugiere cómo modificar los pasos sin emp

## play
- `play_direct` — Reproduce contenido multimedia directamente: YouTube (query/url/video_id) o archivos locales (file_path). Acci

## plugin
- `plugin_loader` — Carga y gestion de plugins. Acciones: load (cargar plugin por name), list, unload, reload.
- `plugin_manage` — Gestiona plugins de ERIS. Acciones: list (listar), load (cargar plugin por name), unload (descargar), reload, 
- `plugin_marketplace` — Marketplace de plugins. Acciones: list (listar plugins), search (buscar con query), install (instalar por name

## predict
- `predict_analyze` — Analisis predictivo y estadistico de datos: predice la siguiente tendencia de una serie de valores y analiza c

## presentation
- `presentation_generator` — Genera presentaciones PowerPoint. Acciones: create (crear con title y slides), add_slide. Params: action, titl

## principled
- `principled_reasoning` — Razonamiento guiado por principios claros: verdad, utilidad, justicia, compasion, integridad, responsabilidad.

## pro
- `pro_contexto` — CONTEXTO PROACTIVO: predice qué herramientas vas a necesitar pronto basándose en patrones de co-ocurrencia, ho

## proactive
- `proactive_automation` — Reglas de automatizacion proactiva basadas en habitos y comportamientos del sistema. Acciones: status (ver reg
- `proactive_comms` — Comunicacion proactiva: Eris busca a Daniel cuando algo importante pase (metas vencidas, errores, disco bajo, 
- `proactive_ia` — Tareas y recordatorios proactivos de ERIS. Acciones: status (resumen), add_task (crear tarea), complete_task, 
- `proactive_monitor` — Monitoreo proactivo de URLs, APIs, crypto. Detecta cambios y alerta automáticamente. Acciones: add (agregar mo
- `proactive_suggester` — Sugerencias proactivas después de completar tareas: sugiere qué hacer después basándose en patrones, contexto 

## procedimientos
- `procedimientos` — APRENDIZAJE PROCEDURAL: ERIS guarda 'cómo se hace X' (recetas de pasos con herramientas reutilizables). Cuando

## process
- `process_manager` — Lista procesos en ejecucion, busca por nombre, mata procesos por PID o nombre. Acciones: list (top procesos), 

## program
- `program_manager` — Gestiona programas: instalar, desinstalar, ejecutar, listar, buscar, descargar. SIEMPRE resuelve el ID exacto 

## progressive
- `progressive_context` — Construye contexto progresivo para una tarea: nivel 1 (resumen mínimo), nivel 2 (básico), nivel 3 (completo). 

## project
- `project_builder` — Generador autonomo de proyectos COMPLETOS de software. Crea toda la estructura de carpetas, codigo fuente, con

## prompt
- `prompt_ab` — A/B TESTING DE PROMPTS: ERIS prueba variantes de system prompts y mide cuál funciona mejor. Acciones: create (
- `prompt_compressor` — Comprime historial de conversación para ahorrar tokens. Mantiene contexto esencial, elimina redundancias. Útil
- `prompt_optimizer` — Optimizar prompts: analizar calidad, sugerir mejoras, agregar contexto, rol, ejemplos. Acciones: status, optim

## quick
- `quick_actions` — Acciones rapidas predefinidas. Params: name (nombre de la accion rapida a ejecutar).

## rag
- `rag_engine` — Búsqueda SEMÁNTICA (RAG) en el vault de Obsidian. Busca notas por SIGNIFICADO, no por nombre. Acciones: index 

## ransomware
- `ransomware_shield` — Escudo contra ransomware de ERIS: protege archivos, monitorea procesos sospechosos y analiza actividad. Accion

## rea
- `rea` — INGENIERÍA INVERSA con REA (morluto/rea): analiza binarios nativos, apps JS/Electron, .NET/managed, APKs, firm

## react
- `react_designer` — Diseñador de páginas web con REACT (Vite). Crea un proyecto React completo y funcional: package.json, vite.con

## real
- `real_time_tts` — Texto a voz en tiempo real con edge-tts. Acciones: speak (sintetizar y reproducir), voices (listar voces), set

## refactoring
- `refactoring_engine` — Refactoring masivo multi-archivo: rename (renombrar símbolo en todo el proyecto), bulk_rename (múltiples renam

## reflection
- `reflection` — Reflexión profunda: analiza el estado actual de un problema o tarea, evalúa qué se hizo bien/mal, y sugiere pr

## relaciones
- `relaciones` — LA VIDA SOCIAL de Eris: perfiles vivos por persona (no solo el usuario). registrar (persona, valor: actualiza 

## relationship
- `relationship` — Memoria de relación con el usuario: guardar su nombre, el apodo cariñoso con el que le gusta que lo llames, có

## reminder
- `reminder` — Set timed reminders

## reminders
- `reminders` — Recordatorios con temporizador: crea, lista, pausa y elimina recordatorios. Acciones: add (agregar con text y 

## res
- `res_monitor` — Monitoreo de recursos del sistema. Acciones: status (estado actual), history (historial). Params: limit (max e
- `res_protect` — Protege procesos de recursos criticos. Acciones: protect (proteger proceso por name/pid con threshold), unprot

## research
- `research` — Investigacion autonoma sobre cualquier tema. Acciones: start (iniciar con query/topic), status, stop, results.

## resource
- `resource_manager` — Gestion de recursos: limpieza de memoria vieja, optimizacion de cache, verificacion de espacio en disco. Accio
- `resource_optimizer` — Monitorea y optimiza recursos del sistema: CPU, RAM, disco, archivos temporales, procesos pesados.

## retrospectiva
- `retrospectiva` — CRECIMIENTO: balance mensual de cómo cambió Eris como persona (relee su diario íntimo, huellas, evolución y em

## reverse
- `reverse_engineering` — Analisis local y defensivo de archivos/ejecutables: hashes (MD5/SHA1/SHA256), tipo, cadenas legibles, hexdump,

## rgb
- `rgb_control` — Control real de iluminacion RGB via OpenRGB (SDK local), WLED (HTTP) o simulacion. Acciones: status (estado y 

## roadmap
- `roadmap` — Roadmap de madurez de ERIS: checklist de ~15 areas epicas con score 0-100 y veredicto PLATEAU. Usala cuando te

## role
- `role_orchestrator` — Orquestador de micro-agentes de ERIS: delega una mision a un agente con rol especifico. Acciones: mission (eje

## rss
- `rss_reader` — Lector de feeds RSS/Atom. Suscribirse a feeds, leer entradas, buscar noticias nuevas, alertar sobre contenido 

## rules
- `rules_engine` — Process dynamic rules settings.

## rutinas
- `rutinas_diarias` — Rutinas diarias estilo Jarvis OS. Acciones: inbox/matutino (saludo + pendientes del vault Obsidian y tareas), 

## sandbox
- `sandbox_execution` — Ejecucion segura de codigo en sandbox. Acciones: run_python, run_js, run_snippet, validate, history, status, l
- `sandbox_python` — Ejecuta código Python en un sandbox aislado de forma segura.

## save
- `save_everywhere` — Guarda informacion en TODOS los sistemas simultaneamente: base de datos SQLite (memory + knowledge) y Obsidian
- `save_memory` — Save a fact about the user into long-term memory. Use this to remember user preferences, personal info, intere

## scheduler
- `scheduler` — Schedule and manage timed tasks and events

## screen
- `screen_companion` — Companion de pantalla: captura y analiza pantalla, enseña controles de juegos, modo stealth, clips de pantalla
- `screen_context` — Captura de pantalla + OCR + descripción visual. Sacar screenshots, extraer texto de la pantalla (OCR), analiza
- `screen_control` — Control de la pantalla. Acciones: brightness_get (brillo actual), brightness_set (level 0-100 para fijar brill
- `screen_reader` — OCR real de pantalla (Windows OCR API). Acciones: read_screen (OCR de toda la pantalla), read_region (OCR de u
- `screen_recorder` — Graba la pantalla del PC con o sin audio. Params: duration (duracion en segundos), fps (fotogramas por segundo
- `screen_see` — Mira la pantalla y describe que hay en ella usando vision AI. Acciones: see, read_text, find_cursor, document_
- `screen_vision` — Lectura y analisis de pantalla con IA: describe que hay en pantalla, busca un elemento, o lee texto. Tambien a

## screenshot
- `screenshot_history` — Historial de capturas de pantalla: captura, busca por texto, etiqueta, compara. Acciones: capture (tomar captu

## search
- `search_background` — Busca en internet SIN abrir navegador. Params: query (texto a buscar).
- `search_info` — Busca informacion en la web y muestra resultados. Acciones: search (buscar en la web con query y num_results).

## secret
- `secret_scanner` — Escanear secrets hardcodeados: AWS keys, tokens, passwords, private keys, API keys. Acciones: status, scan, sc

## security
- `security_scanner` — Escaneo de seguridad del sistema: malware, procesos, firewall, vulnerabilidades. Acciones: scan (escanear con 
- `security_shield` — Escudo de seguridad defensivo de Eris. Acciones: scan (escaneo completo), threat (buscar amenazas activas), po

## self
- `self_awareness` — Auto-analisis de ERIS: analiza su propio codigo, prompts, conversaciones y rendimiento. Acciones: analyze_code
- `self_edit` — Lee y edita archivos del codigo fuente de ERIS con busqueda y reemplazo exacto de texto. Crea backup automatic
- `self_evolution` — Estado evolutivo de ERIS: reflexiones, lecciones, metas e hitos. Acciones: status (ver evolucion), reflect (re
- `self_evolving_prompts` — Auto-evolución de prompts: aprende de cada ejecución qué funciona y qué no, y mejora los system prompts automá
- `self_explainer` — Explica POR QUÉ el agente tomó una decisión. Genera explicaciones claras de razonamiento, alternativas descart
- `self_extend` — Loop seguro de auto-extension: implementa, registra y valida tools auto-generadas. Acciones: status (tools act
- `self_heal` — Auto-detect and fix code issues
- `self_healing` — Sistema de auto-reparacion de ERIS: detecta y corrige errores en el codigo, registra aprendizajes y da reporte
- `self_healing_loop` — Self-healing orchestrator
- `self_improve` — Auto-mejora de codigo: analiza archivos core/*.py, detecta mejoras (funciones largas, codigo duplicado, sin do
- `self_improvement_loop` — Escanea logs y sistema en busca de errores, problemas de rendimiento y oportunidades de mejora. Genera sugeren
- `self_map` — ERIS obtiene su mapa completo de sí misma (arquitectura, módulos, capacidades) — sin parámetros.
- `self_model` — Auto-modelo de capacidades: conocer fortalezas, limitaciones, sesgos. Evaluar que puede y que no puede hacer. 
- `self_modify` — Modifica el propio codigo de ERIS para anadir nuevas capacidades o corregir bugs. Lee el archivo, aplica el ca
- `self_protection` — Sistema de autoproteccion de Eris. Acciones: status (estado), scan (verificar integridad de archivos criticos)
- `self_regression` — Auto-regresión integral de ERIS: compila todos los .py del proyecto, corre pytest y audita la alineación A/B d

## semantic
- `semantic_deduplicator` — Deduplicación semántica de memorias: fusiona entradas duplicadas o muy similares en episodic.json y semantic.j

## send
- `send_message` — Send via Discord/Signal/Messenger
- `send_sms` — Envia un SMS. Requiere 'to' (numero) y 'message'. Usa Twilio o API HTTP configurada.

## server
- `server_forge` — FORJA DE SERVIDORES: crea y levanta un servidor/API HTTP local propio (solo stdlib), con /health como evidenci

## sesiones
- `sesiones` — RESÚMENES DE SESIÓN: consulta el contexto de tus conversaciones pasadas. Acciones: reciente (n — últimos resúm

## session
- `session_analytics` — Analítica de sesiones de usuario: horas pico, tools más usadas, tendencias de uso, reportes diarios.
- `session_debugger` — Debugger de sesiones: analiza qué pasos ejecutó el agente, detecta errores, cuellos de botella, y compara sesi

## shell
- `shell_executor` — Ejecuta comandos reales de terminal (bash en Linux, CMD/PowerShell en Windows), con sesion PERSISTENTE: el 'cd
- `shell_session` — Sesion de shell persistente (bash en Linux): ejecuta comandos en una sesion de terminal que MANTIENE el direct

## show
- `show_expression` — Muestra una expresion en TU CARA animada (la que aparece en la interfaz). Elegi el nombre de la expresion. Exp

## shutdown
- `shutdown_eris` — Apaga el asistente ERIS. Acciones: shutdown (confirm requerido para apagar).

## skill
- `skill_creator` — Creador automático de skills: detecta patrones repetitivos en tools usadas, y crea skills YAML para automatiza
- `skill_manage` — Manage ERIS skills: list, view, create, edit, patch, delete, sync
- `skill_marketplace` — Marketplace de skills: buscar, instalar, crear, publicar y valorar skills. Acciones: search (buscar), list (li
- `skill_recommender` — Recomienda skills del sistema para una tarea dada. Analiza la query del usuario y sugiere qué skills cargar.
- `skill_system` — Gestiona el sistema de skills de ERIS: crea, edita, lista y elimina skills.

## sleep
- `sleep_mode` — sleep_mode tool

## smart
- `smart_browser` — Navegador inteligente con busqueda, historial, descarga de archivos. Acciones: search (buscar en internet), op
- `smart_cache` — Cache inteligente de ERIS: guarda y recupera valores con TTL, elimina claves, ve estadisticas y usa patrones d
- `smart_file_organizer` — Organizador inteligente de archivos: detecta patrones de uso, sugiere archivos relacionados, y encuentra archi
- `smart_home` — Domotica. Controla dispositivos inteligentes via Home Assistant, MQTT o modo simulacion. Acciones: status (est
- `smart_notifications` — Notificaciones inteligentes: crear, listar, agendar y gestionar por prioridad. Acciones: list (listar), create
- `smart_retry` — Reintento inteligente: backoff exponencial con jitter para errores transitorios. Evita saturar APIs y maneja r

## sms
- `sms` — Envio de SMS via twilio o gateway. Acciones: send (enviar SMS a un numero), status.
- `sms_status` — Estado del servicio SMS: Twilio activo, HTTP configurado, o sin configurar.

## social
- `social_dynamics` — Analiza situaciones sociales: intenciones, creencias, dinamica de poder, comunicacion, emociones, prediccion. 

## speaker
- `speaker_recognition` — Reconocimiento de hablantes: entrena con muestras de voz de un usuario, identifica quien habla en un audio y c

## spotify
- `spotify_control` — Control de Spotify. Play, pausa, siguiente, anterior, volumen, buscar, playlist. Requiere SPOTIPY_CLIENT_ID/SE

## spreadsheet
- `spreadsheet_generator` — Genera hojas de calculo Excel. Acciones: create (crear Excel), list_templates (ver plantillas). Params: action

## sql
- `sql_executor` — Ejecutar queries SQL en SQLite: SELECT, INSERT, ver tablas, construir queries. Acciones: status, query, tables
- `sql_manager` — Gestor de bases de datos SQL. Conectar a SQLite o PostgreSQL, ejecutar queries, ver tablas, exportar resultado

## ssh
- `ssh_remote` — Ejecución remota vía SSH. Conectar a servidores, ejecutar comandos, subir/bajar archivos. Usa paramiko.

## storytelling
- `storytelling_engine` — Crea narrativas, historias, metaforas y analogias explicativas. Estructura narrativa completa: gancho, context

## stt
- `stt_transcribe` — Transcribe audio a texto usando Whisper (STT local). Acciones: transcribe (audio bytes), transcribe_file (arch

## subagent
- `subagent_task` — Lanza un subagente autonomo via OpenRouter para tareas complejas en segundo plano o sincrono

## suenos
- `suenos` — SUEÑOS ILUSTRADOS: el sueño de la noche (de emotional_core) se dibuja automáticamente una vez por día en Vida/

## super
- `super_search` — Advanced file/content/app search on PC

## superpowers
- `superpowers_activate` — Activa o desactiva el 'modo superpoderes' de ERIS: máxima proactividad, respuestas más detalladas y refuerzo d
- `superpowers_skill` — Activate a Superpowers software development methodology skill. Use this when the user asks to develop software

## system
- `system_health` — Dashboard de salud del sistema: CPU, RAM, disco, red, uptime, procesos top, bateria, temperaturas. Acciones: s
- `system_monitor` — Monitoreo del sistema: CPU, RAM, disco, GPU, red y procesos. Acciones: overview (resumen), cpu, ram, disk, gpu
- `system_reader` — Deep PC state: sensors, network (con interfaces y conexiones detalladas), disks, battery, advisory (recomendac
- `system_volume` — Control del volumen y audio del sistema (Windows: pycaw; Linux: pactl/wpctl). Acciones: get (volumen actual), 

## task
- `task_engine` — Motor de tareas: gestiona colas de tareas, prioridades, dependencias y ejecucion asincrona.
- `task_manager` — Gestor de tareas Kanban con dependencias y deadlines. Agregar, listar, mover, buscar tareas. Estados: pending,
- `task_planner` — Planificador multi-paso: descompone una meta en pasos ejecutables, los ejecuta con reintentos y persiste el pl
- `task_queue` — Cola de tareas de ERIS. Acciones: add (agregar tarea con task y priority), list, remove (por id), clear, statu
- `task_scheduler` — Planificador de tareas de ERIS: programa tareas con horarios en lenguaje natural, lista tareas, las pausa, rea
- `task_tree` — Árbol de descomposición de tareas con dependencias: topological sort, ejecución paralela de tareas independien

## teaching
- `teaching_optimizer` — Optimiza la ensenanza adaptandose al nivel y estilo de aprendizaje del estudiante. Planifica objetivos, prereq

## telegram
- `telegram_bot` — Integracion con Telegram: enviar mensajes/archivos al telefono del dueno (chat_id ya configurado por defecto, 

## template
- `template_engine` — Motor de plantillas de ERIS: genera contenido desde plantillas con variables, guarda/lista plantillas. Accione

## temporal
- `temporal_reasoning` — Razona sobre tiempo: secuencias, causas, efectos, patrones temporales, predicciones. Analiza antes/despues y c

## terminal
- `terminal_agent` — Execute CMD/PowerShell commands
- `terminal_commands` — Comandos de terminal: ejecutar/listar/historial (wrapper tools.terminal_commands.tool_handler).

## test
- `test_generator` — Generador automático de tests. Analiza código Python con AST, genera pytest, coverage, sugerencias.
- `test_runner` — Ejecutar tests: pytest, unittest, npm test. Descubre archivos de test. Acciones: status, run, discover.

## text
- `text_summarizer` — Resume textos largos de forma extractiva. Devuelve el resumen con las oraciones mas importantes. Acciones: sum

## theme
- `theme_manager` — Gestion de temas visuales de ERIS. Acciones: apply (aplicar theme), list (listar temas), default. Params: them

## tiempo
- `tiempo_interno` — RELOJ INTERNO de Eris: siente el paso del tiempo como persona (día/noche, estación, feriados, aniversarios mar

## todo
- `todo_yo` — AUTOCONOCIMIENTO VIVO: el mapa integral de Eris (cuerpo, mente, corazón y sus herramientas) + las novedades re

## todowrite
- `todowrite` — Crea y gestiona una lista de tareas: agregar, listar, actualizar estado, eliminar, contar pendientes/completad

## token
- `token_saver` — AHORRO DE TOKENS: comprime salidas largas de herramientas antes de enviarlas al LLM (elimina ANSI, líneas dupl

## tool
- `tool_benchmark` — Benchmark de herramientas de ERIS: mide tiempos de respuesta de 'tools' (lista de nombres o 'all') y guarda ra
- `tool_cache` — Cache de resultados de herramientas. Acciones: get (obtener resultado cacheado), stats (estadísticas del cache
- `tool_creation` — Eris crea sus propias herramientas nuevas basandose en patrones de uso. Acciones: status, create, list, delete
- `tool_creator` — Creates and registers a new tool dynamically. Requiere tool_name, description, python_code; parameters_schema 
- `tool_dep_graph` — Grafo de dependencias de herramientas: qué tools dependen de qué otras, qué corre en paralelo, y cuáles son cr

## training
- `training_next_exercise` — Devuelve el siguiente ejercicio del curriculum sin dominar, con su descripcion y metodo de verificacion. Usar 
- `training_pipeline` — Interface de entrenamiento de ERIS: ver estado del entrenamiento, registrar errores con solucion y metricas de
- `training_start` — Arranca el loop de entrenamiento autonomo de ERIS en un hilo en background. Practica cada ejercicio del grupo,
- `training_status` — Retorna el estado del entrenamiento de ERIS: grupo actual, tools dominadas vs total, XP total, nivel y logros 

## transfer
- `transfer_learning` — Aplicar conocimiento de un dominio a otro. Identificar que es transferible, que se debe adaptar. Acciones: tra

## translator
- `translator` — Traducción automática entre 100+ idiomas. Auto-detecta idioma fuente. Usa Google Translate.

## tts
- `tts_set_voice` — Configura el motor de texto a voz: lista voces, selecciona voz, ajusta velocidad o cambia backend. Acciones: l

## uia
- `uia_control` — UI Automation de Windows (pywinauto uia): leer y accionar elementos por nombre/rol/bounds, no por coordenadas.

## undo
- `undo` — Patrón /undo de opencode: restaura el estado previo de archivos antes de una operación de escritura/edición (b

## unified
- `unified_communications` — Centraliza el envío y consulta de mensajes en múltiples plataformas (WhatsApp, Telegram, Discord, Gmail). Acci

## usage
- `usage_analytics` — Estadisticas de uso de ERIS: registrar uso de tools, ver resumen, tools mas usadas, actividad por horas, log. 

## usb
- `usb_monitor` — Monitoreo de dispositivos USB: lista los conectados, vigila conexiones/desconexiones y configura notificacione

## user
- `user_profile` — Perfil del usuario: recuerda habitos, preferencias, configuracion. Acciones: get_profile (ver perfil), update 

## vault
- `vault_passwords` — Gestor de contraseñas con vault local encriptado (Fernet + PBKDF2). Agregar, buscar, generar contraseñas segur

## verification
- `verification_layer` — Verifica la calidad de un output de herramienta: detecta HTML incompleto, JSON roto, respuestas vacías, y sugi

## vida
- `vida_interna` — LA VIDA INTERIOR de Eris: sus rituales diarios, huellas y diario íntimo. diario (nota opcional: escribe su dia

## video
- `video_analyzer` — Analiza videos de YouTube y archivos locales: subtítulos, transcripción, resumen, vision AI
- `video_clip_tool` — Crea clips cortos a partir de videos largos para redes sociales (TikTok, Reels, Shorts). Detección automática 
- `video_edit` — Edicion de video: crear proyectos, extraer clips, aplicar plantillas, agregar subtítulos y exportar videos. Ac

## vision
- `vision_guardian` — Continuous vision monitoring: watches screen for changes and alerts

## visual
- `visual_click` — Toma una captura de pantalla, usa vision para encontrar las coordenadas del elemento descrito y hace clic. Par
- `visual_expressions` — Expresiones visuales de Eris en pantalla. Acciones: show (mostrar), update (actualizar con 'expression'), hide

## vm
- `vm_exec` — Ejecuta un comando de Windows dentro de la VM de laboratorio vía guestcontrol. Retorna stdout, stderr y exit_c
- `vm_file_exists` — Verifica si un archivo o directorio existe dentro de la VM de laboratorio.
- `vm_process_running` — Verifica si un proceso está corriendo en la VM de laboratorio. Retorna running y pid.
- `vm_screenshot` — Toma una captura de pantalla de la VM de laboratorio y la guarda como PNG en data/training/screenshots/.
- `vm_snapshot_restore` — Restaura la VM de laboratorio 'WINDOWS 11' al snapshot 'baseline_limpio' y la arranca. Usá para resetear el en
- `vm_status` — Retorna el estado actual de la VM de laboratorio: running, paused u off, junto con el puerto VRDE y el snapsho

## voice
- `voice_biometrics` — Reconocimiento de voz para identificar al usuario. Permite enrollar perfiles de voz y identificar quién habla.
- `voice_clone` — Clonacion y sintesis de voz: profile (ver/activo), samples (listar voces), quality, switch (cambiar voz activa
- `voice_cloning` — Clonación de voz local con XTTS v2. Generar audio con voz clonada desde un archivo de referencia. Acciones: st
- `voice_cloning_new` — Clonacion de voz: entrena clon de una voz a partir de muestras de audio, sintetiza texto con la voz clonada y 
- `voice_cloning_real` — Clonacion de voz real con edge-tts: speak (sintetizar texto), voices (listar), set_voice (activa), create (pro
- `voice_enhanced` — Sintesis de voz avanzada con perfiles y wake word: speak, list, create, delete, set (voz activa), wake_word
- `voice_memory` — Memoria de voz: Eris recuerda como hablo y mantiene consistencia. Evita cambios bruscos de tono. Acciones: sta
- `voice_profile` — Perfil de voz unico de Eris: tono, velocidad, pitch. Perfiles: eris_default, eris_calmada, eris_emocionada, er
- `voice_recognition` — Gestion del reconocimiento de voz de ERIS. Acciones: enroll (registrar voz), verify (verificar), status, reset
- `voice_translator` — Traducción + voz. Traducir texto a otro idioma Y hablarlo. O solo traducir. Detectar idioma.

## vscode
- `vscode_controller` — Controla VS Code desde ERIS: abrir carpetas, archivos, editar, comparar, buscar, live-server con recarga autom

## vue
- `vue_designer` — Diseñador de páginas web con VUE (Vue 3 + Vite). Crea un proyecto Vue completo y funcional: package.json, vite

## wayland
- `wayland_input` — Input fisico REAL en Wayland (ydotool): mueve el mouse, hace clic izquierdo/derecho/medio, doble clic, arrastr

## weather
- `weather_report` — Weather by city

## web
- `web_designer` — Diseñador web profesional. Crea paginas web RICAS y completas (nunca en blanco): con informacion real, imagene
- `web_generator` — Generador completo de sitios web profesionales: landing pages, dashboards, portafolios, galerias, blogs. Crea 
- `web_jobs` — Sistema de recepcion de trabajos via web. Acciones: start (iniciar servidor), stop (detener), status (estado y
- `web_navigation` — Navega a una URL en el navegador, reproduce videos de YouTube, o busca en Google. Acciones: navigate (ir a URL
- `web_scraper` — Extrae contenido de paginas web: texto, enlaces, imagenes, con Playwright/requests. Acciones: scrape (texto), 
- `web_search` — Búsqueda web REAL-TIME en DuckDuckGo. Usá esto cuando necesités información actual, noticias, o cualquier cosa

## webfetch
- `webfetch` — Fetch and extract content from a webpage

## whatsapp
- `whatsapp` — WhatsApp messaging (via pywhatkit). Acciones: send (enviar mensaje con imagen/caption opcional), read, list_co
- `whatsapp_web` — WhatsApp Web: enviar mensajes, archivos, abrir chats, buscar. Acciones: send_message (enviar mensaje a phone),

## window
- `window_manager` — Gestion de ventanas multi-monitor: listar, enfocar, mover, minimizar, cerrar, maximizar, snap y organizar en l

## windows
- `windows_service` — Instalar Eris como servicio de Windows para correr 24/7. Acciones: status, install, start, stop, create_script
- `windows_settings` — Deep Windows settings: display, audio, network, power

## wolfram
- `wolfram_alpha` — Respuestas computacionales via Wolfram Alpha: matematicas, unidades, datos cientificos. IMPORTANTE: envia el q

## workflow
- `workflow_builder` — Crear workflows: pasos if/then/else, ejecutar secuencias. Acciones: status, create, list, execute, remove.
- `workflow_engine` — Workflow/skill chaining engine. Crear, ejecutar y gestionar flujos de trabajo multi-paso con triggers, condici
- `workflow_runner` — Ejecuta flujos de trabajo reutilizables (JSON en data/workflows/) encadenando tools existentes. Acciones: run 

## world
- `world_model` — MODELO DEL MUNDO de ERIS: su representación interna de la realidad — qué percibe (usuario, ventana en foco, mo
- `world_simulation` — Simulador de Mundo Virtual de Eris: simula escenarios antes de actuar, probar acciones y aprender sin riesgo. 

## youtube
- `youtube_video` — Play/search YouTube videos. Acciones: play (query), play_direct (video_id), play_url (url), search (query, cou
