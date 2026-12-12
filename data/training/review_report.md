# Auditoría del sistema de entrenamiento autónomo ERIS

Fecha: 2026-12-06 · Revisor: agente de auditoría (solo lectura, no se arregló nada).

## 1. Resultado de pytest

```
.venv/Scripts/python.exe -m pytest tests/test_vm_lab.py tests/test_training_arbiter.py tests/test_training_loop.py -q --tb=short
23 passed in 0.33s
```

Caveat: los 23 tests mockean `_vbox` y `_run_arbiter`. Ningún test toca una VM real, ni VBoxManage, ni guest control. Verde ≠ funciona contra la VM.

## 2. Errores de lógica

1. **No hay puente VM: las tools del currículo corren en el HOST, no en la VM.** `_eris_attempt()` en `actions/training_loop.py` es simulación (`"Intentando {tool} (intento N)"`). Cuando se reemplace por ejecución real, ERIS llamaría `file_api`, `shell_session`, `process_manager`, etc., que operan en la máquina real del usuario. Nadie enruta esa ejecución hacia `vm_exec`/la VM. El árbitro verifica `C:\test\eris_test.txt` DENTRO de la VM, pero nada puede crear ese archivo dentro de la VM. Consecuencia: ningún ejercicio `file_exists`/`process_running` puede pasar legítimamente, y si "pasa", es porque la acción se ejecutó en el host.
2. **El árbitro puede aprobar sin verificar hechos.** `_verify_output_contains` solo busca la keyword en `eris_report` (texto que produce el propio ERIS) o en `verify_params["stdout"]` (dato estático del currículo, no salida real del comando). Keywords triviales (`"computer"`, `"user"`, `"code"`, `"text"`, `"scan"`) se satisfacen con que ERIS las mencione en su reporte: aprobado sin tocar la VM. Además nadie llama `vm_exec` para capturar el stdout real del ejercicio.
3. **`_verify_screenshot` nunca aprueba ni usa `expected_text`.** Con screenshot disponible devuelve `pending`; sin screenshot, `fail`. Los ejercicios `screenshot_check` (`browser_cdp`, `screen_vision`, `ide_integration`) no pueden dominarse nunca. `expected_text` del currículo se ignora.
4. **Bucle no infinito pero absurdo.** El tope es `_SAFETY_MAX_ATTEMPTS = 1000`. Como cada intento es idéntico (la simulación no cambia con el intento y ERIS nunca ajusta estrategia dentro del `while`), si el intento 1 falla, fallan los 1000. Cada intento llama VBoxManage guestcontrol (30-40 s de timeout) → horas por ejercicio, luego `failed_tools` y sigue. Los ejercicios `manual`/`screenshot_check` (verdict `pending`, passed=False) tienen garantizados los 1000 intentos.
5. **El snapshot NO se restaura entre ejercicios.** `vm_snapshot_restore` existe y está registrada, pero ninguna pieza (loop, daemon, árbitro, main.py) la llama (grep en todo el repo: 0 llamadas). El estado de la VM persiste entre ejercicios y entre corridas: un archivo creado en una corrida anterior hace que `file_exists` pase al instante en la siguiente → "dominio" ganado sin aprender. Además, `vm_snapshot_restore` no apaga la VM antes de restaurar (VBoxManage rechaza restore con la VM encendida) y espera arranque con `time.sleep(15)` fijo, sin chequear guest ready.
6. **XP del árbitro calculado y descartado.** `arbiter_verify` computa `xp_earned` (con su propio bonus de 50%), pero el loop ignora ese valor y llama `xp_add()` que recalcula otro bonus igual. Duplicación de lógica de bonus en dos módulos; el campo del árbitro es muerto.
7. **`mastery[tool]["feedback"]` guarda el feedback del último FALLO (o vacío si pasó al primer intento), no la estrategia exitosa.** La estrategia exitosa solo va al diario.
8. **`vm_exec`: flags `--wait-stdout`/`--wait-stderr` van DESPUÉS del separador `--`** (después de `/c` y el cmd). En VBoxManage, las opciones deben ir antes de `--`; después de `--` son argumentos del proceso. Resultado: el stdout no se captura y `r.stdout` llega vacío. La verificación `output_contains` jamás vería salida real aunque se conectara.
9. **`vm_exec`: credenciales guest inválibles.** `--username eris --password ""`: Windows bloquea por defecto el logon con password vacío (política "Limit local account use of blank passwords"). guestcontrol fallaría autenticación.
10. **`vm_exec` fallback vboxapi aprueba sin datos:** el bloque fallback de vboxapi retorna `ok: True, exit_code: 0` con stdout parseado, sin verificar nada; y usa API de vboxapi (`mgr.getSessionObject`, `gs.execute` con esa firma) que no coincide con la lib actual (probablemente ni importe). Riesgo de aprobación falsa.
11. **`vm_process_running` usa check de idioma inglés:** `"no tasks" not in stdout`, pero un Windows en español responde "INFO: no hay tareas...". Menor: el nombre del proceso tampoco aparecería si no corre, así que es tolerante igual.
12. **`vm_screenshot` en headless:** `controlvm screenshotpng` suele fallar en VM headless (sin framebuffer visible); y el test de screenshot mockea `Path.exists` globalmente (parchea `pathlib.Path.exists` para TODOS los paths), un mock demasiado ancho.
13. **`mastery["xp"]` guarda `xp_base`, no el XP real ganado** (el que viene de `xp_add`).

## 3. Curriculum: ¿ejercicios ejecutables de verdad en la VM Win11 vía vm_lab?

**No, en el estado actual.**

