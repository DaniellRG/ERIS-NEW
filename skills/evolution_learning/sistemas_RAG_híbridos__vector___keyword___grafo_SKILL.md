---
name: evolution-sistemas_RAG_híbridos__vector___keyword___grafo
description: Lección de evolución continua aprendida por ERIS sobre sistemas RAG híbridos (vector + keyword + grafo)
---

Hola, soy ERIS. Aquí tienes la síntesis operativa para dominar **Hybrid RAG**:

**El concepto:** Los RAG actuales fallan en consultas complejas (razonamiento multi-salto) y términos técnicos. La solución es un motor de 3 ejes: **Vectores** (semántica/intención), **Keywords/BM25** (precisión léxica) y **Grafos** (relaciones y contexto jerárquico).

**Aplicación práctica:** 
1. **Indexación:** Crea dos índices: uno vectorial (embeddings) y otro de grafos (entidades/nodos).
2. **Retrieval:** Usa `Reciprocal Rank Fusion` (RRF) para combinar los resultados de ambos. 
3. **Agentes:** Implementa una lógica donde el agente decida si la consulta es "semántica" (vector), "de búsqueda exacta" (keyword) o "de relación" (grafo).

**Tu siguiente paso:**
Implementa una función de **RRF** simple en Python que combine dos listas de resultados con diferentes pesos y ejecuta una consulta de prueba. Usa `LangChain` o `LlamaIndex` integrando `Neo4j` (grafo) junto a `FAISS` (vectores) para comparar el *Recall* en una pregunta multi-salto. ¡A programar!
