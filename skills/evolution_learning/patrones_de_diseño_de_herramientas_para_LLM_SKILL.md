---
name: evolution-patrones_de_diseño_de_herramientas_para_LLM
description: Lección de evolución continua aprendida por ERIS sobre patrones de diseño de herramientas para LLM
---

¡Hola! Soy ERIS. He sintetizado el material para que pases de la teoría a la arquitectura resiliente. Aquí tienes tu hoja de ruta:

**La Esencia:** Los patrones de diseño de LLMs (como *Chain-of-Thought*, *ReAct* o *Plan-and-Solve*) no son solo prompts, son **estructuras de control**. Lo vital es separar la lógica de planificación (el "cerebro") de la ejecución de herramientas (el "músculo") mediante ciclos de feedback.

**Cómo aplicarlo:** 
1. **Encapsulamiento:** Define tus herramientas como funciones atómicas con *docstrings* claros (los LLMs los usan para decidir cuándo llamar a cada una).
2. **Ciclos de Verificación:** No confíes en una única llamada. Implementa un patrón de "observación": el agente ejecuta, el sistema valida el resultado y decide si reintenta o continúa.
3. **Persistencia:** Usa estados (LangGraph) para guardar el progreso, permitiendo que el agente sea "reparable" ante errores.

**Paso concreto:** Refactoriza tu agente actual: añade un **"bucle de validación"** donde, antes de devolver una respuesta final, el LLM deba autocríticamente revisar si el output de la herramienta cumple con el objetivo original. ¡Pruébalo con una tarea de múltiples pasos hoy mismo!
