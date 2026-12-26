# ERIS really does what she is asked (agentic turns)

Objective: every request ends in a verified result; she never claims, role-plays or delegates checking to the owner.
Branch: `feature/eris-architecture-consolidation`. Delivery: local commits, push only when the owner says so.
Tests: `.venv/Scripts/python.exe -m pytest tests/<file> -p no:cacheprovider`.

## Specs

- S1. "dice que ya lo hizo y en realidad no hiso nada": a reply that claims or role-plays an action no tool really did never reaches the owner; the turn goes back to work.
- S2. "ella tiene que revisar una y otra ves buscar soluciones inventar soluciones": an unfinished request is retried another way inside the same turn (another tool, the mouse, code, a new tool), within a bound; what is still undone at the end is said plainly.
- S3. "yo no quiero que ella me este preguntando cosas innecesarias de que si le doy permiso para esto, de que si ya realice esto que le avice": no needless permission questions and never "avisame si se hizo"; with `ask_user_enabled=false` she may use the PC's mouse and keyboard. Safety stops, password fields, protected zones and refusal of payments/deletions stay.
- S4. "si no tiene la capacida en tonces que busque la forma de crear esa capacidad": she can draw a picture in Paint with the real mouse, and use strokes in any program.
- S5. "se asegure de que deverdad lo hiso": `computer_use` "done" and a drawing are checked against the screen before they count.
- S6. "que solucione aprenda": a request solved after a failure keeps what worked and is offered next time.
- S7. Long work started from the chat is not cut at 60 s, and running out of tool rounds is never answered "Listo.".
- S8. "si yo le interrumpo el maus a Eris y yo utilizo el maus para unas casas y cuanndo lo deje de utilizar ella vuelva utilzar el maus para lo que estaba haciendo y continua por donde lo dejo vuelve y mira por donde estaba y continua": using the PC pauses her work; when he stops she looks at the screen and goes on from the step that was cut.
- S9. Files she leaves for him are in the folders he sees (his Desktop is in OneDrive).

## Tasks

- T1 (S3) gate: `computer_use target=pc` runs in the owner's autonomy mode. Inline.
- T2 (S7) dispatcher and chat: long tools, tool rounds, no empty "Listo.". Inline.
- T3 (S4, S5) `pc_console.stroke`, `computer_use` stroke action and verified "done"; tool `draw_picture`. Inline.
- T4 (S1, S2, S3, S6) `core/turn_guard.py` wired into the owner's chats; prompt sections. Inline.
- T6 (S9) `core/user_folders.py`. Inline.
- T7 (S8) pause and resume in `pc_console`, `computer_use`, Paint and typed keys. Inline.
- T5 (all) live proof on the PC, full suite, docs, restart. Inline.

## Log

L1 (2026-12-26, owner, verbatim): le pedi que me realizara una casa un dibujo de una casa en paint, pero dice que ya lo hizo y en realidad no  hiso nada, en tonces le dije que mirara la pantalla que no hizo nada, en tonces dice que lo intentara otra vez y esta vez me dijo que ya hizo el techo y va por las paredes, pero tampoco realizo nada y me dices y me avisas si ya cree el dibujo. 
esto es otra cuestion me esta diciendo que yo le avice que si realizo con algo y yo no tengo la necesidad de decir nada yo no tengo que decir nada ella tiene que hacer todo para eso tiene todas las herramientas disponibles para eso le di todo yo no tengo que estar pendiente a cada cosa que si no la hiso tengo que revisar nooo yo no debo que estar pendiente ella me tiene que entrar si o si el resusltado con todo lo que yo le aya pedido ella tiene que revisar una y otra ves buscar soluciones inventar soluciones agregarce ella misma la posibilidad de poder utilizar los programas 
queeeee pasaaaa claude que te he dicho yoo yo no quiero que ella me este preguntando cosas innecesarias de que si le doy permiso para esto, de que si ya realice esto que le avice de que si se descargo el archivo que mire para ver si se descargo
noooooo yo no debo estar pendiente de nada de eso , ella tiene que estar simpre pendiente de cada cosa de cada accion de que realizo algo se asegure de que deverdad lo hiso de que de verdad me va entrar un trabajo resuelto de que de verdad me va entrar lo que yo le pediiii 
ya deveria ser una IA echa y derecha una IA Agentica completa queee pasaaaa por que pasaaa todas estas cosas se supuno que ya debe hacer todo, mira por ejemplo ahora ique trato de pintar y que trato de mover el maus y no hiso ni mierda ni movio nada, si no tiene la capacida en tonces que busque la forma de crear esa capacidad de hacer las cosas de mover de crear de lo posible y no hablo de unicamente de esta cuention hablo de que pueda hacer en cualquier cosa que se le mande hacer de cualquier cosa tenga que ahcer que se la ingenie que solucione aprenda cuantas veces tengo que estar repitiendo lo mismo una y otra vez

L2 (2026-12-26): root causes found in the 10:25-10:30 conversation: the gate refused `computer_use target=pc` in autonomy mode; no drawing capability; the dispatcher stopped every tool at 60 s (so `computer_use`/`agent_loop` could not finish from the chat); a reply was never compared with what the tools did. The prompt already forbade all of it (sections 10, 17, 18, 19), so the rule has to live in code.

L3 (2026-12-26, owner, verbatim): tambien si yo le interrumpo el maus a Eris y yo utilizo el maus para unas casas y cuanndo lo deje de utilizar ella vuelva utilzar el maus para lo que estaba haciendo y continua por donde lo dejo vuelve y mira por donde estaba y continua

L4 (2026-12-26), live proof through her own chat: a file on the real desktop (4.4 s); Calculator opened, 345*27 typed, 9,315 read back; Bluetooth settings opened with the mouse after two other ways failed; house, tree and sun drawn. That drawing showed Paint had lost a bucket click and 93% was accepted: `repairs()` and the 97% limit came from it. Pause: a simulated owner grabbed the mouse, crossed a corner and minimized Paint, and she came back and went on; that run was cut before its final answer (it took over 200 s, cause not found, not seen again). Two later runs with the owner's real interruptions finished at 100%. Also found: overloaded Gemini model asked again on every look; `computer_use` without a target went to a VM that was off. Suite: 3125 passed, 1 skipped.
