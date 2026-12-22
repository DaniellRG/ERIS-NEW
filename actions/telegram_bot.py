"""telegram_bot — ERIS's Telegram tool.

The live chat with the owner runs in core/telegram_channel.py (owner only,
same brain as the desktop, permission asked on the phone). This tool starts,
stops and reports that channel, and lets ERIS send messages and files.
Pair the bot first: python scripts/telegram_pair.py
"""
from __future__ import annotations

import os

from core import telegram_channel as tc


def _owner_chat():
    who = tc.owner()
    return who[1] if who else None


def _send_message(parameters: dict) -> str:
    text = str(parameters.get("text") or "").strip()
    if not text:
        return "Falta 'text'."
    chat_id = parameters.get("chat_id") or _owner_chat()
    if not chat_id:
        return "Telegram no está vinculado todavía (python scripts/telegram_pair.py)."
    if str(chat_id) == str(_owner_chat()):
        return tc.notify(text)
    token = tc.get_token()
    if not token:
        return "Falta el token del bot (python scripts/telegram_pair.py)."
    try:
        for part in tc.split_text(text):
            tc.BotAPI(token).call("sendMessage", chat_id=chat_id, text=part)
        return f"Mensaje enviado al chat {chat_id}."
    except tc.TelegramError as e:
        return f"No pude enviar el mensaje: {e}"


def _send_file(parameters: dict) -> str:
    file_path = str(parameters.get("file_path") or "").strip()
    chat_id = parameters.get("chat_id") or _owner_chat()
    if not chat_id or not file_path:
        return "Faltan 'file_path' (y 'chat_id' si Telegram no está vinculado)."
    if not os.path.isfile(file_path):
        return f"Archivo no encontrado: {file_path}"
    token = tc.get_token()
    if not token:
        return "Falta el token del bot (python scripts/telegram_pair.py)."
    try:
        with open(file_path, "rb") as fh:
            tc.BotAPI(token).call("sendDocument", files={"document": (os.path.basename(file_path), fh)},
                                  chat_id=chat_id, caption=str(parameters.get("text") or ""))
        return f"Archivo enviado: {os.path.basename(file_path)}"
    except tc.TelegramError as e:
        return f"No pude enviar el archivo: {e}"


def _status() -> str:
    who = tc.owner()
    lines = [
        f"Canal: {'activo' if tc.running() else 'detenido'}",
        f"Token: {'configurado' if tc.get_token() else 'falta'}",
        f"Dueño vinculado: {'sí' if who else 'no'}",
    ]
    if not tc.get_token() or not who:
        lines.append("Para vincular: python scripts/telegram_pair.py")
    return "\n".join(lines)


def telegram_bot(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "status").strip().lower()
    if action == "send_message":
        return _send_message(params)
    if action == "send_file":
        return _send_file(params)
    if action == "start_bot":
        return tc.start()
    if action == "stop_bot":
        return tc.stop()
    if action == "status":
        return _status()
    if action in ("list_chats", "read_messages", "get_updates"):
        return ("Los mensajes del dueño los atiende el canal de Telegram en vivo; "
                "leerlos aparte se los robaría al canal.")
    return f"Acción desconocida: {action}. Válidas: send_message, send_file, start_bot, stop_bot, status"


def ensure_bot_started() -> None:
    """Called at ERIS startup: start the channel when the bot is paired."""
    if tc.get_token() and tc.owner() is not None and not tc.running():
        print(f"[ERIS] {tc.start()}")
