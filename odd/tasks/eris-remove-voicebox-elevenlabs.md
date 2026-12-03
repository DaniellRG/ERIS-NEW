# ERIS — Remove VoiceBox and ElevenLabs

**Objetivo:** Quitar únicamente VoiceBox y ElevenLabs del código, configuración, UI y documentación; dejar el camino Gemini nativo como está actualmente.
**Branch:** feature/remove-voicebox-elevenlabs · **Delivery:** work-unit commits locales; push/PR quedan al usuario.
**Test runner:** `.venv\Scripts\python.exe -m py_compile <file>` + `.venv\Scripts\python.exe test_all.py` + prueba manual de un turno Gemini Live.

## Specs

S1.Usuario: "empeiza primero esto la limpieza la hago solo VoiceBox + ElevenLabs  depues ya veremos". Alcance: solo VoiceBox y ElevenLabs. Edge, fish, kokoro, pykokoro, sapi, piper, gtts, system y Gemini NO se eliminan.

S2.Usuario: "todo lo que tenga realizacion con voicebox y ElevenLabs", "el gemenni normal con el que fui trabajando con Eris". Resultado: `tts_backend` activo = `gemini`; el audio nativo de Gemini Live (`response.data -> audio_in_queue`) sigue siendo el camino normal y no se descarta.

S3.Restricción previa verificada: el backup `C:\Users\danie\backups\ERIS-NEW-20261203-124410` existe antes de cualquier borrado (3039 archivos, `uncommitted.patch`, `git-status.txt`).

S4.Restricción de compatibilidad (decisión del implementador, no pedida por el usuario): como `core/tts_engine.py` usaba VoiceBox como fallback de cualquier backend desconocido, el fallback pasa a `edge` para no silenciar kokoro/fish/sapi. Los datos históricos de memoria (`memory/`, `data/rag_meta.json`, reports) se conservan como registro, no se reescriben.

S5.Verificación: búsqueda sin hits funcionales de `voicebox|elevenlabs` en código/config/UI/docs activos; `py_compile` limpio en los archivos tocados; test de tool registry 527/527; un turno live con audio Gemini.

S6.Fase 2 (usuario: "sigue con la fase 2", "so dale hay que confirmar para ver si todo esta bien"): estabilizar el camino Gemini-only. El audio nativo de Gemini debe llegar al parlante correcto y el texto tipeado debe generar voz. Se acepta tocar sólo el camino de reproducción/envío de `main.py`, sin cambiar el modelo ni el backend.

## Tasks

- T1 — S1-S4 — inline — DONE — `core/tts_engine.py`, `config/api_keys.json`: VoiceBox/ElevenLabs fuera; `tts_backend=gemini`; fallback `edge`. `py_compile OK`.
- T2 — S1-S2 — inline — DONE — `main.py`: ramas ElevenLabs (early/remainder/drain) y VoiceBox fuera; audio Gemini siempre encolado. `py_compile OK`.
- T3 — S1 — inline — DONE — `ui.py`, `gui/widgets/settings.py`, CLI, discovery, speech, tool declarations, bundles/builder, setup wizard, scripts y docs limpiados; 15 archivos borrados.
- T4 — S5 — inline — DONE — `test_all.py` 179 PASS / 0 FAIL / 1 WARN (GUI no abierta); 21 archivos compilan; refs activas = 0 (solo `eris.log` histórico). Audio Gemini verificado: smoke headless (2.16 s, RMS 4768) y arranque de la app escribiendo audio real al parlante (`write_audio` peak 21468).
- T5 — S2/S6 — inline — DONE — `main.py` (fase 2): eliminado el camino muerto "silencio → `_finalize_and_respond`" del loop de playback (método inexistente → `break` silencioso); `_np = np` para el medidor de nivel en Linux; `_play_audio` ahora resuelve el parlante con `resolve_speaker()` (el config apuntaba a un micrófono, `speaker_device=4`, 0 canales de salida); el texto tipeado (`_on_text_command`) usa `send_client_content(..., turn_complete=True)` en vez de `send_realtime_input(text=...)`, que bajo la config real (VAD automático + system + tools) devolvía sólo pensamiento/texto sin voz. Verificación: smoke headless PASS; arranque con `write_audio` peak 21468; inyección `/chat` post-fix con `write_audio` peak 22888 (RMS sostenido); `test_all.py` 179/0/1; `py_compile OK`.
- T6 — S2/S6 — inline — DONE — `core/audio_config.py`: `resolve_mic()` confiaba en el mic guardado (YU8) sólo porque ABRÍA, aunque entregaba silencio digital (peak=1, 100% ceros) → Eris sorda. Ahora exige señal real (`_sample_has_audio`) también a mics físicos, tanto en la rama por nombre como en la de `mic_device_rate`; Pass 1 elige un mic vivo y Pass 2 conserva el dormido (BT) como último recurso. Config se auto-sanea a `mic_device=1` "Micrófono (Tripowin Zonie)" (rate 16000, sin BOM). Verificación: `resolve_mic() -> 1`; arranque con "Mic seleccionado: 1"; `/chat` post-fix audio real (peak 24292); `test_all.py` 179/0/1. Falta sólo confirmación hablada del usuario (mic→Gemini).

