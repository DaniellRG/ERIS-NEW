# -*- coding: utf-8 -*-
"""
play_direct.py — One thing he names, put on at once: a YouTube video or song, a link, or a file of the PC.
"""
import os


def play_direct(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    query, url, video_id, path = (str(params.get(key) or "").strip() for key in ("query", "url", "video_id", "file_path"))
    action = str(params.get("action") or "play").lower().strip()
    if action not in ("play", "play_direct", "abrir", "url", "file"):
        return f"Acción '{action}' no reconocida. Usa: play, url, file"
    if not path and query and os.path.exists(query):
        path = query
    if path:
        from actions.music_player import music_player
        return music_player({"action": "play_file", "path": path}, player=player)
    if not (query or url or video_id):
        return "Error: Se requiere 'query', 'url', 'video_id', o 'file_path'."
    from actions.youtube_video import youtube_video
    return youtube_video({"action": "play", "query": query, "url": url, "video_id": video_id}, player=player)
