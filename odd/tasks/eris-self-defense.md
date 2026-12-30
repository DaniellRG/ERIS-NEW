# ERIS defends herself

Objective: close what the security audit of 2026-12-29 found, then build a watcher on top. Branch `feature/eris-self-defense`, local commits, one per finding. Tests: `python -m pytest tests`.

## Specs
- **S1** Old server: remove its backup script and references. Spotify: no stored token tracked, those files ignored, the feature stays.
- **S2** "Eris must never change her own code or install packages without her owner's yes." She may detect, diagnose and propose; unattended she keeps the proposal and changes nothing. "No answer means no change." Updates he starts with the button keep working.
- **S3** No outside text reaches a shell in `actions/`.
- **S4** Real authenticated encryption from a maintained library, the key never in clear beside the data; files of the old way stay readable, never re-encrypted or deleted by herself.
- **S5** Local servers: loopback by default and authentication where they can act; SSRF protection in `web_scraper`; the updater checks what it downloads.
- **S6** “correlate detection including rename events with reversible responses and outcomes, safe atomic quarantine with restore and no clobber, undo, bounded learning without weakening permissions, report to owner.” Only reversible containment automatically.
- **S7** “reject ambiguous y ahora/y eso across channels, preserve explicit approvals, atomic persistent proposal claim under concurrent requests including rejection, failure and restart without replay.”

## Tasks
- [x] T1 (S1) inline, `fdcf50f7`
- [x] T2 (S2) inline: `core/change_guard.py`, `tests/test_change_guard.py`
- [x] T3 (S3) inline: `core/shell_text.py`, `tests/test_no_shell_injection.py`
- [x] T4 (S4) inline: `core/secret_box.py`, `tests/test_encryption.py`
- [x] T5 (S5) inline: `core/security/local_web.py`, `core/security/safe_get.py`, `core/updater.py`, `tests/test_local_servers.py`, `tests/test_downloads_checked.py`
- [x] T7 (S7) inline, 11 initial failures and a separate mutable-input failure, then 212 passed in isolated pytest. Risk items 2 and 4.
- [x] T6 (S6) inline, integrated reversible self-defense watcher, atomic quarantine/restore, rename detection, bounded learning. Risk items 1, 2, 3.

## Log
- 2026-12-30 continuation on DaniellRG/verify-integrated-feec53f6 at feec53f6, ask-on-risk, forecast 600 lines. Focused isolated pytest only. Owner: «granted dale continua con todo lo que falta». Continue in isolated chromis branch based on feec53f6, now as implementer. No native consent for this branch (prior granted only for 863a564a). Check branch and AGENTS.md. Skills to load before work: C:/Users/danie/.agents/skills/test-driven-development/SKILL.md and C:/Users/danie/.agents/skills/incremental-implementation/SKILL.md. English artifacts unless extending Spanish. First fix both proven blockers in separate reviewable local unit: reject ambiguous y ahora/y eso across channels, preserve explicit approvals, atomic persistent proposal claim under concurrent requests including rejection, failure and restart without replay. Then implement remaining S6 watcher per existing spec: correlate detection including rename events with reversible responses and outcomes, safe atomic quarantine with restore and no clobber, undo, bounded learning without weakening permissions, report to owner. Only reversible containment automatically, no autonomous process termination, deletion or self-modification. Do not touch autonomy branch. Follow local ODD tracking and native reviews, relay required consent. Observe RED then GREEN, use available local Python with pytest if possible, run focused and safe regression checks with isolated fixtures. No live side effects, real processes harmed, browser, sounds, network, installs, owner files, test_all or publication. Report commit boundaries, checks, gaps and evidence for fresh independent verification.
- L1 2026-12-29, owner: "borra lo que tengas que borrar" (old server and Spotify). Owner's rule: "Eris may contain on her own anything reversible (block a connection, quarantine a file, pause a tool). She must ask her owner before deleting, killing system processes or changing her own code."
- 2026-12-29: his yes is read from his own words of the running turn, because his PC runs with `ask_user_enabled: false` and the gate asks nothing there.
- 2026-12-30: A lone y is still accepted. Proposal writers serialize via a sidecar lock and compare the confirmed snapshot before saving. A crash after claiming leaves running for manual inspection, never automatic replay. Tests ran on temporary source copies with a temporary home and preloaded file_undo because its import creates a backup directory.
- 2026-12-30: Granted gentle-ai review `review-eac9325a0b57455c` for `feec53f6..e4136f99` (`sha256:2f18985d154ebcc0b02e78777bb06eef4f3e866650ef949041bd5cb043e62954`) completed across all 4 lenses (`review-risk`, `review-resilience`, `review-readability`, `review-reliability`) with state `approved` and `authority: burned`. Non-blocking advisory WARNINGs recorded for separate follow-up: `R1-001`, `R2-001`, `R3-001`, `R4-001` in `core/change_guard.py`.
- 2026-12-30: Completed S6 with `reserve_free_path` and `move_no_clobber` in `core/user_folders.py`, atomic manifest-backed quarantine/restore/undo in `actions/security_scanner.py`, rename detection + owner-approval-gated process termination in `actions/ransomware_shield.py`, correlated watcher/reversible responses/undo/bounded learning in `core/self_defense_watcher.py`, enforcement of paused tools in `core/permission_gate.py`, and wiring in `core/auto_defensa.py`, `core/known_actions.py`, and `core/tool_declarations.py`.
