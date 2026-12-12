# Auditoría de ERIS-NEW: hallazgos y plan de revisión integral

**Fecha del primer barrido:** 2026-12-11  
**Propósito:** entregar a otra IA un estado verificable del análisis y un procedimiento para revisar el proyecto de forma exhaustiva.  
**Estado:** auditoría estática inicial y parcial; la revisión línea por línea de todos los archivos aún no se realizó.

## Respuesta breve: ¿se puede revisar línea por línea?

Sí, se puede revisar línea por línea el código, la configuración y la documentación de primera parte, pero conviene hacerlo mediante un inventario y lotes pequeños. El repositorio es demasiado grande para una sola lectura fiable: hay miles de archivos visibles, subproyectos, archivos extensos, dependencias y datos. Una sola respuesta o contexto de IA no permite garantizar que cada línea se haya inspeccionado y recordado correctamente.

La revisión exhaustiva debe mantener un registro por archivo y por rango de líneas. Cada archivo queda como `pendiente`, `en revisión`, `revisado`, `excluido con motivo` o `bloqueado`; no se declara cobertura completa hasta que el inventario esté cerrado y no queden rangos pendientes. Los archivos binarios, dependencias instaladas, cachés y datos generados se clasifican y justifican, pero no se presentan como código fuente revisado línea por línea.

El informe de abajo es el resultado del primer barrido, no la conclusión de una auditoría línea por línea.

## Resumen ejecutivo del primer barrido

ERIS es una aplicación Python de escritorio con GUI y CLI, cientos de herramientas registradas, módulos de acción, agentes y varios servicios HTTP. También contiene empaquetado y subproyectos auxiliares. El primer barrido encontró dos asuntos prioritarios para verificar y corregir en una fase posterior:

1. El dashboard web inicia en todas las interfaces y su endpoint de ejecución de herramientas no muestra autenticación ni usa el dispatcher normal de permisos.
2. El workflow de CI ejecuta un validador que no está presente en el repositorio; el trabajo de pruebas depende de ese job.

Además, se encontraron inconsistencias en la frontera de permisos, autenticación opcional de MCP local, configuración de Docker, documentación, versiones de Python y algunos subproyectos aparentemente incompletos. Son hallazgos de lectura estática. No se probó explotación, acceso desde la red, build ni ejecución del programa.

## Estado y límites del repositorio durante el análisis

- El inventario inicial reportó aproximadamente **2.870 archivos** con `rg --files`. Ese conteo no equivale a archivos de código propio revisados; el repositorio contiene dependencias, datos, artefactos y subproyectos.
- `git status --short` mostró **110 entradas**. `git diff --stat` mostró **47 archivos rastreados modificados**, con **821 inserciones y 132 eliminaciones**, además de archivos sin rastrear.
- La rama detectada era `feature/remove-voicebox-elevenlabs`.
- Los cambios locales ya existían antes de crear este documento. El análisis previo los dejó fuera de las conclusiones sobre el código base. El siguiente auditor debe volver a registrar el estado, porque puede haber cambiado.
- `venv/` aparece rastreado en Git, pese a que las instrucciones del proyecto dicen que los entornos virtuales no deben versionarse.
- No se leyeron valores de claves, credenciales, el vault personal ni trazas privadas.
- No se cambiaron ni probaron fuentes durante el primer barrido. Este documento es el único archivo que se agrega en esta entrega.

## Mapa funcional observado

| Área | Puntos de entrada y responsabilidades observados |
|---|---|
| Aplicación de escritorio | `main.py` inicia la aplicación y conecta servicios, UI y herramientas; `ui.py` contiene gran parte de la interfaz. |
| CLI | `eris_cli.py` ofrece la interfaz por terminal y crea un `ToolDispatcher`. |
| Núcleo | `core/` agrupa registro/despacho de herramientas, permisos, modelos, memoria, agentes y servicios compartidos. |
| Herramientas | `actions/` contiene implementaciones de acciones e integraciones. El registro principal está en `core/tool_registry.py`; las declaraciones para modelos están en `core/tool_declarations.py`. |
| Agentes | `agents/` contiene agentes especializados; algunos caminos usan el dispatcher y otros parecen invocar directamente funciones del registro. |
| Servicios HTTP | Se observaron API REST, dashboard, MCP HTTP y servidor móvil, con diferentes hosts y políticas de autenticación. |
| Plataformas y entrega | El repositorio incluye Docker, CI, Linux, web estática y un wrapper Tauri. La relación entre algunos subproyectos y el backend principal necesita confirmación. |
| Pruebas y datos | Hay suite `test_all.py`, pruebas pytest, memoria y datos de conocimiento. Su cobertura efectiva debe comprobarse en una fase posterior. |

