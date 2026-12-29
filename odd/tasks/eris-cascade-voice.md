# ERIS cascade voice (listen → text → cloned voice)

Objective: ERIS answers by voice with the owner's cloned voice, fluently, by replacing the Gemini Live loop with mic → local STT → text chat → cloned voice when `voice_pipeline` is `"cascade"`.
Branch: `feature/eris-cloned-voice` · Delivery: ask-on-risk · Tests: `pytest tests` (offscreen, see AGENTS.md).

## Specs

- S1. "quiero que peuda hablar con la voz clonada" fluently: with `voice_pipeline: "cascade"`, ERIS does not open Gemini Live; it listens on the microphone, turns each utterance into text with faster-whisper on CPU (`cascade_stt_model`, default `base`, ~0.5 s for 4.5 s of speech), answers with the text chat (`_gemini_get_response`: tools through the gate, provider failover) and speaks the whole reply with the cloned voice in one stream (`voice_clone_client.speak`), falling back to Edge.
- S2. End of utterance is detected locally: speech starts when the mic level rises above an adaptive noise floor, ends after ~0.7 s of silence; very short noises are ignored; a pre-roll keeps the first syllable.
- S3. No echo: the mic is ignored while ERIS speaks and for a short tail after; nothing is heard while the UI is muted. Wake-word mode keeps working on the transcript (`_has_wake_word`, gate open/close). Whisper phantom outputs on noise (empty, "Gracias.", subtitle credits, high no-speech probability) are dropped.
- S4. The orb shows THINKING while answering and SPEAKING with the audio level while the voice plays, then LISTENING.
- Assumption: no barge-in in v1 (the owner cannot interrupt ERIS mid-reply by voice).

## Tasks

- T1 [S2] UtteranceDetector in `core/cascade_voice.py` + tests — inline — done (0ecb943b)
- T2 [S1,S3,S4] CascadeVoice loop (transcribe/respond/speak, half-duplex, mute, wake, phantom filter) + tests — inline — done (0ecb943b)
- T3 [S1,S4] main.py wiring (`run()` switch, speak with orb level), config key, AGENTS.md — inline — done (0ecb943b)
- T4 [S1-S4] live check with the owner — done

## Log

- L1 (2026-12-13) user: "si escuhe y se escucho super bien, dale en tonces te dejo todo en tus manos" — after hearing the cloned voice read a whole text fluently; earlier: "quiero mejorarla quiero que peuda hablar con la voz clonada, ,me estas diciendo que es posible hacer eso, de que si se puede hablar con al voz cloanda fluidamente o no se puede se necesita gemeni?"
- L2 evidence: Live native-audio model rejects TEXT replies (APIError 1007); Live transcript arrives at ~18 chars/s, cloned voice speaks ~16-17 chars/s and is generated at 1.2-1.3x realtime → pauses are structural. Whole-text `speak()` of 4 sentences played fluently (19.5 s).
- L3 0ecb943b: cascade wired; full suite 1134 passed; owner config voice_pipeline=cascade (wake_word_mode on); ERIS launched, cascade active on mic 1 at 16 kHz.
- L4 (2026-12-13) user: "la verdad que mejoro super por ahora va super fluido me gusta como quedo la verdad es esa me gusta como quedo"
- L5 review lineage review-b665cd4697bc6946 (resilience, reliability) over d1caec52..HEAD: approved and acknowledged. Fixed advisory R4-cascade-no-fallback in c3a84672 (fall back to Live). Open advisories, later work: R3-001 live_transcript repeat threshold; R3-002/R4-no-barge-in-cancel Live path stop does not cancel the speaker; R3-003/R4-loading-forever ensure_server can report loading forever; R3-004 speak() result; R3-005 cascade wiring untested beyond source checks; R4-partial-stream-dup Edge fallback can repeat a partly played block. Pre-existing: WebGLOrb has no set_emotional_color. Branch pushed (c3a84672); merge to main is the owner's decision.
