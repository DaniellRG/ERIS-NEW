# She remembers her owner, and the owner sees and corrects what she remembers

Objective: what the owner tells her about themselves is noted without asking, used when it helps, and can be seen, corrected and deleted in one window (idea of Capri desktop: her notes about you, edited in its main window).
Branch: `feature/eris-architecture-consolidation` · Delivery: ask-on-risk, push only with the owner's yes · Tests: `pytest tests/test_owner_facts.py tests/test_owner_notes.py tests/test_memories_window.py`

## Specs

- S1. "tambien sigue colocandole las cosas que tenga capri": Capri remembers things about you in her notes, and her notes and memories are edited right in its main window.
- S2. After a talk in the owner's chats she notes by herself what is worth remembering in a month: who they are, tastes, people, plans with a date, projects. Only what the owner said, proved with their own words; never requests to her, guesses, passwords, keys or card numbers.
- S3. A fact that changed is corrected and one that is no longer true is removed; the same thing is never noted twice.
- S4. She uses it: the owner's chats (PC, voice, Telegram, private Discord chat, CLI) carry a short note with what she knows; Discord servers and calls never do.
- S5. A window with everything she knows about the owner, also what the older stores hold: search, correct, delete with undo, add. Opened from the tray, Settings and by voice.
- S6. By voice or text: "¿qué sabés de mí?", "acordate de que…", "olvidate de…", "corregí…", "deshacé".
- S7. The same reading may leave a question for later ("¿cómo te fue en el examen?"), asked once by her small talk.
- S8. Everything stays on this PC (outside git), and noting by herself can be turned off.
- S9. Nothing the owner told her is lost silently: today `long_term.json` drops its first entries, the name among them, when it passes 4,000 characters.

## Tasks

- [x] T1 [S3, S5, S8] `core/owner_facts.py`: the store, the older stores, find, undo — inline
- [x] T2 [S2, S3, S7, S8] `core/owner_notes.py`: notes after a talk — inline
- [x] T3 [S4, S6] turn note, tool `owner_facts`, prompts — inline
- [x] T4 [S5] `gui/widgets/memories_window.py`, tray, Settings — inline
- [x] T5 [S9] `memory/memory_manager.py` keeps everything, the prompt shows what fits — inline
- [x] T6 [S1-S9] a real light model reads a made-up talk (the owner's real talks are never printed) — inline

## Log

- L1 (2026-12-27) user: "si dale reinica y continua, he estado utilizando a Eris y me para diciendo no hay baken de lenguaje disponible no se por que dice eso?  otra cosa quiero que le coloques la skin, el plugin de los videos que te mande para que pueda controlar los programas sepa manejarlos busca el repositorio, tambien sigue colocandole las cosas que tenga capri"
- L2 Evidence (2026-12-28, only counts were read, never the texts): after 74 replies since 2026-12-24 she held one fact about the owner, the name. No tastes, no notes, no questions for later, no `Recuerdos` in the vault. Her own `[RECORDAR: ...]` tags depend on the model writing them in the middle of an answer, and the light models never did. The answer is a reading of its own after the talk.
- L3 (2026-12-28) A real light model read a made-up talk in 3.9 s: it kept the job, the coffee, the sister, the niece and the exam, and left out a song request, a joke, a headache, a sum and the Wi-Fi password. A second talk changed the job and the sister's city, and both notes were corrected (2.5 s). Fault found: "¿cómo te fue en el examen?" would have been asked six hours later, weeks before the exam; a question now waits until the day it is about is over.
