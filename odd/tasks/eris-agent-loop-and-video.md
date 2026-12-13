# ERIS — agent loop until done, and watching videos

Objective: bring the two ideas taken from the "chat vs agent: the loop" video into ERIS: the agent is told how it will know it is done and loops until it is, and ERIS can watch (frames) and listen to (transcript) a video from a link such as TikTok. Branch: `feature/eris-agent-loop-and-video` (stacked on `feature/eris-health-fixes`). Delivery: `ask-on-risk`. Runner: `.venv\Scripts\python.exe -m pytest tests/<file>.py -x`.

## Specs

- **S1 — Done criterion.** Source: the video, "No le digas los pasos. Dile cómo sabrá que ha terminado" / "Acaba cuando todas las pruebas pasen". `agent_loop` accepts `done_when` (text). The planner, every step and the final verifier receive it; the verifier answers SI only if the criterion is met. It is stored in the task record. Without `done_when` the behavior is unchanged.
- **S2 — A criterion that names tests needs a passing test run.** When `done_when` mentions tests (pruebas, tests, pytest), the run is `completed` only if the last `run_checks` of kind `test` passed and ran after the last code write; otherwise it lists "el criterio pide pruebas que pasen y no hay una ejecución de pruebas que pasó" as unverified.
- **S3 — Loop until done.** Source: the video, "Piensa qué hacer, lo hace con una herramienta, mira qué ha pasado y vuelve a empezar. Hasta que acaba." With `done_when`, a run that ends `failed` re-plans from what failed (unverified items, last failed check) and runs again, up to `max_rounds` (default 3 with `done_when`, 1 without; at most 5). `blocked` and `waiting_for_user` never start another round. `max_steps` still bounds the whole run. Each round is recorded (`rounds`: number, state, unverified).
- **S4 — Unattended tasks carry the criterion.** `unattended_tasks add` accepts `done_when`, stores it with each task of that call and passes it to `agent_loop`.
- **S5 — ERIS can watch and listen to a video.** Source: the user, "Eris puede ver videos y escuchar?". `video_analyzer` accepts any link yt-dlp supports (TikTok, X, Instagram, Vimeo, …), not only YouTube. New action `watch` (link `url` or local `file`): downloads up to 720p, transcribes the audio of the downloaded file with timestamps (local Whisper on CPU, so every line has its time; the older actions keep using platform subtitles first), extracts up to 12 frames spread over the video, and asks the Gemini vision model to describe them together with the transcript (key moments with times, on-screen text, summary). Without a Gemini key it still returns the transcript and the frame paths and says vision is unavailable. Files go to `data/video_cache/<id>/`.
- **S6 — The video tools are installed and documented.** The `.venv` gets `yt-dlp`, `faster-whisper`, `av<18` (faster-whisper 1.2 breaks on PyAV 18+) and `imageio-ffmpeg` (portable ffmpeg, no PATH needed); `requirements.txt` lists them. Declarations of `agent_loop`, `unattended_tasks` and `video_analyzer` describe the new parameters; AGENTS.md documents both features.

## Tasks

| ID | Spec | Task | Route | Risk | Status | Commit |
|---|---|---|---|---|---|---|
| T1 | S1–S3 | `done_when`, test criterion, rounds in `agent_loop` | inline | item 6 (agent completion logic) | done (RED 9 → GREEN; suite 950) | see git log |
| T2 | S4 | `done_when` through `unattended_tasks` and the runner | inline | none | done (RED 3 → GREEN) | see git log |
| T3 | S5 | `video_analyzer`: any link, `watch` action | inline | none | done (RED 9+2 → GREEN) | see git log |
| T4 | S6 | Install deps in `.venv`, requirements, declarations, AGENTS.md, live run on the TikTok video | inline | item 5 (dependencies) | pending | |

## Log

- **L1** (2026-12-13) — User: "bueno lo que te trato de decir ahora que viste el video son 2 cosas / Eris puede ver videos y escuchar? / si ves como es una IA Agentica como lo plantea el video quiero que tomes Ideas del video que te mande y se lo puedas colcoar a Eris, si me entiedes yo te pueda pasar un video , repositorio entre otras cosas para que puedas ver y tener Idea para que le puedas implementar a Eris". Then, to the proposal (done criterion in `agent_loop` + ERIS watching and listening to videos): "dale realiza un plan de tallado y trabajas".
- **L2** (2026-12-13) — Findings before writing: `agent_loop` runs its plan once and ends `failed` when verification fails (no loop back), and has no completion criterion parameter. `video_analyzer` has the transcription code but rebuilds every link as a YouTube URL (TikTok is rejected), never looks at frames for a link, and its deps (`yt_dlp`, `faster_whisper`, `imageio_ffmpeg`) are missing from `.venv`. Decision: rounds only when `done_when` is given (the criterion is what tells the agent when to stop; it also keeps runs without one unchanged and limits free-tier Gemini use).
