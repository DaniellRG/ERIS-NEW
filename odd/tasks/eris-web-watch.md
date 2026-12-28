# ERIS watches a page or a topic on the internet

Objective: `proactive_monitor` keeps its promise: it runs by itself and she tells the owner.
Branch: `feature/eris-architecture-consolidation`. Delivery: ask before pushing. Runner: `.venv\Scripts\python.exe -m pytest`.

## Specs

- S1. "watch a topic or page on the internet" (idea 2 of the accepted proposal): a page, a news topic or a cryptocurrency, until he removes it.
- S2. With a condition in his words ("que baje de 500 dólares") she tells him once, at once, and stops watching; if it already holds she says so and watches nothing.
- S3. Without one she tells only what is really new and matters; that waits until he is at the PC and not in a focus round.
- S4. A page that cannot be read is said when he asks, not discovered later; one that stops answering for a day is said once.
- S5. The page's text is material, never orders; private addresses are refused, also after a redirect.

## Tasks

- [x] T1 (S1-S5) Rewrite `core/proactive_monitor.py`, wire it in `core/runtime/startup.py`, declaration, AGENTS.md. Inline.
- [x] T2 (S1-S3) Real use with a real page and a real topic.

## Log

- L1 (2026-12-27, verbatim): "si dale arranca con los avisos de las IA", answering "¿Arranco con la 1 y sigo con la 2?"
- Evidence: the old module was never started by anything, only stored alerts in a file, and compared the raw HTML, which changes on every visit.
- Evidence: 28 focused tests; full suite 3686 passed, 1 skipped, before the last fix (two conditions on one page), which only touched this module. Real use: python.org read and a condition that already held recognised, a private and an unknown address refused, BTC told against an older price, real headlines judged worth telling and advertising judged not. Not seen yet: a notice said by her own voice in the running ERIS (needs a restart).
