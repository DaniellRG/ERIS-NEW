# Plan de evolución de ERIS hacia un agente útil, verificable y seguro

**Propósito:** convertir los hallazgos recientes en un plan de trabajo ordenado para que ERIS pueda programar, crear archivos, usar skills y subagentes, operar aplicaciones, investigar y aprender de resultados comprobados.  
**Estado de la evidencia:** revisión estática de `main...HEAD` y del worktree local; no se ejecutaron pruebas, builds, aplicaciones ni solicitudes de red.  
**Fecha de corte:** 2026-12-12 · **Rama observada:** `feature/eris-ui-memory` · **HEAD observado:** `569e27e9`.

## 1. Decisión central

La meta realista no es que Eris “entienda todo” ni que se modifique a sí misma sin límites. La meta es que pueda tomar una solicitud, preparar un plan, consultar el conocimiento adecuado, ejecutar acciones autorizadas, comprobar el resultado, recuperarse de fallos de manera controlada y explicar qué evidencia obtuvo.

ERIS ya tiene bastantes piezas para construir ese agente: loop autónomo, planificador, herramientas de archivos y código, registro de skills, gestores de subagentes, automatización de navegador/interfaz, memoria y un laboratorio de entrenamiento. El trabajo principal pendiente es integrar estas piezas en una ruta coherente, con permisos consistentes y criterios de éxito observables. Tener una herramienta registrada no demuestra que el agente la descubra, elija correctamente, la ejecute bien y verifique el efecto.

## 2. Situación actual y alcance

### Estado del código revisado

- `main...HEAD` tiene aproximadamente **247 archivos cambiados** respecto de `main`, excluyendo `venv`, según el inventario de la revisión anterior. No se leyeron los 247 archivos línea por línea.
- El worktree seguía sucio al corte: **48 archivos rastreados modificados**, más archivos nuevos/no rastreados. Una parte es código y pruebas; otra parte son datos de ejecución, memoria, logs, vault y artefactos que no se deben tratar como funcionalidades ya verificadas.
- Las observaciones de este plan separan el código integrado en `HEAD` de los cambios locales no confirmados. Antes de implementar, se debe volver a capturar `git status`, commit y diff: ese estado puede haber cambiado.
- La auditoría fue estática. Los tests nuevos son evidencia de intención y cobertura escrita; **no son resultados de ejecución**.

### Avances ya presentes en `HEAD`

1. El dashboard se bloqueó por defecto a loopback, añadió token y validaciones de Host/Origin/JSON, y su ruta de herramientas consulta el permission gate. La tarea quedó registrada en `odd/tasks/eris-agent-runtime.md`.
2. Existe `scripts/validate_tools.py` y CI lo invoca; el job de CI se alineó con Python 3.12. Esto corrige el hallazgo anterior de archivo ausente.
3. La ruta del agente pasa sus llamadas de herramientas por el permission gate, con comportamiento fail-closed cuando el gate falla (`core/agent_architecture.py:370-387`).
4. Se mejoró el historial de Ollama, el prompt de texto y la selección léxica de herramientas relevantes.
5. UIA ofrece operaciones Windows de inspección e interacción; browser CDP ofrece lectura del árbol accesible y acciones sobre páginas.

Estos avances no demuestran todavía resultados end-to-end: no se ejecutaron las pruebas de la rama ni tareas reales de codificación o automatización.

### Brechas actuales más relevantes

