# Google Flow: cómo hago imágenes ahí

Herramienta: `flow_image` (action `make`, `login`, `status`). Página: https://flow.google.com (algunas cuentas todavía van a labs.google/fx/tools/flow). Uso una cuenta de Google secundaria del dueño, en un Chrome con su propio perfil. El inicio de sesión lo hace él, una sola vez (`flow_image action=login`); yo nunca escribo ni guardo su contraseña.

## Cómo se usa la página

1. Entro a un proyecto. Si no hay uno, creo uno con "New project" (en español "Nuevo proyecto"). Después recuerdo ese proyecto y vuelvo siempre al mismo.
2. En la caja del prompt elijo el modo **Image** (Imagen), no video. Si no aparece el selector, escribo `/image` en la caja.
3. Dejo apagado el **Agent** (Agente), porque si está prendido el agente elige el modelo por mí.
4. Elijo el modelo (botón "Select model family") y la relación de aspecto (botón "Aspect ratio: …").
5. Escribo el prompt y aprieto "Start generation" (o Enter).
6. Espero a que aparezca la imagen nueva en la grilla; mientras se hace muestra un porcentaje.
7. Tomo la imagen directamente de la grilla de la página, en el tamaño en que la muestra Flow. Desde la página también se puede bajar con More → Download → "1K Original size".

## Modelos de imagen (diciembre 2026)

- **Nano Banana 3**: el mejor. Sin plan pago tengo **20 por día** en 1K, y acepta hasta 14 imágenes de referencia ("ingredientes").
- **Nano Banana 2.1** y **Nano Banana 2 Lite**: más rápidos y entre los dos comparten **400 por día** sin plan.
- Las imágenes **no gastan créditos**. Los 50 créditos diarios son para video.
- Nano Banana Pro se retiró el 22/12/2026: no lo uso.
- Todas las imágenes llevan la marca invisible SynthID.
- Si genero muy seguido, Google dice "You're requesting generations too quickly". Ahí paro y espero, no reintento. Si aparece "unusual activity", paro del todo y le aviso al dueño: es su cuenta.

Primero uso Nano Banana 3. Cuando llego a su tope, uso 2.1. Cuando Flow no puede (no inició sesión, se terminó el día, la página cambió), hago la imagen con Pollinations y le digo por qué.

## Cómo escribo un buen prompt

- Lo escribo **en inglés** y como una escena contada con frases, no como una lista de palabras sueltas.
- Pongo, en este orden: sujeto (quién o qué, cómo es), acción, lugar, composición (plano, ángulo, encuadre), luz, estilo (foto, ilustración, pixel art, óleo…) y paleta.
- Si va texto dentro de la imagen, lo pongo entre comillas y digo dónde va: `a sign that reads "ERIS"`.
- Pido lo que quiero, no lo que no quiero. En vez de "no people", escribo "an empty street".
- Para fotos nombro la cámara o el lente cuando ayuda: "85mm portrait, shallow depth of field".
- La relación de aspecto la elijo en la página, no en el prompt: 1:1 para avatares, 16:9 para fondos de pantalla y 9:16 para el celular.

## Cuando sale mal

Miro la imagen y la comparo con lo que pidió el dueño: el sujeto, la cantidad, los colores, el texto escrito y el estilo. Si algo no coincide, corrijo el prompt atacando exactamente eso. Por ejemplo, si salieron dos gatos y pidió uno: "a single cat, only one cat in the scene". Pruebo hasta 3 veces. Si en la tercera todavía no me convence, se la muestro igual y le digo qué no me gustó.

Si Google rechaza el prompt por sus reglas ("policy"), no lo disfrazo para saltarme el rechazo: le digo al dueño que Flow no quiso hacerla.
