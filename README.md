# ERIS

ERIS is a desktop AI assistant for Windows (and Linux), written in Python with a PyQt6 interface. It talks by voice and text, runs more than 500 tools, and learns from its own sessions.

## Run it

- Windows: `.venv\Scripts\python.exe main.py`
- Linux: `./run_linux.sh`
- Terminal only: `python eris_cli.py`

## Test it

- Full check: `python test_all.py`
- Unit tests: `python -m pytest tests -q`
- Tool registry sync: `python scripts/validate_tools.py`

## Where things live

| Path | What it holds |
|------|---------------|
| `main.py`, `ui.py` | Desktop app entry point and interface |
| `core/` | Brain, chat, voice, permission gate, tool registry |
| `actions/` | One tool per module |
| `agents/` | Specialist agents |
| `skills/` | Built-in and user-created skills |
| `data/knowledge/` | Knowledge files |
| `memory/` | ERIS's memory and state (personal, not shared) |
| `config/` | Settings; `api_keys.json` holds the keys and is never committed |
| `docs/` | Documentation; `docs/archive/` keeps old plans and handoffs |
| `examples/` | Sample documents ERIS created |
| `odd/tasks/` | Feature work in progress |

`AGENTS.md` is the full guide for anyone (or any agent) working on the code.