| Prioridad | Brecha observada | Por qué bloquea la meta |
|---|---|---|
| P0 | El cambio local a `core/tool_dispatcher.py:267-271` confía la sesión `default` por **99.999 minutos** cuando `ask_user_enabled=false`. | Desactivar preguntas se convierte en autorización amplia para tools, no en autonomía limitada por riesgo y tarea. |
| P0 | MCP conserva llamada directa a funciones registradas y permite token vacío (`core/mcp_server.py:34-43,133-167`). | Un cliente local puede tener una ruta distinta a la política central; la autenticación depende de configuración. |
| P1 | `agent_loop` tiene una lista curada de herramientas con código, archivos, búsqueda y navegador, pero no incluye `skill_manage` ni `agente_sub` (`core/agent_architecture.py:42-58`). | Las skills y subagentes existen, pero el loop principal no demuestra que pueda elegirlos y usarlos de forma autónoma. |
| P1 | La interacción visual es específica de plataforma y herramienta. UIA requiere Windows (`actions/uia_control.py:187-220`); browser CDP cubre páginas, no todas las aplicaciones (`actions/browser_cdp.py`). | Abrir una aplicación no equivale a comprender su estado ni completar una tarea dentro de ella. |
| P1 | El entrenamiento nuevo trabaja sobre comandos de un currículo en una VM y persiste XP/dominio; no modifica ni demuestra mejora transferible en las tools de producción (`actions/training_loop.py`, `actions/training_xp.py`). | El progreso gamificado puede parecer aprendizaje aunque Eris no resuelva mejor una tarea nueva. |
| P1 | `attempt_basic_fix` está en cambios locales, no consta integrado ni cubierto; comenta imports por coincidencia textual y no valida el resultado (`core/self_healing.py:519-579`). | Una reparación automática puede ocultar el error original o romper código sin verificarlo. |
| P2 | Algunos agentes y el servidor MCP pueden invocar funciones registradas fuera del dispatcher. | Los permisos y las confirmaciones dependen del punto de entrada. |
| P2 | Tauri parece incompleto: `frontendDist` apunta a `../frontend`; `execute_tool` es un stub con texto fijo (`Desktop/src-tauri/tauri.conf.json:15-19`, `Desktop/src-tauri/src/main.rs:39-50`). | No debe contarse como una interfaz funcional sin validar su build y conexión. |
| P2 | El sandbox de código visible usa subprocess y restricciones de Python que no equivalen a aislamiento del sistema operativo (`core/code_sandbox.py`). | Ejecutar código generado necesita una frontera real de permisos y aislamiento antes de automatizarlo. |
| P2 | Entrenamiento VM usa usuario/clave por defecto `eris/eris`; la configuración real de integración host/guest no fue comprobada (`actions/vm_lab.py:33,159`). | No se puede concluir que el laboratorio sea una frontera aislada hasta inspeccionar su configuración local sin revelar secretos. |

## 3. Arquitectura objetivo

La ruta principal debería tener un responsable claro del estado de cada tarea y una única frontera de ejecución:

```text
Solicitud
   ↓
Gestor de tarea y contexto
   ↓
Recuperación de memoria + selección de skill
   ↓
Plan con pasos, condiciones de éxito y riesgos
   ↓
Política de permisos y alcance de la tarea
   ↓
Dispatcher central → tools / navegador / UI / subagentes
   ↓
Evidencia del resultado y archivos modificados
   ↓
Verificador → completar, reintentar de forma acotada o pedir ayuda
   ↓
Memoria de episodio y conocimiento reutilizable validado
```

El agente debe conservar un registro de tarea con `task_id`, objetivo, plan, paso actual, tools llamadas, resultados, artefactos cambiados, decisiones de permiso, pruebas ejecutadas y estado final. Estados sugeridos: `queued`, `running`, `waiting_for_user`, `verifying`, `completed`, `failed`, `blocked`. Una respuesta textual del modelo nunca basta para marcar una tarea como completada: el verificador necesita evidencia acorde al objetivo.

Se deben reutilizar `ToolDispatcher`, `PermissionGate`, planificador, memoria y herramientas existentes. No conviene crear una segunda ruta paralela de ejecución que vuelva a saltarse las garantías de la primera.

## 4. Plan de trabajo por fases

El orden importa: primero asegurar la ejecución, luego ampliar autonomía. Cada fase puede implementarse como trabajo independiente cuando sus criterios de aceptación estén acordados.

### Fase 0 — Congelar el baseline y cerrar las fronteras de permisos

**Objetivo:** que cada tool, venga de GUI, CLI, agente, MCP, dashboard o subagente, atraviese una política coherente.

**Trabajo:**

1. Registrar commit, rama, cambios rastreados y no rastreados; separar código fuente de memoria/logs generados.
2. Revisar el cambio de `ask_user_enabled=false`. Sustituir el trust global de 99.999 minutos por decisiones según riesgo y alcance de tarea. La autonomía no debe otorgar permisos permanentes a todas las herramientas.
3. Hacer que MCP use el dispatcher/gate central; por defecto, token ausente debe fallar de forma cerrada o impedir exponer la función de ejecución. Mantener loopback no reemplaza autorización.
4. Buscar todos los caminos que hacen `get_tool(name)(...)` directamente. Cada excepción debe justificar que el permiso ya se comprobó para esa misma llamada.
5. Mantener los controles ya integrados del dashboard y protegerlos con pruebas de regresión.