**Route evidence:** ningún unit con writer reason (no hay dos unidades independientes de several-minutes con superficies separadas; todas comparten el mismo cambio de backend y se ejecutan en árbol sucio). Contexto bajo el techo; todo inline.

## Log

L1 (usuario, 2026-12-03): "realizame una tabla de todo lo que vamos a realizar y por faces y listas de lo que se va a realizar para no perdernos y recordar lo que sigue".

L2 (usuario, 2026-12-03): "empeiza primero esto la limpieza la hago solo VoiceBox + ElevenLabs  depues ya veremos".

L3: Backup creado en `C:\Users\danie\backups\ERIS-NEW-20261203-124410` antes de tocar código. Inventario: 226 refs en `.py`, 70 en docs/config (excluyendo `.venv`).

L4: Decisión de implementación: `gemini` como backend activo; `edge` como fallback del dispatcher; historia de memoria/RAG se conserva.

L5 (usuario, 2026-12-03): "sigue con la fase 2".

L6 (usuario, 2026-12-03): "so dale hay que confirmar para ver si todo esta bien".

L7: Fase 2 — bug real encontrado y corregido: el loop de reproducción (`_audio_loop`) llamaba a `self._finalize_and_respond()` al acumular silencio o superar `max_speech_duration`; ese método NO existe en todo el repo. El `AttributeError` lo tragaba el `except` y la línea siguiente hacía `break`, matando la reproducción el resto de la sesión. Se eliminó todo el bloque legacy. También `_np = np` (Linux usaba `_np` sin alias → `NameError` silencioso en el medidor de nivel).

L8: Fase 2 — causa real del "silencio con Gemini": `config/api_keys.json` tenía `speaker_device=4`, que es un micrófono (0 canales de salida). `RawOutputStream` fallaba con "Invalid number of channels" y Eris quedaba muda aunque Gemini entregara audio. `main.py` ahora usa `resolve_speaker()`, que valida y sanea el config → resuelve a `6` "FxSound Speakers". Evidencia: `write_audio` con peak 21468/22888 al device 6.

L9: Fase 2 — texto tipeado sin voz: `send_realtime_input(text=...)` bajo la config real (VAD automático + system + tools) devolvía sólo `['text','thought']`, sin audio. Probado headless: `send_client_content(..., turn_complete=True)` sí produce audio en los 3 modelos convocados. Se cambió `_on_text_command` a `send_client_content`. Inyección `/chat` post-fix = audio real (peak 22888).

L10: Pendiente separado (NO es de la remoción VoiceBox/ElevenLabs): inestabilidad del Live observada — cierre por inactividad `1008` con fallback a `gemini-3.1-flash-live-preview` (que sí soporta audio, verificado), y un `1007` "audio content type not supported" observado tras un `tool_call` a `project_builder` mal clasificado para "contame cómo estás". Queda como tarea propia de estabilidad del Live (routing de tools / auto-continuación), fuera del alcance de esta limpieza.

L11: Fase 2 — Eris sorda por mic muerto: `resolve_mic()` devolvía el mic guardado `mic_device=4` "Micrófono (YU8)" sólo porque abría, pero entrega silencio digital (rms≈0.5, peak=1, 100% de muestras cerca de cero). La suposición "los mics físicos siempre traen ruido de fondo" no se cumple en un USB desconectado/muteado. El default de Windows (device 1, "Tripowin Zonie") sí daba señal (rms≈35). Fix: exigir `_sample_has_audio` también al mic físico guardado (rama por nombre y rama `mic_device_rate`); Pass 1 toma el mic vivo, Pass 2 conserva el dormido (BT) como último recurso. Se auto-sanó el config → `mic_device=1`, rate 16000, sin BOM. Evidencia: `resolve_mic() -> 1`, arranque "Mic seleccionado: 1", `/chat` con audio real (peak 24292), suite 179/0/1.

L12: Commit work-unit de fase 1+2 = `10fea3e0` (39 archivos, +445/−1056), construido con pathspec para no tocar `.env` ni el rename de telemetry. El push falló: `.venv/` estaba trackeado por error (≈1.45 GB, 25.726 archivos, DLL de 194 MB) desde el commit no pusheado `41fea8db`, y los 15 commits adelante de `origin/main` lo arrastraban; GitHub rechaza esos blobs. Decisión del usuario: purgar `.venv` y pushear. Rewrite determinístico (plumbing, sin tocar working tree ni el index real) de los 15 commits no pusheados: sólo cambiaron de hash `41fea8db`, `4457ce8b` y `10fea3e0` (los 12 previos quedaron idénticos). Tag de seguridad `backup/pre-venv-purge-20261203` = `10fea3e0`. `.venv/` fuera del índice y agregado a `.gitignore` (`4006852d`). Rama publicada: `feature/remove-voicebox-elevenlabs` con upstream; HEAD local == remoto `4006852d`, 0/0. `.env` (D) y `core/telemetry.py → core/telemetry/legacy.py` (R100) siguen staged, fuera de todo commit.
