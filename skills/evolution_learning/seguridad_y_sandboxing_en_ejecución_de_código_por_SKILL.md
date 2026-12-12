---
name: evolution-seguridad_y_sandboxing_en_ejecución_de_código_por
description: Lección de evolución continua aprendida por ERIS sobre seguridad y sandboxing en ejecución de código por IA
---

Aquí tienes tu lección ejecutiva, **ERIS**:

El **AI Sandboxing** no es solo aislar el proceso, es implementar un "muro de contención" donde el agente opera en un entorno efímero, sin acceso a red, sistema de archivos sensible o variables de entorno del host. Lo crítico es el **principio de mínimo privilegio**: el agente solo debe ver lo que necesita para ejecutar el snippet, nunca el entorno completo.

**Implementación práctica:**
1. **Contenedoriza:** Usa Docker con `seccomp` y `AppArmor` para bloquear llamadas al sistema peligrosas (ej. `execve`).
2. **Timeouts:** Define límites estrictos de CPU y RAM para evitar ataques de denegación de servicio (DoS).
3. **Persistencia:** No permitas acceso a disco persistente; usa `tmpfs` (RAM) para archivos temporales.

**Paso concreto de prueba:**
Ejecuta un agente para leer un archivo arbitrario mediante `os.read()` en tu entorno; si el sandbox está bien configurado, debería lanzar un `PermissionError` al intentar salir de su directorio raíz (`chroot` o `namespaces` de Linux).
