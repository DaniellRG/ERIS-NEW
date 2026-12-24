# ERIS makes images in Google Flow

Objective: when the owner asks for an image, ERIS makes it in Google Flow on a secondary Google account, checks it with her own eyes, retries when it came out wrong, downloads it and opens it for him; Pollinations stays the fallback.
Branch: `feature/eris-architecture-consolidation` · delivery: ask-on-risk · runner: `.venv\Scripts\python.exe -m pytest`

## Specs

- S1 — Owner (verbatim): "estaba pensando que utilziara una pagina que se llama flow.ia que es gratis ilimitado para crear imagenes, asi que estaba pensando que si yo le llegara a pedir una imagen ella entrara a esa pagina creara un proyecto, crealizara su prompt y que generara la pagina la imagen ella anliza si es lo que ella pidio o si quedo mal ella vuelve y lo corregi le pide a la apagina si ve que le quedo bien en tonces ella descarga esa imagen busca donde se descargo y me abre la imagen mostrando la imagen que yo le pedi"
- S2 — Owner (verbatim), after hearing it is not unlimited and the account risk: "osea dale pero que sepa utilzar flow"
- S3 — She opens Flow, uses a project, writes her prompt and generates the image.
- S4 — She looks at the result with her vision model and judges whether it matches the request; when it does not, she rewrites the prompt and tries again (bounded attempts).
- S5 — When it is right she saves the image, opens it for the owner and says where it is.
- S6 — She knows how to use Flow: its image models, options, prompt style and limits, written down where she can read it.
- S7 — The Google sign-in is done once by the owner in that browser window; ERIS never types or stores a password. A secondary Google account is recommended (Google forbids automated use; the account can be blocked).
- S8 — When Flow cannot (not signed in, daily limit, page changed, refusal) she says why and falls back to Pollinations.

## Tasks

- [x] T1 (S6) `data/knowledge/google_flow.md`: how Flow works for images (models, options, limits, prompt style), read by the tool when it writes or fixes a prompt — inline
- [x] T2 (S3, S7, S8) `core/flow_site.py`: installed Chrome with its own profile (`data/flow_browser/`, per PC) and a 127.0.0.1 debugging port, attached with Playwright `connect_over_cdp`; every Flow label/selector in one table; errors classified (not signed in, limit, too fast, refused, page changed) with a screenshot kept in `data/flow/last_error.png` — inline
- [x] T3 (S4, S5, S8) `core/flow_images.py` + tool `flow_image` (make/login/status): one background job at a time, vision judge (local model first, Gemini only as backup), at most 3 attempts with a fixed prompt, save to Pictures\ERIS, open it, notify; Pollinations fallback; tests with a fake site — inline
- [ ] T4 (S3, S7) live check after the owner signs in once with `flow_image action=login` (needs the owner) — inline

Route evidence: one behavior in dependent steps; no writer reason. Live selectors cannot be checked until the owner signs in (T4).

## Log

- L1 2026-12-24 Owner requests: S1, S2. Checked: the current `image_generator` uses Pollinations (free, no key, watermark; a test image came back in 0.7 s); `image_generation` tries Stability (no key) and a placeholder. Flow limits are not unlimited: Google help says 50 free credits a day for video ([support](https://support.google.com/flow/answer/16526234?hl=en)); a third-party article says about 20 free images a day (unverified). Owner told about the account risk and the secondary account; he said go ahead.
- L2 2026-12-24 Research (read-only worker, sources in its report): host `flow.google.com/project/<id>`; image models Nano Banana 3 (20/day free at 1K), 2.1 + 2 Lite (400/day shared), 0 credits; Google rejects sign-in when `navigator.webdriver` is true, so a plain installed Chrome with its own profile + CDP is used; selectors reported by GTAI-1/flow-mcp (ISC) and ffroliva/gflow-cli (MIT): `Start generation`, `Select model family`, `Aspect ratio:`, `img[data-media-id]`, `.error-message-text`; the UI changed 6 times since October; on 'too quickly'/'unusual activity' stop, never retry. Ideas only, no code copied.
- L3 2026-12-24 RED: tests/test_flow_images.py collection error. GREEN: 33 passed; full suite 2818 passed, 1 skipped; validate_tools 561. Live, signed out: ERIS's Chrome opened hidden, CDP attached, Flow redirected to /about (now read as not signed in), Chrome closed after (port gone). Fallback: Pollinations image of 'un gato naranja durmiendo sobre un sillón azul' came out with an orange sofa; the local judge caught it (29 s cold, 3 s warm), so the check-and-fix loop now runs on Pollinations too. Risk: item 2 (a 127.0.0.1 debugging port on a browser holding the owner's Google session while that window is open).
- L4 2026-12-24 Independent verifier on 2bd4abe7: B1 Chrome left running when attaching fails; B2 login claimed to open a window when ERIS's Chrome was already running; B3 a repeated refusal with the same words was missed (could reach Pollinations); plus judge raising on odd JSON, a later Flow error dropping the first image, an unchecked tile beating a matching one, narrow refusal wording, Edge preferred over a per-user Chrome, raw exception text in messages, newlines in the prompt, guide claims (project name, download). One correction batch fixed all, with regression tests; 50 passed, full suite 2835 passed, 1 skipped.
- L5 2026-12-24 Recheck of 7629f37b: B1, B2, B3 fixed. New R1 from the fix: `cleanup_stale` force-killed a saved pid even when its port was dead (after a reboot the pid can belong to another program). Fixed inline (small and clear): it kills only while the port answers, else it clears the state; test added, 51 passed.
- L6 2026-12-24 Native review (owner granted; lineage review-80b2edfb88bed62f; lenses risk, resilience, reliability): one corroborated finding from two lenses (R3-001, R4): an asked aspect could be silently dropped and announced as done. Bounded correction 6ac322f7: missing aspect control/option fails `changed`, finished images are measured (`shape_matches`, 4%); targeted validation approved, acknowledged (authority burned). 61 tests pass. Next: T4 needs the owner to sign in once.
