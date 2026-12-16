"""Set up ERIS's Discord bot and pair it with its owner.

Run on the PC:  .venv\\Scripts\\python.exe scripts\\discord_setup.py

1. Paste the bot token from the Discord Developer Portal (it is not shown).
2. Open the invite link this script prints and add the bot to your server.
3. Send the bot a private message with the text this script prints:
   vincular <code>
The sender of that message becomes ERIS's owner on Discord; she only lives in
servers that person created.
"""
from __future__ import annotations

import asyncio
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import discord_bot as db  # noqa: E402

_API = "https://discord.com/api/v10"


def _check_token(token: str) -> dict | None:
    import requests
    try:
        r = requests.get(f"{_API}/users/@me", headers={"Authorization": f"Bot {token}"}, timeout=20)
    except Exception as e:
        print(f"No pude hablar con Discord: {db.redact(e, token)}")
        return None
    if r.status_code != 200:
        print(f"Discord rechazó el token ({r.status_code}).")
        return None
    return r.json()


async def _wait_for_owner(token: str, code: str, timeout_s: float = 300) -> int | None:
    import discord

    intents = discord.Intents.default()
    intents.message_content = True
    found: dict = {}
    client = discord.Client(intents=intents)

    @client.event
    async def on_message(message):
        who = db.pair_from_message(message, code)
        if who is not None:
            found["id"] = who
            await message.channel.send("Listo, ya te reconozco. Desde ahora vivo en tus servidores.")
            await client.close()

    async def deadline():
        await asyncio.sleep(timeout_s)
        await client.close()

    task = asyncio.create_task(deadline())
    try:
        await client.start(token)
    finally:
        task.cancel()
    return found.get("id")


def main() -> int:
    token = db.get_token()
    if token and input("Ya hay un token guardado. ¿Usar otro? [s/N]: ").strip().lower() in ("s", "si", "sí"):
        token = ""
    if not token:
        token = getpass.getpass("Pegá el token del bot (no se muestra): ").strip()
    if not token:
        print("No ingresaste un token.")
        return 1
    me = _check_token(token)
    if not me:
        return 1
    db.save_token(token)
    code = db.new_code()
    print(f"\nToken válido: tu bot es {me.get('username')}.")
    print("\n1) Abrí este enlace y agregá el bot a tu servidor:\n")
    print(f"    {db.invite_url(int(me['id']))}\n")
    print(f"2) Después mandale al bot un MENSAJE PRIVADO con exactamente:\n\n    vincular {code}\n")
    print("Esperando hasta 5 minutos...")
    try:
        who = asyncio.run(_wait_for_owner(token, code))
    except Exception as e:
        print(f"Error hablando con Discord: {db.redact(e, token)}")
        print("Revisá que en el Developer Portal esté activado 'Message Content Intent'.")
        return 1
    if not who:
        print("No llegó el código a tiempo. Volvé a correr el comando.")
        return 1
    print("Listo: ERIS te reconoce en Discord. Reiniciá ERIS para que el bot arranque solo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