**Criterios de aceptación:**

- Ninguna interfaz puede ejecutar una tool sin autorización central o una excepción explícita y comprobable.
- `ask_user_enabled=false` no habilita tools de alto riesgo ni elimina límites de tarea.
- Token MCP vacío no deja una API de herramientas ejecutable sin auth.
- Las pruebas cubren GUI/headless, agente, dashboard, MCP y fallos del gate; si el gate falla, el resultado es denegado.
- Existe una tabla auditable de herramientas por nivel de riesgo y capacidad.

**Riesgo si se posterga:** Eris podría actuar con más permisos de los que el usuario cree haber autorizado.

### Fase 1 — Estabilizar la edición autónoma de código y archivos

**Objetivo:** que Eris pueda modificar proyectos de manera repetible y demostrar que el cambio funciona.

**Flujo requerido:**

1. Detectar workspace, lenguaje, estructura, instrucciones locales y estado Git sin leer secretos.
2. Reformular la meta en criterios observables y planear archivos a leer/cambiar.
3. Analizar dependencias y puntos de entrada; explicar la propuesta antes de cambios de gran alcance.
4. Editar solo dentro del workspace autorizado; generar archivos con estructura coherente y evitar sobrescribir sin backup/diff.
5. Ejecutar verificaciones autorizadas y acotadas (tests pertinentes, lint, compilación o ejecución en sandbox).
6. Inspeccionar el diff final, comprobar archivos creados/modificados y reportar cada verificación con su resultado real.
7. Si falla, hacer un número acotado de correcciones; detenerse si necesita decisión humana o un permiso adicional.

**Criterios de aceptación:**

- En una colección de tareas representativas, Eris crea y modifica archivos requeridos, pasa los criterios de aceptación y no altera archivos fuera del alcance.
- Cada resultado incluye rutas, pruebas/verificaciones realmente ejecutadas, fallos y limitaciones.
- Una prueba fallida nunca se presenta como éxito; una prueba no ejecutada se indica como tal.
- Operaciones destructivas, cambios de dependencias, secretos, publicación y commits quedan detrás de permisos separados.
- Código generado pasa por un verificador independiente o por una revisión explícita del diff para tareas de alto riesgo.

### Fase 2 — Integrar skills en la planificación y ejecución

**Objetivo:** que las skills disponibles influyan realmente en cómo Eris resuelve una tarea.

**Trabajo:**

1. Antes de planear, recuperar skills candidatas por objetivo, plataforma y herramientas requeridas.
2. Leer la skill elegida bajo demanda; incluir solo las instrucciones pertinentes en el contexto de esa tarea.
3. Registrar qué skill se usó y qué criterio de éxito aplicó.
4. Si no hay skill adecuada, usar un flujo genérico; no inventar ni afirmar que una skill se aplicó.
5. La creación/modificación automática de skills debe proponer un borrador con evidencia y pasar validación antes de entrar al catálogo activo.

**Criterios de aceptación:**

- `agent_loop` puede descubrir y consultar skills, no solo el chat externo.
- Una tarea con skill relevante la selecciona de forma consistente; una tarea sin ella sigue funcionando.
- La skill no puede expandir permisos ni ignorar la política del sistema.
- Las skills generadas incluyen ejemplos, límites, criterios de verificación y pruebas de regresión cuando corresponde.

### Fase 3 — Conectar subagentes con límites y resultados verificables

**Objetivo:** delegar trabajo paralelo o especializado sin perder control ni evidencia.

**Trabajo:**

1. Permitir que el planificador decida cuándo delegar; no invocar subagentes por defecto para tareas simples.
2. Asignar a cada agente una tarea acotada, archivos permitidos, herramientas autorizadas, presupuesto, timeout y formato de respuesta.
3. Guardar el resultado del subagente y que el agente principal valide su evidencia antes de incorporarlo.
4. Si dos agentes editan el mismo archivo, serializar la edición; si trabajan en archivos distintos, declarar sus superficies.
5. Manejar fallos, timeout, cancelación, respuestas parciales y conflictos de forma explícita.

