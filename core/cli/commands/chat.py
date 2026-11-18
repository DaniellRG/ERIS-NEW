"""
core/cli/commands/chat.py — Comando de chat con Eris.

Permite conversar con Eris desde la terminal usando Ollama o Gemini.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class ChatCommand(Command):
    name = "chat"
    description = "Conversar con Eris desde la terminal"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("mensaje", nargs="*", help="Mensaje para Eris")
        parser.add_argument("--interactivo", "-i", action="store_true", help="Modo interactivo")
        return parser

    def run(self, args: Any) -> int:
        mensaje = " ".join(args.mensaje) if args.mensaje else ""
        if args.interactivo or not mensaje:
            return self._modo_interactivo()
        print(f"Enviando a Eris: {mensaje}\n")
        try:
            from core.controller import get_controller
            controller = get_controller()
            respuesta = controller.procesar_mensaje(mensaje)
            print(f"Eris: {respuesta}")
        except Exception as exc:
            print(f"Error: {exc}")
            return 1
        return 0

    def _modo_interactivo(self) -> int:
        print("=== Modo Interactivo de Eris ===")
        print("Escribe 'salir' o 'exit' para terminar.\n")
        try:
            from core.controller import get_controller
            controller = get_controller()
        except Exception as exc:
            print(f"No se pudo inicializar el controlador: {exc}")
            return 1
        while True:
            try:
                usuario = input("Tú: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n¡Hasta luego!")
                return 0
            if usuario.lower() in ("salir", "exit", "quit", "q"):
                print("¡Hasta luego!")
                return 0
            if not usuario:
                continue
            try:
                respuesta = controller.procesar_mensaje(usuario)
                print(f"Eris: {respuesta}\n")
            except Exception as exc:
                print(f"Error: {exc}\n")
        return 0


__all__ = ["ChatCommand"]
