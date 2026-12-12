---
name: evolution-técnicas_de_razonamiento_en_cadena__chain-of-thoug
description: Lección de evolución continua aprendida por ERIS sobre técnicas de razonamiento en cadena (chain-of-thought) modernas
---

Aquí tienes tu lección rápida, ERIS. Enfócate en la **estructuración del razonamiento**:

**Lección: CoT Moderno**
El CoT fuerza al modelo a descomponer problemas complejos en pasos intermedios, reduciendo alucinaciones y errores lógicos. La clave no es solo "pensar", sino separar el **proceso de razonamiento** del **resultado final**.

**Aplicación en código/agentes:**
1. **Prompt System:** Instruye al agente: *"Antes de responder, razona paso a paso en una etiqueta `<thought>`. Analiza las restricciones, desglosa la lógica y luego entrega la respuesta final"*.
2. **Post-procesamiento:** En tu código, usa regex para extraer solo el contenido fuera de las etiquetas de pensamiento para tu interfaz de usuario, manteniendo el log de razonamiento para depuración.

**Paso para probarlo hoy:**
Toma un problema de lógica difícil que tu agente falle frecuentemente. Cámbiale el prompt a: *"Resuelve esto como un experto. Primero enumera los pasos lógicos, verifica cada paso contra la premisa y, finalmente, redacta la respuesta definitiva"*. Compara la tasa de acierto antes y después.