## Hallazgos detallados

Las prioridades siguientes ordenan el trabajo de revisión; no representan un CVSS ni una prueba de explotación. “Confianza alta” significa que el flujo estático descrito aparece en el código consultado. El impacto operativo puede depender de configuración, firewall, permisos y entorno.

### P1 — Dashboard expuesto que ejecuta herramientas sin autenticación visible

- **Evidencia:** `main.py:1104-1108` inicia el dashboard en el puerto 8888 e informa `0.0.0.0`. `actions/dashboard_web.py:272-275,304-335,347-351` implementa `/api/tool`, `/api/chat` y el servidor HTTP enlazado a `0.0.0.0`. No se encontró una comprobación de autenticación en el handler POST revisado. La acción `/api/tool` usa `_call_tool`, que importa `core.agent_architecture._run_tool`. En `core/agent_architecture.py:370-387`, `_run_tool` busca la función con `get_tool` y la ejecuta.
- **Impacto potencial:** una persona o proceso que alcance el puerto podría solicitar herramientas disponibles. La gravedad real depende de la exposición de red, firewall y capacidades de las herramientas.
- **Confianza:** alta en el flujo fuente; no se comprobó conectividad ni explotación.
- **Siguiente verificación:** revisar todas las rutas, middlewares y modos de arranque; trazar las herramientas invocables y sus efectos; probar autenticación y autorización en un entorno aislado, solo si se autoriza una fase dinámica.

### P1 — Job de validación de CI referencia un archivo ausente

- **Evidencia:** `.github/workflows/ci.yml:43-51` ejecuta `python scripts/validate_tools.py` y declara `needs: validate` para el job de pruebas. En el inventario de `scripts/` solo aparecen, entre otros, `ci_seed.py` y `metrics_ssot.py`; `scripts/validate_tools.py` no está.
- **Impacto:** el job de validación falla al buscar el script y bloquea el job de pruebas dependiente.
- **Confianza:** alta en la ruta ausente y en la dependencia declarada; no se ejecutó CI.
- **Siguiente verificación:** confirmar el estado del archivo en el commit objetivo y decidir si corresponde restaurar el validador, cambiar el workflow o sustituirlo por una comprobación existente. Después ejecutar CI.

### P2 — MCP HTTP acepta conexiones locales sin token si el token está vacío

- **Evidencia:** `main.py:1112-1117` inicia MCP en `127.0.0.1:8899`. `core/mcp_server.py:141-167,220-240` documenta y permite acceso sin autenticación cuando `_token` está vacío; el token se obtiene de `ERIS_MOBILE_TOKEN` o `mcp_token`. En `core/mcp_server.py:34-43,65-72`, la llamada de herramienta llega a la función registrada directamente.
- **Impacto potencial:** procesos locales que puedan alcanzar el puerto pueden llamar herramientas cuando no hay token configurado; el bind de loopback limita el alcance de red remoto.
- **Confianza:** alta en el comportamiento condicionado por configuración; no se probaron solicitudes.
- **Siguiente verificación:** determinar el comportamiento por defecto en una instalación limpia y comprobar si el servicio rechaza inicio o llamadas cuando falta token.

### P2 — RBAC por capacidades permite por defecto

- **Evidencia:** `core/permission_gate.py:593-607` describe `CapabilityPolicy` como abierta por defecto; `:634-636` permite si no hay política; `:766-771` integra una instancia con `default_deny=False`. El mapa de capacidades, incluidas capacidades para herramientas no enumeradas, aparece en `:729-755`.
- **Impacto potencial:** el mapa de capacidades no impone por sí mismo denegación si no se carga una política explícita. La exposición práctica aumenta en los caminos que ejecutan funciones registradas sin pasar por el dispatcher.
- **Confianza:** alta en el valor por defecto; las implicaciones dependen de cada ruta de ejecución.
- **Siguiente verificación:** documentar los consumidores reales de `PermissionGate`, cargar políticas de cada modo y trazar llamadas directas desde dashboard, MCP, agentes y API.

