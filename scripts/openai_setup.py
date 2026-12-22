"""Give ERIS GPT (OpenAI) as the brain for agent work.

Run on the PC:  .venv\\Scripts\\python.exe scripts\\openai_setup.py

1. Paste the OpenAI API key (it is not shown).
2. The script checks it and lists the chat models the key can use.
3. Pick one by number. Key and model are saved in config/api_keys.json.

Only agent work (projects, code, checks, unattended tasks) uses GPT; chatting
on the PC, Telegram and Discord keeps the free providers. Restart ERIS after.
To stop using GPT, remove "openai_agent_model" from config/api_keys.json.
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import openai_brain as ob  # noqa: E402


def main() -> int:
    key = getpass.getpass("Pegá la clave de OpenAI (no se ve al escribir) y Enter: ").strip()
    if not key:
        print("No escribiste ninguna clave.")
        return 1
    try:
        models = ob.list_chat_models(key)
    except ob.OpenAIError as e:
        print(f"No funcionó: {e}.")
        return 1
    if not models:
        print("La clave funciona, pero no tiene modelos de chat disponibles.")
        return 1
    print("\nModelos de chat que puede usar tu clave:")
    for n, model in enumerate(models, 1):
        print(f"  {n:>2}. {model}")
    choice = input("\nNúmero del modelo para las tareas grandes: ").strip()
    if not choice.isdigit() or not 1 <= int(choice) <= len(models):
        print("Número inválido; no guardé nada.")
        return 1
    model = models[int(choice) - 1]
    ob.save(key, model)
    print(f"\nListo: ERIS usará {model} en las tareas de agente. Reiniciá ERIS.")
    print("Acordate de poner un límite de gasto (sección Limits) en https://platform.openai.com/settings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
