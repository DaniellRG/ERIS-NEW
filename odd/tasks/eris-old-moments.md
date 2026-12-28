# ERIS brings up old moments

Objective: in a quiet moment she comes back to something the owner told her days ago, and knows what she said when they answer.
Branch: `feature/eris-architecture-consolidation`. Delivery: ask before pushing. Runner: `.venv\Scripts\python.exe -m pytest`.

## Specs

- S1. "sigue con lo que falta de capri" (her own old moments, offered before as "bringing up old moments herself"): instead of a generic line of small talk she sometimes brings up something the owner told her a week ago or more.
- S2. Only from what «Lo que sabe de vos» shows (`core/owner_facts.py`), never from the raw talks: what was forgotten or corrected never comes back.
- S3. At most one every two days, the same one not again in 60 days, one light request each, prepared in the background.
- S4. The line is about that fact and invents nothing; otherwise it is not said.
- S5. She knows what she has just said on her own when the owner answers (found on the way: the note reached her only at the 5-minute refresh of the prompt).

## Tasks

- [x] T1 (S1-S4) `core/old_moments.py`, `core/presence.py`. Inline.
- [x] T2 (S5) `core/turn_notes.py`, `core/runtime/speech.py`. Inline.
- [ ] T3 (S1, S5) Real use: her notes begin on 2026-12-28, so the first one can come from 2027-01-04 on.

## Log

- L1 (2026-12-28, verbatim): "ok dale, sigue con lo que falta de capri"
- 2026-12-28: the raw learning log was left out as a source: it would bring back what the owner asked to forget. Real requests with made-up facts: the model made small talk of a dead dog, so sad words are stopped in code; the second wording of the request gave three good lines.
- Risk: none (small talk and one more note; nothing else changed).