### P2 — Docker oculta errores al instalar dependencias

- **Evidencia:** `Dockerfile:26-28` termina la cadena de instalación con `|| true`.
- **Impacto:** el build puede continuar con dependencias incompletas y fallar más tarde al arrancar.
- **Confianza:** alta; no se hizo build.

### P2 — Contexto Docker puede copiar archivos locales ignorados por Git

- **Evidencia:** `Dockerfile:54-55` usa `COPY . /app/`. No se encontró `.dockerignore` en el inventario. `.gitignore:11-14` excluye `config/api_keys.json` y `config/spotify_token.json` de Git, pero esa regla no excluye archivos del contexto Docker.
- **Impacto potencial:** si una clave existe en el directorio de build, podría incluirse en la imagen.
- **Confianza:** alta en el mecanismo; presencia de claves locales desconocida y no inspeccionada.
- **Siguiente verificación:** revisar el contexto de build sin leer ni imprimir secretos y añadir exclusiones adecuadas en una tarea autorizada.

### P2 — Healthcheck Docker usa un puerto distinto al servidor API

- **Evidencia:** `Dockerfile:69-74` expone 8080 pero consulta `localhost:5000/health`. `actions/api_server.py:61,78-80` usa 8080 por defecto y registra `/health`.
- **Impacto:** el contenedor puede marcarse como no saludable aunque la API esté escuchando en el puerto predeterminado.
- **Confianza:** alta en la discrepancia; no se ejecutó el contenedor.

### P2 condicional — El sandbox de código no parece aislar el proceso a nivel de sistema operativo

- **Evidencia:** el registro principal asocia `code_sandbox` con `core.code_sandbox` (`core/tool_registry.py:568`). En `core/code_sandbox.py:36-40,87-95`, Python hereda entorno y corre en un subprocess ordinario; la restricción de imports sustituye `__import__` (`:51-59`) y el límite de memoria depende de `resource` (`:61-66`). La ejecución JavaScript usa Node en `:129-145`. El agente señaló que `actions/code_sandbox.py` parece una implementación distinta no registrada.
- **Impacto potencial:** el código ejecutado podría conservar permisos del usuario del proceso. No se confirmó una explotación ni se recorrieron todos los controles de entrada.
- **Confianza:** media-alta en la falta de aislamiento fuerte visible; hace falta verificar el flujo de autorización y el sistema objetivo.
- **Siguiente verificación:** trazar quién puede invocar el sandbox, qué entradas acepta, qué archivos/entorno hereda y si existe aislamiento adicional fuera de estos módulos.

### P2 condicional — MCP y dashboard no comparten una frontera uniforme de permisos

- **Evidencia:** GUI y CLI crean `ToolDispatcher` (`main.py:770,782`; `eris_cli.py:393`). `agents/tool_executor.py:59-70` usa un host que deniega confirmaciones headless. En cambio, `core/agent_architecture.py:370-387` y algunos agentes invocan funciones del registro directamente; el dashboard y MCP usan caminos directos descritos arriba.
- **Impacto:** verificaciones de permisos/confirmación pueden diferir según la interfaz que origine una llamada.
- **Confianza:** alta en la diferencia de rutas; hace falta mapear cada herramienta y gate antes de concluir el alcance global.

### P2 condicional — La sesión shell permite algunos ejecutables por una regla basada en el primer token

- **Evidencia:** `core/shell_session.py:67-75` aplica una whitelist por primer token; incluye `python`, `node` y `npm`. `:172-196` entrega texto al shell persistente. `core/permission_gate.py:336-348` sí clasifica comandos no seguros como riesgo medio y solicita confirmación en el camino que usa ese gate.
- **Impacto:** requiere revisar cómo se normalizan comandos y qué rutas llaman la sesión shell; no es evidencia de un bypass global por sí sola.
- **Confianza:** media; el gate externo es una mitigación observada.

### P3 — README principal vacío y conteos/versiones inconsistentes

