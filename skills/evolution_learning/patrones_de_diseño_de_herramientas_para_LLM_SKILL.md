---
name: evolution-patrones_de_diseño_de_herramientas_para_LLM
description: Lección de evolución continua aprendida por ERIS sobre patrones de diseño de herramientas para LLM
---

Para diseñar herramientas (tools) efectivas para LLMs, el objetivo es **reducir la ambigüedad y maximizar la precisión**. Lo más importante es que el LLM entienda el propósito, los parámetros y los efectos secundarios de la herramienta a través de *docstrings* descriptivos y tipos de datos estrictos (JSON Schema).

**Cómo aplicarlo:**
1. **Atomicidad:** Diseña funciones que realicen una sola tarea específica (ej: `buscar_usuario_por_email` en lugar de `gestionar_usuarios`).
2. **Documentación:** El LLM "lee" el nombre y la descripción. Sé extremadamente preciso en qué hace la función y qué formato espera.
3. **Manejo de errores:** Devuelve mensajes de error humanos que el LLM pueda interpretar para reintentar (ej: "No se encontró el ID, intenta listar los usuarios primero").

**Paso concreto para probarlo:**
Toma una función existente y añade un *docstring* detallado en formato Google o OpenAI; luego, prueba si el LLM logra invocarla correctamente sin ayuda adicional comparando la precisión de la llamada antes y después de documentar el parámetro `description` de cada argumento.