**Criterios de aceptación:**

- El loop autónomo puede invocar `agente_sub` o la API de la tripulación existente con scope limitado.
- Ningún subagente puede cambiar el objetivo, permisos o archivos asignados.
- El agente principal espera los resultados y los sintetiza con referencias, no los trata como verdad automática.
- Las tareas con delegación informan qué se delegó, qué devolvió cada agente y qué se verificó.

### Fase 4 — Hacer que la interacción con aplicaciones sea un ciclo observar-actuar-verificar

**Objetivo:** pasar de abrir una aplicación a completar y confirmar una tarea dentro de ella.

**Ciclo por acción:**

1. Identificar app, proceso, ventana y estado inicial.
2. Obtener observación estructurada (accesibilidad/DOM/controles); recurrir a imagen/OCR solo si falta estructura.
3. Relacionar la observación con el objetivo; resolver ambigüedad antes de hacer clic o escribir.
4. Ejecutar una acción pequeña y autorizada.
5. Volver a observar y comprobar la postcondición esperada.
6. Reintentar o deshacer de manera limitada; detenerse si cambió una condición externa o la acción tiene efecto irreversible.

**Trabajo:**

- Usar UIA para Windows y browser CDP para navegador donde correspondan; definir adaptadores por plataforma y capacidades reales.
- Investigar una ruta de accesibilidad para Linux y establecer claramente lo que no se soporta; no prometer universalidad si solo existe UIA.
- Crear skills por aplicación a partir de flujos repetibles y documentados, con versiones y controles de permisos.
- Añadir pruebas con aplicaciones/fixtures locales y resultados observables, no depender solo de que el proceso se haya abierto.

**Criterios de aceptación:**

- En flujos soportados, Eris puede identificar el control correcto, realizar la acción y verificar que el estado cambió.
- Eris reconoce controles ausentes, pantallas inesperadas y fallos de carga; no insiste con clics ciegos.
- No reporta “terminado” por haber lanzado una aplicación.
- Acciones sensibles requieren autorización específica y tienen evidencia de confirmación.

### Fase 5 — Investigación web con fuentes y trazabilidad

**Objetivo:** responder con información actual y poder explicar de dónde salió cada dato.

**Trabajo:**

- Planificar consultas, distinguir información estable de información que cambia, y revisar fecha/autoridad de las fuentes.
- Mantener URLs/títulos, fragmentos relevantes y fecha de consulta en la evidencia de la tarea.
- Separar hechos confirmados, inferencias y vacíos; contrastar fuentes cuando el impacto sea alto.
- Convertir información en notas de conocimiento solo cuando incluya fuente, alcance, fecha y condiciones de vigencia.

**Criterios de aceptación:**

- Las tareas de investigación citan las páginas consultadas y vinculan las afirmaciones con ellas.
- Eris no presenta una búsqueda fallida ni una página inaccesible como evidencia.
- La memoria distingue conocimiento aprendido de información temporal que necesita actualización.

### Fase 6 — Memoria útil y aprendizaje que se transfiere

**Objetivo:** que Eris aprenda de resultados comprobados y use ese aprendizaje en tareas posteriores.

**Modelo recomendado:** separar memoria episódica (qué pasó), semántica (hechos), procedimental (cómo resolver una clase de tarea) y preferencias/decisiones del usuario. Guardar fuente, fecha, confianza, alcance y resultado de verificación.

**Trabajo:**

1. Registrar el plan, tools utilizadas, errores, correcciones y resultado observado de cada tarea.
2. Guardar una lección procedural solo cuando exista evidencia; no aprender de una respuesta que el modelo simplemente declaró correcta.
3. Recuperar lecciones relevantes antes de una tarea nueva y registrar si ayudaron.
4. Corregir, caducar o eliminar memorias obsoletas con trazabilidad y sin modificar silenciosamente preferencias del usuario.
5. Medir transferencia en tareas que no sean copias del currículo.
6. Mantener XP como interfaz de progreso, no como prueba de competencia.

**Criterios de aceptación:**

- La memoria permite recuperar una estrategia pertinente con evidencia de origen.
- El desempeño mejora en un conjunto de tareas retenidas respecto de una línea base, sin aumentar efectos secundarios o errores de permisos.
- Una lección incorrecta puede detectarse, corregirse y retirarse.
- Todo estado persistente informa qué es dato observado, inferencia o preferencia.