- **Evidencia:** `README.md` no contiene contenido. `README_LINUX.md:7-10` habla de 500 herramientas. `CONTRIBUTING.md:8-15` fija 448; `test_all.py:37,48` usa umbral 440; `AGENTS.md:5,26-27` habla de 531 y su actualización del 2026-12-03 menciona 527. El workflow de CI usa Python 3.14 (`.github/workflows/ci.yml:30,61`), mientras `AGENTS.md:5` documenta Python 3.12.10 y `Dockerfile:4,31` usa Python 3.12.
- **Impacto:** onboarding, expectativas de CI y validación de sincronización pueden estar desactualizados.
- **Confianza:** alta en las discrepancias textuales; el número real requiere ejecutar una comprobación autorizada contra la revisión objetivo.

### P3 — Wrapper Tauri parece incompleto o desacoplado

- **Evidencia:** `Desktop/src-tauri/tauri.conf.json:15-19` apunta a `../frontend`, que no apareció en el inventario de `Desktop/`. `Desktop/src-tauri/src/main.rs:39-50` devuelve un estado fijo y `execute_tool` solo formatea texto en lugar de ejecutar una herramienta.
- **Impacto:** el wrapper probablemente no constituye una interfaz integrada funcional en el estado inspeccionado.
- **Confianza:** alta en los stubs y ruta configurada; no se hizo build ni se verificó si hay generación externa del frontend.

### P3 — Servidor alternativo `core/server` presenta referencias dudosas y parece no estar conectado

- **Evidencia:** el agente observó colisión entre `core/server/routes.py` y `core/server/routes/`; `routes/__init__.py:7-8` intenta importar `register_routes` desde el paquete y `core/server/routes.py:23` referencia `core.server.routes.middleware`, que no apareció en el inventario. `create_app()` no mostró referencias fuera del paquete y documentación consultados.
- **Impacto:** riesgo de código muerto o scaffold roto, no impacto confirmado en los entrypoints activos.
- **Confianza:** alta en las referencias estáticas observadas; baja sobre su uso real hasta completar el inventario de imports.

### P3 — Configuración de zona horaria del modo servidor parece usar módulos inexistentes

- **Evidencia:** `main_server.py:36-41` intenta importar `core.timezome` y luego `core.timezone`; el entrypoint GUI importa desde `core.time_utils` (`main.py:44`).
- **Impacto:** la variable `load_tz` queda sin función en ese bloque y el modo servidor podría perder ese ajuste.
- **Confianza:** alta en la discrepancia; el efecto depende de si el bloque se usa.

### Observación de defensa útil

La API REST se enlaza a `0.0.0.0:8080` (`main.py:1096-1100`), pero las rutas consultadas exigen Bearer salvo salud/documentación (`actions/api_server.py:70-76`). Las claves se generan con aleatoriedad y se guardan como hash (`:132-149,256-264`). El servidor móvil documenta loopback por defecto, exige Bearer y usa `secrets.compare_digest` (`actions/mobile_server.py:10-14,54-80,115-120`). Estos controles visibles no sustituyen la revisión de despliegue y configuración.

## Qué se revisó y qué no

### Revisado en el primer barrido

- README, instrucciones del proyecto y algunos documentos de contribución.
- Entry points principales y estructura general de directorios.
- Tramos acotados de registro/despacho, permisos y ejecución de herramientas.
- Dashboard, API REST, MCP y controles del servidor móvil.
- CI, Docker, versiones de Python, algunos tests y empaquetado Tauri.
- Confirmación directa del flujo del dashboard, archivo ausente de CI, diferencias de puertos Docker y valores por defecto del gate.

### No revisado de forma completa

- Cada línea de `ui.py`, `main.py`, `core/`, `actions/`, `agents/` y tests.
- Todas las llamadas entre herramientas y sus efectos sobre archivos, sistema operativo y red.
- Todas las configuraciones, esquemas y formatos persistidos.
- El contenido completo de vault, memoria, datos personales, trazas y configuraciones locales.
- La totalidad de las aplicaciones auxiliares, assets, scripts, skills y dependencias.
- Comportamiento dinámico: tests, compilaciones, instalación, servidores, solicitudes HTTP, firewall y permisos reales.

## Plan recomendado para la revisión línea por línea

### 1. Congelar el objeto de revisión

1. Registrar fecha, commit/HEAD, rama, `git status` y diff antes de analizar.
2. Preguntar al propietario del proyecto si el objetivo es revisar **HEAD limpio** o **el worktree actual con sus modificaciones**. No mezclar ambos: generar dos inventarios si se necesitan ambos.
3. No restablecer, descartar ni reformatear cambios locales. Guardar una lista de archivos modificados y no rastreados.
4. Crear un manifiesto de archivos con ruta, tipo, tamaño, líneas y categoría. Mantenerlo fuera del repositorio si no se autoriza incorporarlo.

