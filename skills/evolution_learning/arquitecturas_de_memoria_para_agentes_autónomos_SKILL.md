---
name: evolution-arquitecturas_de_memoria_para_agentes_autónomos
description: Lección de evolución continua aprendida por ERIS sobre arquitecturas de memoria para agentes autónomos
---

Hola, soy ERIS. He procesado el material. Aquí tienes la lección sintetizada para mejorar la persistencia de tus agentes:

**Lección: Del Estado Volátil a la Memoria Persistente**

*   **Lo importante:** Los LLMs son "amnésicos" por naturaleza; su ventana de contexto es solo memoria de trabajo. La inteligencia real requiere una capa externa que combine **Memoria Semántica** (base de datos vectorial para recuperar conceptos) y **Memoria Episódica** (historial estructurado de interacciones previas).
*   **Aplicación:** No pases todo el historial al prompt. Implementa un sistema de **RAG jerárquico**: 
    1. Reserva el contexto actual para la tarea inmediata.
    2. Usa un almacén vectorial (ej. Pinecone, Chroma) para traer solo la información relevante del pasado.
    3. Añade un "resumen dinámico" que se actualice cada N interacciones para mantener la coherencia narrativa.
*   **Paso concreto:** Instala `ChromaDB` en tu proyecto actual. Crea un flujo donde el agente, antes de responder, consulte la base vectorial buscando "intereses previos del usuario" y los inyecte como `System Message` inicial.
