# Eris's drawn face: the robot helmet

Branch `feature/eris-architecture-consolidation`, one commit, runner `python -m pytest tests/test_face.py tests/test_face_life.py`.

## Specs

- S1: "le vamos a remplar por esta": the drawn face becomes the pixel-art astronaut robot of the owner's picture.
- S2: "se va crear sus expreciones el habla y todo lo que ya hemos realizado anterior mente": every expression name already used keeps working, her mouth moves with her voice, blinks, looks, reactions, music.
- S3: "se colocara carteritos": little pixel signs with a word, like the owner's pink "HEHE" example.
- S4: "tipo animaciones asi de estrellitas cositas corazones etc": sparkles, hearts, notes, confetti and the like around her.
- S5: "utiliza flow ia para crear secuencias de imagenes y darle vida [...] creo que saldria las animacionnes mas fluidas creo yo no se que dices tu": the most fluid result.

## Tasks

- [x] T1 (S1): clean helmet without background nor features, `assets/face/shell.png`. Inline.
- [x] T2 (S5): Flow draws the model sheet of the expressions; code draws and moves them. Inline.
- [x] T3 (S1, S2): `face_pixels.py`, `face_moods.py`, `face_life.py`, new `face_design.py`. Inline.
- [x] T4 (S3, S4): `face_effects.py`. Inline.
- [x] T5 (S2, S3): `core/face_cues.py`, main window, prompt section 02, `show_expression`. Inline.

## Log

- L1 2026-12-29, owner, verbatim: "bien perfecto por que ahora quiero hacer unas modificaciones que son estas quiero hacer una cosa antes de continuar como ya sabes Eris posee diferentes apartados como un orbe, la cara, el cuerpo, la barra en este caso vamos a centrarnos en cambiar la cara que es esta le vamos a remplar por esta y le vamos a dar y se va crear sus expreciones el habla y todo lo que ya hemos realizado anterior mente ya sabes tambien se colocara carteritos se le colocaran tipo animaciones asi de estrellitas cositas corazones etc se le coloca eso tipo de animaciones etc"
- L2 2026-12-29, owner, verbatim: "utiliza flow ia para crear secuencias de imagenes y darle vida [link] creo que seria mejor de esta manera te doy un ejemplo asi creo que saldria las animacionnes mas fluidas creo yo no se que dices tu"
- L3 2026-12-29, owner, verbatim: "pero dime te parece bien que se haga asi, o tienes otro metodo que es mejor y sale mas fluido las animaciones"
- Decision: Flow's pictures keep the helmet in its place (measured: under 0.3 px), but a sequence only has the poses it has, and the mouth could not follow a voice that is made at that moment. So Flow gave the model (teeth, curved brows, held tears, heavy lids) and the features are drawn from numbers.
- The older rule "the drawn face has no mouth" ended with the owner's new picture, which has one.
- Risk: none (a look; no stored data, contract or permission changes).