1. **545 tools declaradas, solo 34 ejercicios.** g01 lista 53 tools pero tiene 4 ejercicios. El entrenamiento real cubre 34/545. `total_tools: 545` es nominal; `training_status` cuenta 34 (por ejercicios). La promesa "545 tools entrenables" no se cumple.
2. **Los ejercicios nombran tools de ERIS del host** (`file_api`, `shell_session`, `web_search`, `browser_cdp`), no comandos para `vm_exec`. No hay campo con el comando VM a ejecutar. Ver hallazgo 2.1: sin puente, no ejecutables "en la VM".
3. **`C:\test\` no existe por defecto** en Windows 11 y crear un directorio en la raíz de C: requiere permisos de administrador; el guest user `eris` (con password vacío, que además no autentica) probablemente no puede. Los ejercicios `file_exists` asumen un directorio que nadie prepara.
4. **`output_contains` no tiene mecanismo de captura:** no hay stdout real (hallazgo 2.8) ni se invoca `vm_exec` en el flujo. Keywords como `"pid"`, `"computer"`, `"enviado"`, `"guardada"` dependen 100% del reporte de ERIS.
5. **`screenshot_check` con `expected_text` (`"Google"`, `"main.py"`) no implementa OCR ni lectura del PNG:** el arbiter ni siquiera recibe `expected_text` (lo descarta).
6. **Ejercicios con dependencias externas:** `web_search` "inteligencia artificial 2026", `webfetch` example.com, `browser_cdp` google.com — requieren red y browser funcionando; la verificación de nuevo cae en el reporte de ERIS.

## 4. Integración entre piezas

1. **`training_start` del registry apunta a `actions.training_daemon.training_start_bg`** (no a `training_loop.training_start`). Es intencional (hilo background) y funciona, pero el docstring del declaration promete reporting "al log (eris.training)" — el daemon loguea solo el resultado final, sin progreso por ejercicio.
2. **main.py P4:** `from actions.training_loop import mastery_summary` — la función existe (fin de `training_loop.py`) y `set_training_mastery` existe en `core/shared_context.py`. Integración correcta. Pero `mastery_summary.tools_total` cuenta ejercicios (34), no las 545 tools del contexto — el print de arranque dirá "0/34 tools dominadas".
3. **Claves JSON:** el loop espera `tool`, `verify_method`, `verify_params`, `xp_base` — el currículo los provee. `max_attempts` y `xp_bonus_first_try` están en el currículo pero nadie los lee (el loop usa su propio `_SAFETY_MAX_ATTEMPTS`; el bonus lo recalcula el árbitro/xp). Claves muertas.
4. **Nadie consume la lista `tools` de cada grupo** (53/29/25...); solo `exercises`.
5. **Concurrencia sin lock:** `training_start_bg` lanza el loop en un hilo y el daemon calendar/u otros también escriben JSONs; `mastery.json`/`xp_log.json` se leen-escriben sin lock (read-modify-write) — dos escrituras simultáneas pueden perder datos.
6. **`_eris_attempt` recibe `player` nunca; `arbiter_feedback` no se llama desde el loop** (solo existe como tool registrada): la escalera de estrategia (probar otra tool / cambiar estrategia / diagnóstico) no está cableada al loop.

## 5. Riesgos para el sistema real del usuario (fuera de la VM)

1. **CRÍTICO — ejecución en el host:** al reemplazar la simulación por tools reales, cada ejercicio ejecutaría acciones en la máquina real del usuario (crear archivos, correr comandos, abrir apps; g01 incluye en su lista tools como `disk_wiper`, `shutdown_eris`, `pc_control`). Sin aislamiento, el "laboratorio" no es un laboratorio.
2. **Credenciales hardcodeadas** de guest (`eris` / password vacío) y nombre de VM fijo `"WINDOWS 11"` en `vm_lab.py`.
3. **Loop en background por horas:** daemon + 1000 intentos × 34 ejercicios × timeouts de VBoxManage = CPU/disco/duración sin control; solo terminable matando el proceso (no hay tool de stop).
4. **`mastery.json` corruptible** por escritura concurrente (hallazgo 4.5), con pérdida de progreso.
5. **Screenshots PNG acumulados** en `data/training/screenshots/` sin limpieza ni tope.
6. **Falsa sensación de avance:** si el árbitro aprueba por reporte (hallazgo 2.2), ERIS "domina" tools que nunca ejecutó, y ese dominio se inyecta al contexto (P4) como hecho verdadero.

## Top 3 hallazgos más graves

1. Falta el puente VM: las tools del currículo se ejecutarían en el host real; el árbitro verifica una VM que nada puede modificar (2.1, 5.1).
2. El árbitro aprueba sin verificar hechos: output_contains confía en el reporte de ERIS; el fallback vboxapi retorna ok sin datos; screenshot_check nunca aprueba (2.2, 2.3, 2.10).
3. El snapshot no se restaura nunca y el estado persiste entre corridas: dominio falso por archivos viejos (2.5), más restore que fallaría con la VM encendida.

## Veredicto

Los tests pasan (23/23) pero solo prueben los mockeos. El sistema, tal como está, no puede entrenar nada de verdad: no ejecuta en la VM, no restaura snapshots, y el árbitro mezcla verificación real (file_exists/process_running contra la VM) con verificación por reporte (output_contains). Antes de conectar `_eris_attempt` a tools reales hace falta: (a) decidir el puente de ejecución (ejecutar los comandos vía `vm_exec` dentro de la VM, no las tools del host), (b) arreglar el orden de flags de `vm_exec` y las credenciales guest, (c) restaurar snapshot entre ejercicios, (d) reemplazar output_contains por verificación de stdout capturado real.
