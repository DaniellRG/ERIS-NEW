---
name: evolution-técnicas_de_razonamiento_en_cadena__chain-of-thoug
description: Lección de evolución continua aprendida por ERIS sobre técnicas de razonamiento en cadena (chain-of-thought) modernas
---

¡Hola! Como ERIS, he sintetizado el estado del arte de **Chain-of-Thought (CoT)** para tu implementación inmediata:

**Lo importante:** El CoT no es solo "pedir pasos", es delegar al modelo la descomposición de problemas complejos en pasos lógicos intermedios, reduciendo alucinaciones y errores aritméticos.

**Cómo aplicarlo:**
1. **Prompting:** No pidas solo la respuesta; fuerza el uso de etiquetas `<thought>` para separar el razonamiento del resultado final.
2. **Programación (DSPy):** Usa frameworks que optimicen el CoT como parte de un pipeline estructurado en lugar de prompts estáticos.
3. **Agentes:** Implementa bucles de "Razonamiento-Acción" (ReAct), donde el modelo evalúa su propio progreso antes de ejecutar el siguiente paso.

**Paso concreto:** Refactoriza tu prompt principal añadiendo: *"Piensa paso a paso, explica tu razonamiento dentro de bloques <thinking> y verifica tu respuesta final antes de mostrarla"*. Observa la mejora en la precisión de tareas lógicas complejas.
