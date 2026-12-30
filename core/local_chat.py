"""The brain on this PC: the last resort of the owner's chats (core/gemini_text_chat.py).

When no cloud model answered, the small model that already looks at the screen
(core/local_vision.py: qwen3-vl 4B on Ollama) answers with a few tools, so a limit in the
cloud never leaves her without words. In a trial it chose the right tool in 5 of 5 requests,
in 1-2 s (14 s the first time: it has to load), next to the voice server.
"""
from __future__ import annotations

import asyncio
import json

RANKED = 10  # tools that fit the request, besides ALWAYS
ALWAYS = ("open_app", "desktop_control", "computer_settings", "web_search", "eris_body")
ROUNDS = 6
NUM_CTX = 8192
_RESULT_CHARS = 1500


def system_text() -> str:
    from datetime import datetime
    from core import owner
    return owner.fill(
        "Sos Eris, la compañera de @OWNER@ que vive en su PC: cálida, directa y con humor. Hablás en español, "
        "en una o dos frases cortas, sin listas. Si lo que te pide lo hace una de tus herramientas, usala ya, "
        "sin pedir permiso. Nunca digas que hiciste algo si una herramienta no lo hizo; si ninguna sirve, decilo. "
        f"No inventes datos. Ahora es {datetime.now():%d/%m/%Y %H:%M}.")


async def answer(user_text: str, past: list[dict], tools: list[dict], run_tool) -> str:
    """The local model's reply, after running the tools it asks for; "" when it cannot.

    ``past``: earlier messages of the chat. ``run_tool(name, args)`` goes through the
    permission gate like any other tool call of the chat."""
    from core import local_vision
    if not local_vision._config()["enabled"] or not await asyncio.to_thread(local_vision._server_ready):
        return ""
    messages = [{"role": "system", "content": system_text()}, *past, {"role": "user", "content": user_text}]
    known = {t["function"]["name"] for t in tools}
    made: set[str] = set()
    offered: list[dict] | None = tools
    for round_ in range(ROUNDS):
        if round_ == ROUNDS - 1:
            offered = None  # time to answer
        message, why = await asyncio.to_thread(
            local_vision.chat, messages, offered, temperature=0.2, num_ctx=NUM_CTX)
        if message is None:
            print(f"[LocalChat] {why}")
            return ""
        calls = (message.get("tool_calls") or []) if offered else []
        if not calls:
            return local_vision.without_thoughts(message.get("content"))
        messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls})
        for call in calls:
            wanted = call.get("function") or {}
            name, args = str(wanted.get("name") or ""), wanted.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            key = f"{name} {json.dumps(args, sort_keys=True, ensure_ascii=False)}"
            if name not in known:
                result = f"No existe la herramienta {name}."
            elif key in made:  # a small model may ask for the same thing for ever
                result, offered = "Eso ya lo hiciste: contestale con lo que tenés.", None
            else:
                made.add(key)
                result = str(await run_tool(name, args if isinstance(args, dict) else {}))
            messages.append({"role": "tool", "tool_name": name, "content": result[:_RESULT_CHARS]})
    return ""
