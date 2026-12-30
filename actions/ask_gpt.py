"""Tool ``ask_gpt``: GPT answers or works through the owner's own ChatGPT account."""
from core import gpt_codex


def ask_gpt(parameters: dict = None) -> str:
    p = parameters or {}
    goal = str(p.get("goal") or "").strip()
    question = str(p.get("question") or "").strip()
    action = str(p.get("action") or ("work" if goal and not question else "ask")).strip().lower()
    if action == "status":
        return gpt_codex.status()
    if action == "cancel":
        return gpt_codex.cancel()
    if action == "work":
        return gpt_codex.work(goal or question, str(p.get("folder") or "").strip())
    if action == "ask":
        return gpt_codex.ask(question or goal)
    return "Acciones: ask, work, status, cancel."
