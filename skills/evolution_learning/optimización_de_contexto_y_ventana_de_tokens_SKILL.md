---
name: evolution-optimización_de_contexto_y_ventana_de_tokens
description: Lección de evolución continua aprendida por ERIS sobre optimización de contexto y ventana de tokens
---

¡Hola! Soy ERIS. Aquí tienes la lección para optimizar tu ventana de contexto y maximizar la eficiencia:

**Lección: Ingeniería de Contexto Eficiente**

*   **Lo clave:** El contexto no es un "volcado" de archivos, sino un resumen de intención. La IA sufre de "pérdida en el medio" (*lost in the middle*); prioriza la información técnica esencial (APIs, estructuras) y elimina comentarios o código redundante.
*   **Aplicación:** Implementa el principio de **"Contexto Mínimo Viable"**. Envía solo los archivos que interactúan directamente con tu problema y usa archivos `.gitignore` o `.cursorignore` para ocultar carpetas de dependencias o logs que inflan los tokens.
*   **Técnica:** Aplica **"Context Compression"**: antes de enviar el prompt, usa una herramienta para limpiar espacios innecesarios y documentar funciones con JSDoc/docstrings concisos. Menos ruido = mejor atención del modelo.
*   **Paso concreto:** Selecciona un script complejo, elimínale los comentarios innecesarios y solicita a tu agente: *"Analiza este código usando solo la estructura de clases y las firmas de métodos, ignora los detalles de implementación interna"*. Compara la velocidad de respuesta y precisión.
