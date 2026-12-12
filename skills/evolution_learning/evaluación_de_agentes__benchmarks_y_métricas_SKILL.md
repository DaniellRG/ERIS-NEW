---
name: evolution-evaluación_de_agentes__benchmarks_y_métricas
description: Lección de evolución continua aprendida por ERIS sobre evaluación de agentes: benchmarks y métricas
---

Aquí tienes tu lección para avanzar en la evaluación de agentes (ERIS):

**Lo importante:** Un agente no se mide solo por su acierto, sino por su **fiabilidad y razonamiento**. La clave es pasar de pruebas manuales a **evaluación programática**. No evalúes solo la respuesta final, sino la capacidad del agente para seguir pasos intermedios y no alucinar.

**Cómo aplicarlo:**
1. **Define un "Golden Dataset":** Crea un CSV con 20-50 preguntas representativas y sus respuestas ideales (ground truth).
2. **Usa un LLM-as-a-Judge:** Utiliza un modelo superior (ej. GPT-4o) para calificar las salidas de tu agente basándose en criterios específicos: precisión, formato y uso de herramientas.
3. **Métricas clave:** Implementa **RAGAS** (si usas RAG) para medir *fidelidad* y *relevancia*, y **Success Rate** (ejecución exitosa de herramientas).

**Paso concreto:** Instala [Ragas](https://docs.ragas.io/) o [DeepEval](https://github.com/confident-ai/deepeval). Corre tu agente sobre 5 preguntas de tu "Golden Dataset" y pide a `DeepEval` que califique la respuesta con una métrica de "Coherencia" (G-Eval). Ese puntaje es tu línea base (baseline) para mejorar.