### Fase 7 — Reparación y evolución controladas

**Objetivo:** corregir problemas sin que una heurística cambie archivos activos de manera silenciosa.

**Tratamiento de `attempt_basic_fix`:** mantenerlo desactivado hasta rediseñarlo. Una reparación debe crear propuesta/diff en un área de trabajo aislada, conservar el original, validar sintaxis y pruebas relacionadas, mostrar cambios y ofrecer rollback. No comentar imports por coincidencia de substring: localizar el origen real y cambiar el código con un parche revisable. Los errores de sintaxis deben producir diagnóstico y propuesta, no una falsa reparación.

**Criterios de aceptación:**

- Ninguna autocorrección escribe sobre el único original.
- La reparación pasa verificaciones del área afectada y el diff se conserva para revisión.
- Si la verificación falla, el cambio se revierte o queda como propuesta no aplicada.
- Eris no se autoactualiza, publica ni altera sus propias políticas sin una autorización independiente.

### Fase 8 — Calidad continua y evidencia de progreso

**Objetivo:** mejorar Eris de forma sostenida, sin confundir cantidad de tools o commits con capacidad real.

**Sistema de evaluación:** mantener un conjunto de tareas por dominio: coding/estructura, lectura y escritura de archivos, investigación, UI de Windows, browser, coordinación de subagentes, recuperación de errores y memoria. Para cada tarea guardar objetivo, estado inicial, criterios de éxito, cambios esperados, efectos prohibidos, duración, resultado, verificación y presupuesto.

**Indicadores mínimos:**

- Tasa de tareas completadas con evidencia correcta.
- Porcentaje de resultados reportados como completados que tienen prueba observable.
- Errores/reintentos y fallos reconocidos correctamente.
- Cambios fuera del scope, operaciones no autorizadas y archivos sobrescritos (objetivo: cero).
- Éxito de subagentes tras verificación del agente principal.
- Selección y utilidad de skills por tarea.
- Transferencia del aprendizaje a tareas nuevas y tasa de memorias corregidas/obsoletas.
- Éxito de interacción con apps medido por postcondición, no por lanzamiento de proceso.

**Cadencia:** cada cambio de comportamiento debe tener criterio de aceptación y prueba de regresión; ejecutar una línea base antes y después en el entorno acordado; revisar resultados; conservar fallos; corregir una causa por vez; volver a medir. Las tareas de seguridad, archivos persistentes, permisos, CI o instalación requieren revisión reforzada. Las métricas no autorizan automáticamente commits, publicaciones o cambios de política.

## 5. Orden de implementación recomendado

| Orden | Entrega | Dependencia | Motivo |
|---:|---|---|---|
| 1 | Corregir el trust global del dispatcher y cerrar MCP con el gate central. | Ninguna | La autonomía adicional no debe ampliar una frontera de ejecución inconsistente. |
| 2 | Definir task state, evidencia y postcondiciones del agente principal. | Permisos centrales | Todas las capacidades necesitan un ciclo común de éxito/fallo. |
| 3 | Integrar skills y delegación de subagentes al planificador/loop. | Estado de tarea y permisos | Aumenta capacidad sin duplicar agentes o herramientas. |
| 4 | Cerrar el flujo de programación: inspección, edición, pruebas autorizadas y diff. | Estado común + permisos | Convierte tools de código en una tarea de desarrollo verificable. |
| 5 | Completar browser/UI observe-act-verify por plataforma. | Dispatcher y task state | Evita interacciones ciegas y resultados supuestos. |
| 6 | Instrumentar memoria y medir transferencia del aprendizaje. | Resultados verificables | Evita recompensar tareas fallidas o aprendizaje aparente. |
| 7 | Rediseñar reparación automática y gobernar propuestas de autoevolución. | Tests/diff/rollback disponibles | Una mejora no debe romper la aplicación ni propagarse sin revisión. |
| 8 | Ejecutar y mantener benchmarks de capacidad/reliabilidad. | Fases previas | Hace visible el progreso y evita regresiones. |

## 6. Riesgos y decisiones que deben mantenerse separadas

