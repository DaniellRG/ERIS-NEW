"""Pair ERIS's Telegram bot with its owner.

Run on the PC:  .venv\\Scripts\\python.exe scripts\\telegram_pair.py

1. Paste the token BotFather gave you (it is not shown while you type).
2. Send the bot the message this script prints: /start <code>
The sender of that message becomes the only person ERIS answers.
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import telegram_channel as tc  # noqa: E402


def main() -> int:
    token = tc.get_token()
    if token and input("Ya hay un token guardado. ¿Usar otro? [s/N]: ").strip().lower() not in ("s", "si", "sí"):
        pass
    else:
        token = getpass.getpass("Pegá el token de BotFather (no se muestra): ").strip()
    if not token:
        print("No ingresaste un token.")
        return 1
    api = tc.BotAPI(token)
    try:
        me = api.call("getMe")
    except tc.TelegramError as e:
        print(f"Telegram rechazó el token: {e}")
        return 1
    tc.save_token(token)
    code = tc.new_code()
    print(f"\nToken válido: tu bot es @{me.get('username')}.")
    print(f"Ahora, desde tu celular, mandale a @{me.get('username')} exactamente este mensaje:\n")
    print(f"    /start {code}\n")
    print("Esperando hasta 5 minutos...")
    try:
        st = tc.pair(api, code)
    except tc.TelegramError as e:
        print(f"Error hablando con Telegram: {e}")
        return 1
    if not st:
        print("No llegó el código a tiempo. Volvé a correr el comando.")
        return 1
    print(f"Listo: ERIS te reconoce como {st.get('owner_name') or 'su dueño'}. "
          "Reiniciá ERIS para que el canal arranque solo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
