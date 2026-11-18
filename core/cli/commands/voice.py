"""
core/cli/commands/voice.py — Comando de gestión de voz (TTS/STT).

Permite configurar y probar los sistemas de texto-a-voz y reconocimiento de voz.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class VoiceCommand(Command):
    name = "voice"
    description = "Gestionar síntesis y reconocimiento de voz"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        sub = parser.add_subparsers(dest="action")
        sub.add_parser("list", help="Listar backends de voz disponibles")
        test = sub.add_parser("test", help="Probar síntesis de voz")
        test.add_argument("texto", nargs="?", default="Hola, soy Eris", help="Texto a sintetizar")
        return parser

    def run(self, args: Any) -> int:
        if args.action == "list":
            print("=== Backends de Voz ===")
            print("  kokoro - Kokoro-82M local (español)")
            print("  edge - Edge TTS de Windows")
            print("  voicebox - Voicebox local (voz clonada, puerto 17493)")
            print("  sapi - Windows SAPI")
            print("  elevenlabs - ElevenLabs API")
            return 0
        if args.action == "test":
            print(f"Sintetizando: {args.texto}")
            try:
                import asyncio
                from core.tts_engine import synthesize
                pcm = asyncio.run(synthesize(args.texto))
                if pcm:
                    print(f"Audio generado: {len(pcm)} bytes PCM")
                else:
                    print("No se generó audio (verificar backend configurado)")
            except Exception as exc:
                print(f"Error: {exc}")
                return 1
            return 0
        print("Acción no reconocida.")
        return 1


__all__ = ["VoiceCommand"]