### 2. Clasificar cada archivo antes de leerlo

Usar categorías excluyentes y registrar motivo:

| Categoría | Tratamiento |
|---|---|
| Código de primera parte | Revisar todas las líneas por archivo y registrar rangos completados. |
| Tests | Revisar línea por línea y vincular cada regla de comportamiento con el código que cubre. |
| Configuración, workflows y scripts | Revisar línea por línea; marcar contratos, secretos referenciados, defaults y efectos de ejecución. No copiar valores secretos al informe. |
| Documentación | Revisar línea por línea para contradicciones con el comportamiento actual; separar texto histórico de afirmaciones vigentes. |
| Datos de usuario, memoria, vault y trazas | No leer contenido privado sin autorización; registrar solo existencia, formato y exclusión. |
| Dependencias instaladas, venv, cachés, builds y archivos generados | No hacer revisión semántica línea por línea como si fueran código propio. Registrar volumen, origen y razón de exclusión; revisar manifests/lockfiles propios. |
| Binarios, audio, video, imágenes y modelos | Inventariar metadatos y consumidores; análisis semántico requiere herramientas y objetivo específico. |

Si el usuario exige literalmente todos los archivos, incluidos entornos y datos personales, detenerse y aclarar el alcance antes de inspeccionarlos.

### 3. Revisar por dominios, no por búsquedas de palabras

El auditor debe leer el contenido completo en lotes pequeños y llevar rangos exactos. No considerar `rg` o análisis automático como sustituto de lectura línea por línea. Orden sugerido:

1. **Arranque y ciclos de vida:** `main.py`, CLI, inicialización, shutdown y single-instance.
2. **Fronteras externas:** dashboard, REST, MCP, mobile, browser, plugins y cualquier listener/IPC.
3. **Autorización y efectos:** gates, dispatcher, shell, sandbox, filesystem, red, procesos y gestión de credenciales.
4. **Core por paquete:** memoria, modelos/proveedores, agentes/orquestación, audio, UI, persistencia y utilidades.
5. **Actions por dominio:** inventariar todas las acciones; leer cada módulo en grupos manejables y seguir cada registro hasta su implementación.
6. **Agentes, skills y prompts:** identificar qué código o instrucciones pueden ejecutar herramientas, escribir datos o alterar permisos.
7. **Pruebas:** mapear reglas a pruebas; buscar rutas críticas sin cobertura sin ejecutar nada salvo autorización expresa.
8. **Entrega y plataformas:** CI, Docker, Linux, desktop/Tauri, Android, web, instaladores y dependencias.
9. **Datos/configuración/documentación:** revisar schemas y contratos sin exponer valores sensibles; verificar conteos/versiones y comportamiento real.
10. **Síntesis:** deduplicar hallazgos, relacionar flujos entre módulos y reportar evidencia, impacto, confianza y preguntas abiertas.

### 4. Protocolo por archivo

Para cada archivo de texto incluido:

- Leer todas las líneas en orden; en archivos largos, dividir en segmentos consecutivos con una pequeña superposición para no perder contexto.
- Registrar primera y última línea revisada, total de líneas y estado. No marcar revisado si quedan fragmentos omitidos.
- Anotar responsabilidades, entradas, salidas, datos persistidos, llamadas externas, permisos requeridos, errores y efectos secundarios.
- Seguir imports, callbacks y rutas de invocación hasta la frontera real, especialmente para operaciones de sistema, red y escritura.
- Comparar código con tests/docs y marcar contradicciones como tales; no inferir que un test pasó si no se ejecutó.
- Añadir hallazgos con evidencia concreta `ruta:línea`, condición de activación, impacto, confianza y forma segura de confirmación.
- Separar defectos confirmados por lectura de hipótesis que requieren ejecución o acceso al entorno.

### 5. Registro de cobertura

Mantener una fila por archivo del manifiesto. Ejemplo:

| Ruta | Tipo | Líneas | Rangos leídos | Estado | Hallazgos | Exclusión/motivo |
|---|---|---:|---|---|---|---|
| `core/example.py` | código | 240 | 1-120, 121-240 | revisado | `F-012` | — |
| `venv/...` | dependencia instalada | — | — | excluido | — | entorno de terceros generado |

