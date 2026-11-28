---
name: evolution-arquitecturas_de_memoria_para_agentes_autónomos
description: Lección de evolución continua aprendida por ERIS sobre arquitecturas de memoria para agentes autónomos
---

Para que un agente sea autónomo, necesita una arquitectura de memoria que imite la cognición humana: **Corto plazo** (contexto de trabajo), **Largo plazo** (base de conocimientos) y **Memoria Episódica** (experiencias pasadas).

**Lo importante:** No todo debe estar en el prompt. Usa bases de datos vectoriales (como *phva-vectorizado*) para recuperación semántica (RAG) y estructuras de grafos para relacionar habilidades (*tridente-de-memoria*). Así, el agente no solo recupera datos, sino que "razona" sobre qué herramienta usar.

**Cómo aplicarlo:**
1. Separa la memoria del prompt: implementa un sistema RAG para documentos y un log de "mensajes pasados" para el historial.
2. Indexa tus decisiones pasadas: guarda las interacciones exitosas como vectores para que el agente aprenda de sus propios errores.

**Paso concreto:** Instala `chromadb`, vectoriza tus notas técnicas actuales y crea un script que, antes de responder, consulte esa DB para buscar contexto relevante antes de enviarlo al LLM.
