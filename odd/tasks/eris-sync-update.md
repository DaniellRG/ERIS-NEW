# eris-sync-update

Objective: code changes made on either PC (Windows main, Linux) reach the other one through GitHub, with a floating "update available" window and an Update button; changes can be uploaded with a button in ERIS, by the owner, by Claude or by another AI.
Branch: feature/eris-architecture-consolidation. Delivery strategy: ask-on-risk. Test runner: `.venv/Scripts/python.exe -m pytest` (Windows), `.venv-linux/bin/python -m pytest` (Linux).

## Specs

- S1 Both directions: "si yo hago cambios en el codigo le agrego cosas modifico cosas ajusto cosas optimizo etc lo que sea que haga quiero que se actualice tambien en la otra pc" and "si en la otra pc de linux yo tambien este trabajando en Eris desde aya la otra pc hago cambios etc tambien se llegue actualizar aca en mi pc peincipal de windows".
- S2 Floating window: "que pueda salir no se una ventana flotante que diga que hay una actualizacion etc si me entiedes y tennga su boton de actualizar". Update = bring the new commits, install dependencies when they changed, restart ERIS.
- S3 Every way of uploading: "pues yo creo que puede de todas las formas para tener la variedad de que yo lo pueda subir, o tu claude lo puedas subir este otra IA pueda subir los cambios etc". ERIS gets a "Subir mis cambios" button; uploads made by hand or by an AI with plain git reach the other PC the same way.
- S4 Only code travels (agreed in the answer before L2): each PC keeps its own memory, config, keys and voice profile; an update never overwrites or deletes them.
- S5 Changes made on both PCs at once are never merged blindly: the window says so and nothing is changed.
- S6 (assumption, safety) The repo is public: the upload button refuses when the change holds a secret, and only pushes the current branch (never main without the owner).

## Tasks

- T1 S4 `.gitignore` is the one rule for per-PC data; stop tracking it (`git rm --cached`, files stay on this PC); a fresh clone still starts and passes the suite. Route: inline (no writer reason). Risk: item 1.
- T2 S1 S2 S5 Background check (fetch, compare) + floating window (`GlassWidget`, `ui._marshal`) + Update button: back up files the update deletes, `pull --ff-only`, restore the ones now ignored (per-PC), install deps when requirements changed, restart. Route: inline.
- T3 S3 S6 "Subir mis cambios" button: tracked code changes only (ignored files never added), secret scan, push the current branch only, never main. Route: inline.
- T4 S1 Linux first-time steps and a live test on both PCs (needs the owner at the Linux PC).

## Log

- L1 (2026-12-21) "ok ok, oye una cosa voy a utilizar a Eris en mi pc en la otra pc que es linux bueno aya cuando este utilizando quiero que si yo hago cambios en el codigo le agrego cosas modifico cosas ajusto cosas optimizo etc lo que sea que haga quiero que se actualice tambien en la otra pc que pueda salir no se una ventana flotante que diga que hay una actualizacion etc si me entiedes y tennga su boton de actualizar y si en la otra pc de linux yo tambien este trabajando en Eris desde aya la otra pc hago cambios etc tambien se llegue actualizar aca en mi pc peincipal de windows tambien le pueda salir la venta de actualizacion etc no se si se pueda en cualquiera de las 2 pc que realice cambios o cosas etc se pueda actualizar y aplicar los cambios si me entiendes dime se puede ?"
- L2 (2026-12-21) Answer to "¿botón Subir mis cambios o subirlos a mano?": "pues yo creo que puede de todas las formas para tener la variedad de que yo lo pueda subir, o tu claude lo puedas subir este otra IA pueda subir los cambios etc"
- L3 Found: `updater.py` and git modules (git_autonomo, git_control, git_daily, git_smart, token_sync, github_pr) already exist; 1207 files under memory/ data/ vault/ skills/ config/ are tracked. A read-only explorer maps them before any write.
- L4 Map (read-only explorer): `core/updater.py` is release-ZIP based (no git), not started at boot; reusable: nothing for fetch/pull. git_daily/git_autonomo/git_smart/git_control all stage with `add -A`, so they would push data today. Floating card: `gui/widgets/glass.py` `GlassWidget(floating=True)`; GUI calls from threads go through `ui._marshal` (`gui/widgets/eris_ui.py:172`). Restart helpers: `actions/eris_guardian._restart_eris`, `core/crash_recovery.restart_eris`. Deps: `requirements.txt` (Windows), `requirements-linux.txt` (Linux, `.venv-linux`). Secret scanner `core/secret_scanner.py` not wired to any push.
- L5 Decision (technical, inside S4): per-PC = `memory/` except `*.py`; `data/` except `data/knowledge/` (minus `*_vivo.md` and `learning_engine/`, which ERIS rewrites) and `data/skills/`; `vault/`; `skills/user_created/`, `skills/evolution_learning/`, `skills/skills_index.json`; config state ERIS writes (eris_state, eris_style, eris_tasks, eris_nudges, eris_predictions, eris_sandbox_history, goals, morning_brief_state, self_heal_history, vision_guardian_state, voice_profile, notification_settings, rgb_config, smart_home_config, auto_backup, theme); `core/sub_agent_registry.json`, `actions/custom_registry.json`, `actions/custom_tools.json` (loaders accept a missing file). Shared policy stays tracked (standing_permissions, tool_risk, zone_policy, rules, api_server, ...). The Linux PC's first pull of that commit would delete its copies: T2 backs up deleted files and restores the ignored ones; the very first pull on Linux (old code) needs the manual backup in T4.