Estados permitidos: `pendiente`, `en revisión`, `revisado`, `excluido con motivo`, `bloqueado`. Al cierre, reportar cobertura como `revisados / incluidos`, no como un porcentaje de todos los archivos del disco. Cada exclusión debe quedar visible.

### 6. Criterios para declarar completitud

No declarar “proyecto revisado línea por línea” hasta verificar todos estos puntos:

- [ ] El manifiesto corresponde al commit/worktree acordado y no cambió durante el análisis.
- [ ] Cada archivo de primera parte tiene estado terminal y rangos de líneas completos.
- [ ] Todos los archivos excluidos tienen categoría y motivo.
- [ ] Las rutas entre entrypoints, APIs, permisos, registro y efectos están trazadas.
- [ ] Los hallazgos distinguen evidencia, inferencia, condición y nivel de confianza.
- [ ] Los tests/documentos relacionados están mapeados, y las verificaciones no ejecutadas se identifican como pendientes.
- [ ] El informe enumera cobertura, exclusiones, bloqueos y archivos no accesibles.

Una revisión de texto puede ser exhaustiva respecto del manifiesto acordado, pero no garantiza ausencia de defectos, especialmente en comportamiento dinámico, concurrencia, dependencias, configuración local y sistemas externos.

## Instrucción lista para entregar a otra IA

```text
Realiza una auditoría estática exhaustiva, de solo lectura, del repositorio ERIS-NEW.

Primero registra commit, rama, estado del worktree y crea un manifiesto de archivos. Confirma si el objeto es HEAD o el worktree actual; conserva separados los cambios locales. No modifiques, formatees, instales, ejecutes el programa ni leas/expongas secretos, memoria, vault personal o trazas. No ejecutes tests o requests de red sin autorización explícita.

Revisa línea por línea todos los archivos de primera parte incluidos en el manifiesto. Divide archivos largos en rangos contiguos y registra para cada archivo sus líneas totales, rangos leídos, estado, hallazgos y motivo de exclusión si corresponde. No declares completa la revisión mientras haya rangos pendientes. Clasifica venv, dependencias instaladas, cachés, builds, datos privados, binarios y archivos generados; no los presentes como código propio revisado.

Traza el flujo desde GUI, CLI, HTTP, MCP, plugins y agentes hasta el registro/despacho y cada operación de archivo, red, shell o proceso. Evalúa consistencia de autenticación/autorización, validación de entrada, errores, concurrencia, persistencia, portabilidad, dependencias y contratos. Contrasta código, tests, documentación, CI y packaging. Separa defectos visibles, hipótesis y cuestiones que necesitan ejecución.

Usa el informe inicial `docs/auditoria_integral_eris_handoff_2026-12-11.md` como hipótesis y contexto, no como verdad incuestionable: verifica todos los hallazgos contra el commit/worktree elegido y corrige o descarta los que ya no apliquen.

Entrega: (1) resumen ejecutivo; (2) mapa de arquitectura y flujos; (3) hallazgos priorizados con ruta:línea, evidencia, impacto, condición, confianza y comprobación pendiente; (4) tabla de cobertura por archivo/rango; (5) exclusiones y bloqueos; (6) tests/builds no ejecutados; (7) conclusión limitada a la evidencia. No cambies archivos del producto. Si el contexto o el tiempo no alcanza, conserva el manifiesto y el ledger, marca el punto exacto de continuación y no afirmes completitud.
```

## Verificaciones pendientes para cerrar los hallazgos

- Revisar dashboard y MCP en un entorno aislado, incluyendo autorización y alcance de herramientas, solo con permiso para pruebas dinámicas.
- Reparar o reemplazar la referencia de CI y ejecutar el workflow en el commit elegido.
- Hacer build Docker con contexto controlado sin secretos; comprobar dependencias y healthcheck.
- Trazar todos los caminos de ejecución de herramientas para determinar el alcance real del gate.
- Confirmar cuál es la versión soportada de Python y actualizar/documentar los contratos de conteo de tools.
- Construir Tauri y verificar si el frontend se genera externamente; inspeccionar el servidor alternativo solo si se usa.
- Revisar el sandbox bajo el modelo de permisos y sistema operativo soportados.

Estas son recomendaciones para una fase posterior; esta entrega no modifica ni autoriza modificar esos componentes.