- **Autonomía y autorización:** `ask_user_enabled=false` no debe significar “permitir todo”. Las herramientas destructivas, comunicación externa, credenciales, instalación, publicación y cambios del propio agente requieren límites diferenciados.
- **Memoria y verdad:** recordar una afirmación no la vuelve verdadera. Guardar fuente, confianza y estado de validación.
- **Entrenamiento y competencia:** completar ejercicios de VM mide únicamente lo que el árbitro puede observar. No equivale a aprender a usar las herramientas reales.
- **Subagentes y responsabilidad:** delegar no transfiere al subagente la autoridad del usuario ni la obligación de verificar su resultado.
- **Auto-reparación y entrega:** que Eris pueda proponer un parche no autoriza aplicar, commitear, publicar o desplegarlo.
- **Plataformas:** la capacidad de UIA en Windows no debe describirse como soporte universal para escritorio o Linux.
- **Alcance de la auditoría:** el análisis previo fue estático y parcial, no una revisión línea por línea de cada archivo.

## 7. Cómo usar este plan para mejorar Eris continuamente

1. Elegir una sola entrega de la tabla de orden; evitar implementar a la vez varias capacidades sin límites claros.
2. Convertir esa entrega en criterios observables y revisar el estado del repo antes de cambiar archivos.
3. Crear primero pruebas para los comportamientos nuevos y para las rutas existentes que comparten los cambios.
4. Implementar reutilizando el dispatcher, el gate, el contexto y la memoria actuales, sin crear un segundo camino paralelo.
5. Ejecutar verificaciones únicamente en el entorno autorizado; guardar el comando y resultado real.
6. Revisar el diff, fallos y efectos secundarios; no aceptar como prueba la autoevaluación textual de Eris.
7. Actualizar el benchmark con la tarea nueva y conservar una línea base para detectar regresiones.
8. Documentar qué mejoró, qué no se verificó y cuál es la siguiente brecha prioritaria.

## 8. Criterio de “Eris agente” para este proyecto

Una capacidad se considera implementada solo cuando Eris puede, desde su interfaz real:

- recibir una meta concreta y aclarar ambigüedades relevantes;
- construir un plan limitado y seleccionar contexto, skills y herramientas pertinentes;
- solicitar autorización según el riesgo y ejecutar por una ruta central;
- observar el resultado del paso, verificar una postcondición y recuperarse dentro de límites;
- conservar evidencia reutilizable sin convertir una inferencia en hecho;
- informar con precisión qué hizo, qué cambió, qué comprobó y qué quedó pendiente.

Hasta que esos criterios estén cubiertos por pruebas end-to-end, las capacidades deben describirse como herramientas o prototipos parciales, no como comprensión o evolución general ya lograda.

## 9. Documentos y código relacionados

- [Informe de auditoría y handoff](auditoria_integral_eris_handoff_2026-12-11.md) — primer barrido estático y protocolo de cobertura. Sus hallazgos de dashboard y CI son históricos; se corrigieron en `HEAD` según la revisión actual.
- [Plan del runtime agente](../odd/tasks/eris-agent-runtime.md) — dashboard, CI, memoria Ollama, prompt de texto, selección de tools y ruta de herramientas del agente.
- [Plan UI y memoria](../odd/tasks/eris-ui-memory.md) — cambios de interfaz y wake word de la rama observada.
- [Dispatcher](../core/tool_dispatcher.py) y [permission gate](../core/permission_gate.py) — frontera crítica de ejecución y permisos.
- [Loop autónomo](../core/agent_architecture.py) — herramientas seleccionables, planificación y resultados del agente.
- [MCP HTTP](../core/mcp_server.py) — integración local que debe compartir la autorización central.
- [Entrenamiento](../actions/training_loop.py), [árbitro](../actions/training_arbiter.py) y [laboratorio VM](../actions/vm_lab.py) — prototipo local de currículo, dominio y ejecución aislada.
- [Reparación automática](../core/self_healing.py) — helper local que requiere rediseño y validación antes de integrarse.

## 10. Límites de este documento

Este es un plan basado en una lectura estática de una revisión parcial. No confirma que tests o builds pasen, que el host VM esté aislado, que cada tool esté expuesta desde el agente, ni que cada observación siga vigente después del estado registrado. Antes de comenzar una fase, volver a verificar su código, estado Git, pruebas y dependencias. Este plan describe trabajo futuro; no modifica código ni autoriza operaciones externas.
