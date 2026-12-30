# ERIS on Telegram

Objective: the owner talks with ERIS from the phone (text and voice notes) and she can act on the PC, answering only the owner and asking permission on the phone.
Branch: `feature/eris-app-control` · Delivery: ask-on-risk · Tests: `pytest tests` (offscreen, see AGENTS.md) + one live run after the owner pairs the bot.

## Specs

- S1 Owner only. User: "quiero que Eris tambien se pueda comunicar con migo por whatsap o telegram como sea cualquiera de los 2". The bot answers and acts only for the paired owner (Telegram user id and chat id); any other sender is ignored and never reaches the brain or a tool. Found gap: `actions/telegram_bot.py` answers anyone.
- S2 Pairing without exposing the token. The owner runs one command on the PC, types the BotFather token hidden, gets a one-time code, sends `/start <code>` to the bot; that sender becomes the owner. The token is stored in `config/api_keys.json` (UTF-8, no BOM) and never printed or logged.
- S3 Same brain as the desktop chat. User: "si le escribo que realice tal cosa ella pueda hacerlo". Messages go to `GeminiTextChat` (provider failover, tool subset, gated tools) with conversation memory, not the old REST call that sent all 560 tools.
- S4 Voice notes in. User: "pueda escribir o pueda enviar audio". A voice note is transcribed locally (faster-whisper, CPU) and answered like text.
- S5 Voice replies. A voice note gets a voice note back (ERIS's configured TTS, sent as OGG/Opus) plus the text.
- S6 Permission on the phone. A tool that needs the owner's OK asks on Telegram with Yes/No buttons; only the owner can answer; no answer in time = denied. Asking from Telegram never takes over the desktop's permission dialog, and the reverse.
- S7 It informs. User: "que me informe". ERIS can send the owner a message on her own (existing `telegram_bot` action `send_message`, defaulting to the owner).

## Tasks

- T1 [S6] Gate: per-call asker; a dispatcher can ask without replacing the global desktop callback. Route: inline. Risk: item 2 (permission gate). — done (7cfa924b)
- T2 [S1 S2 S3 S7] `core/telegram_channel.py`: API wrapper with redacted errors, owner check, pairing command, long-polling, text to brain with memory, message splitting; wire `telegram_bot` tool and startup. Route: inline. Risk: item 2 (who may command ERIS). — done (a89e62fb)
- T3 [S4 S5] Voice notes in and out. Route: inline. — done (47258ba5)
- T4 [S6] Approvals with inline buttons through T1. Route: inline. Risk: item 2. — done (bee5ce54)
- T5 Independent verification of T1-T4, then live run after the owner pairs. — verification done (S1-S5, S7 PASS; S6 PARTIAL), fixes in 2ab54e37; live run pending pairing; push pending (no network)

## Log

- L1 (2026-12-15) user: "otra cosa quiero tambienn agregar una cosa quiero que Eris tambien se pueda comunicar con migo por whatsap o telegram como sea cualquiera de los 2 pueda escribir o pueda enviar audio que me informe que si le escribo que realice tal cosa ella pueda hacerlo osea quiero comunicarme por el celular"
- L2 (2026-12-15) user: "si dale" (start Telegram after the cleanup). Telegram chosen over WhatsApp: ERIS's WhatsApp code only drives the web page and cannot receive messages.
- L3 Map: telegram_bot.py polls with short timeouts, answers any chat, text only, no history, brain sends all TOOL_DECLARATIONS (over Gemini's 128 limit). The dispatcher sets the gate's global UI callback on every call (`core/tool_dispatcher.py:273`), so a second dispatcher would take over the desktop dialog.
- L4 T1 done (7cfa924b): `PermissionGate.check(..., ask=None)` (also threaded through the `_check_with_capabilities` wrapper); the dispatcher passes `ask=self.ui.ask` per call and only binds the global callback when `ui.gate_global` is not False. RED 4 failing, GREEN 7 + 129 gate tests; suite 1606 passed.
- L5 T2 done (a89e62fb): core/telegram_channel.py + scripts/telegram_pair.py; telegram_bot rewritten on it (old REST brain with all 560 tools, duplicate pollers and the anyone-may-talk path removed). Tests caught a real bug: Telegram's long-poll `timeout` collided with the HTTP timeout kwarg (renamed `http_timeout`). Smoke: Brain builds GeminiTextChat (gemini-3.1-flash-lite), host gate_global False, channel note in the prompt. Suite 1627.
- L6 T3 done (47258ba5): real round trip with no Telegram: speak_ogg made an 18.7 KB OGG/Opus in 4.0 s, Transcriber heard 'Hola, soy Eris. Ya puedo mandarte audios por Telegram.' in 2.6 s. Suite 1634.
- L7 T4 done (bee5ce54): Yes/No inline buttons, 120 s, owner only, single use, edits the question with the verdict; integration test drives the real gate with RemoteHost(ask=ask_owner). Suite 1641. Known limit: tools that run other tools by themselves (agent_loop, routines) still ask on the desktop.
- L8 2026-12-15 Verifier: no blocker in new code. Fixed in 2ab54e37: old telegram_bridge idles once paired and redacts the token (B1); remote ask skips desktop trusted session (B2); 8-digit pairing code; bad-verb button keeps the pending question; poll thread survives any error. Open: nested gating (agent_loop, specialists) still asks on the desktop (B3, fail-closed); with ask_user_enabled=false the buttons never fire. Suite 1646 passed. Push failed: no network.
- L9 2026-12-15 User: "si va enviar un Audio que envie soio unn audio que nnno repita en texto si va escribir en texto tan solo esciba en texto". Done in the next commit: voice answers are voice only (text only when the voice fails); a text asking for an audio gets only a voice note (f4e04f74 added that path); OpenRouter now falls back to free models (9c83f9a5).
