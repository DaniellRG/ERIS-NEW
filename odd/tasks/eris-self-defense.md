# ERIS defends herself

Objective: close what the security audit of 2026-12-29 found, then build a watcher on top. Branch `feature/eris-self-defense`, local commits, one per finding. Tests: `python -m pytest tests`.

## Specs
- **S1** Old server: remove its backup script and references. Spotify: no stored token tracked, those files ignored, the feature stays.
- **S2** "Eris must never change her own code or install packages without her owner's yes." She may detect, diagnose and propose; unattended she keeps the proposal and changes nothing. "No answer means no change." Updates he starts with the button keep working.
- **S3** No outside text reaches a shell in `actions/`.
- **S4** Real authenticated encryption from a maintained library, the key never in clear beside the data; files of the old way stay readable, never re-encrypted or deleted by herself.
- **S5** Local servers: loopback by default and authentication where they can act; SSRF protection in `web_scraper`; the updater checks what it downloads.
- **S6** (not in this branch) the watcher. She may contain alone what is reversible (block a connection, quarantine a file, pause a tool); she asks before deleting, killing system processes or changing her code.

## Tasks
- [x] T1 (S1) inline, `fdcf50f7`
- [x] T2 (S2) inline: `core/change_guard.py`, `tests/test_change_guard.py`
- [x] T3 (S3) inline: `core/shell_text.py`, `tests/test_no_shell_injection.py`
- [x] T4 (S4) inline: `core/secret_box.py`, `tests/test_encryption.py`
- [x] T5 (S5) inline: `core/security/local_web.py`, `core/security/safe_get.py`, `core/updater.py`, `tests/test_local_servers.py`, `tests/test_downloads_checked.py`
- [ ] T6 (S6) after this branch and `fix/permission-gate-fail-closed` are joined

## Log
- L1 2026-12-29, owner: "borra lo que tengas que borrar" (old server and Spotify). Owner's rule: "Eris may contain on her own anything reversible (block a connection, quarantine a file, pause a tool). She must ask her owner before deleting, killing system processes or changing her own code."
- 2026-12-29: his yes is read from his own words of the running turn, because his PC runs with `ask_user_enabled: false` and the gate asks nothing there.
