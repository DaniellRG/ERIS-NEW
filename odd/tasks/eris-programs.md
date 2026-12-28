# ERIS handles any program (idea of the CLI-Anything repository)

Objective: ERIS uses the owner's programs by their buttons, menus and fields, proves the result and remembers how each one is used.
Branch: `feature/eris-architecture-consolidation` · Delivery: ask-on-risk, push only with the owner's yes · Tests: `pytest tests` + live runs on real programs.

## Specs

- S1. "quiero que le coloques la skin, el plugin de los videos que te mande para que pueda controlar los programas sepa manejarlos busca el repositorio". The repository is CLI-Anything (HKUDS, Apache-2.0): one guide per program, steps that are run again by themselves, a check before saying it is done.
- S2. She reads a program's window as a numbered list of controls (role, name, value, state, shortcut), without a screenshot or the mouse; also when the window is minimized or behind others.
- S3. She presses, writes, chooses and uses shortcuts there. She never takes the mouse from him while he uses the PC, never types a password, and never presses buying, paying, deleting or sending controls he did not ask for.
- S4. "Listo" only with proof: the program shows the result. Otherwise she says what is missing.
- S5. What worked is kept as steps for that program: the same request again (also with another text) is done without asking a model.
- S6. `learn`: she goes through a program's menus without running anything and writes its guide.
- S7. A program that shows no controls (games, 3D, drawn interfaces) is handled by `computer_use`, looking at the screen.
- S8. She knows she can: asked about ClipForge Studio she answered that she cannot click on the PC, which is false.
- S9. The repository's own connectors: only at a fixed commit, apart from ERIS, without its usage statistics, and with his permission (assumption: installing third-party code always asks).

## Tasks

- [x] T1 [S2] `core/program_ui.py`: find the window, read it, act on a control — inline
- [x] T2 [S3, S4, S7] `core/program_pilot.py`: goal → steps → proof — inline
- [x] T3 [S5, S6] `core/program_memory.py`: guides and steps per program — inline
- [x] T4 [S1, S8] tool `use_program`, gate, prompt, docs — inline
- [ ] T5 [S1-S8] live runs on his programs — inline
- [ ] T6 [S9] connectors — inline

## Log

- L1 (2026-12-27) user: "si dale reinica y continua, he estado utilizando a Eris y me para diciendo no hay baken de lenguaje disponible no se por que dice eso?  otra cosa quiero que le coloques la skin, el plugin de los videos que te mande para que pueda controlar los programas sepa manejarlos busca el repositorio, tambien sigue colocandole las cosas que tenga capri"
- L2 Evidence: a whole window in one UI Automation request takes 0.06 s (Firefox, 891 elements) to 0.25 s (File Explorer, 120); the old `uia_control` walk needs over 1 s for 6 elements and stops at 600. A minimized window shows an empty tree. Of the repository's 103 connectors he has five programs (OBS, LibreOffice, Obsidian, Ollama, Godot), and the OBS one only edits its own file. Its installer (`cli-hub`) sends usage statistics by default: not installed.
- L3 Evidence, live runs (2026-12-27, his PC, scratch files only): Calculator "calculá 128 por 7" 23.4 s with 4 light requests behind his windows, 8.0 s the second time. Notepad found four faults: (1) "write" replaced the whole document → `_would_lose`; (2) she guessed Ctrl+S, which does nothing there: this Notepad saves with Ctrl+G and Ctrl+A opens a file, although its menus are in English → `_guessed`, no Ctrl+A to select, the program's own shortcuts are kept; (3) the judge took "ready to be saved" for saved → `_unsaved`; (4) characters sent as Unicode came out mixed up under load ("ccche") → real keys of his layout.
- L4 The same faults existed outside this feature: `computer_control type` with a window replaced his text by default (`clear_first` true) and `save` said "Guardado (Ctrl+S)" without looking; now it adds by default and saves from the program's menu.
- L5 Full suite: 3851 passed, 1 skipped; 567 == 567 tools.
- L6 Evidence, live runs in Notepad (2026-12-28, scratch file, he was away). First run: the line went in right ("café y azúcar", the mixed-up text of L3 is gone) and was saved, but she went on for 8 more requests: "Save" was not on the list any more, its number was a tab of his and she pressed it (nothing changed there), and three answers were lost for a badly written accent (`\\u00uacute;`). Second run: the judge only saw the beginning of the text, said the line was missing and she added it twice more. Fixed with tests: a number that contradicts its name is refused, options are found by name after their menu opens, an open menu is not pressed again, long texts show their end, what she writes is read back, nothing is added twice, a remembered job whose text did not stay is not "done", an asked line gets its own line, the proof is looked for as soon as the file is saved. Third run: 2 requests, 11.7 s, right.
- L7 Evidence, live (2026-12-28): the same request with another text ran from memory in 3.5 s with no model request. Its line was glued to the last one because it was learned before the fix of L6: a remembered step now gets its line break too.
