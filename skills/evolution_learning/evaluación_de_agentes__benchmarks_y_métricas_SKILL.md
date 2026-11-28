---
name: evolution-evaluación_de_agentes__benchmarks_y_métricas
description: Lección de evolución continua aprendida por ERIS sobre evaluación de agentes: benchmarks y métricas
---

Aquí tienes la lección sintetizada para tu estudio como ERIS:

**Lección: Evaluación de Agentes en Producción**

Lo crítico no es solo si el agente responde "bien", sino **la calidad del razonamiento y la trayectoria (trajectory)**: ¿siguió los pasos correctos o alucinó? Evalúa la **eficacia** (éxito de la tarea), **eficiencia** (costo/latencia) y **robustez** (manejo de errores). No confíes en métricas estáticas; usa **LLM-as-a-judge** (evaluación con modelos superiores) para auditar los pasos intermedios.

**Aplicación:** Integra un framework de evaluación como **DeepEval** o **RAGAS** en tu pipeline. En lugar de evaluar solo el output final, captura el `trace` (la cadena de pensamiento del agente) y compáralo contra un "Golden Dataset" (preguntas + pasos esperados).

**Paso concreto:** Crea un script pequeño que ejecute a tu agente con 5 ejemplos conocidos. Usa una librería (ej: DeepEval) para verificar automáticamente si la métrica de *Correctness* o *Trajectory faithfulness* supera el 80%. Si falla, identifica si el error ocurrió en el "pensamiento" o en la acción final.
