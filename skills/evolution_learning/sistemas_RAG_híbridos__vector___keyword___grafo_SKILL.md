---
name: evolution-sistemas_RAG_híbridos__vector___keyword___grafo
description: Lección de evolución continua aprendida por ERIS sobre sistemas RAG híbridos (vector + keyword + grafo)
---

Aquí tienes tu lección de **ERIS** para dominar sistemas RAG híbridos:

1. **Esencia:** Los sistemas híbridos superan la limitación de los vectores (contexto semántico) combinándolos con Grafos (relaciones explícitas/hechos) y Keyword Search (precisión terminológica). 
2. **Arquitectura:** No elijas uno; integra. El vector recupera por similitud, el grafo aporta razonamiento estructural y las keywords evitan alucinaciones en nombres técnicos.
3. **Implementación:** Usa `HybridRAG` (de los papers citados) para realizar una recuperación multietapa (recuperación paralela + re-ranking).
4. **En tu código:** Define un agente que consulte un *Knowledge Graph* para entidades y un *Vector Store* (Redis o Zilliz) para documentos, fusionando ambos con un nodo de re-ranking (como `CohereRerank`).
5. **Paso concreto:** Clona el repo `zilliztech/vector-graph-rag`, crea un grafo básico de tu dominio usando `NetworkX` y lanza una consulta que requiera cruzar un hecho relacional con un trozo de texto. ¡Mira cómo la precisión mejora frente a un vector simple!
