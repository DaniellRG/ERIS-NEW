"""project_builder.py: the skeleton of a small Python project (a folder, main.py and one test).

A complete project, or one in another language, is agent_loop's job.
"""

import re
from pathlib import Path

_MAIN = '''def main():
    print("Hola desde {name}")


if __name__ == "__main__":
    main()
'''

_TEST = '''import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main


class TestMain(unittest.TestCase):
    def test_main_runs(self):
        self.assertIsNone(main.main())


if __name__ == "__main__":
    unittest.main()
'''


def _folder(params: dict) -> Path:
    """Where the project goes: the asked folder, or the desktop he sees."""
    asked = str(params.get("output_dir") or "").strip()
    if asked:
        return Path(asked).expanduser()
    from core.user_folders import folder

    return folder("desktop")


def project_builder(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    kind = str(params.get("project_type") or params.get("tipo") or "python").strip().lower()
    name = str(params.get("project_name") or params.get("nombre") or "").strip()
    if kind != "python":
        return (f"Error: esta herramienta solo crea proyectos Python, no '{kind}'. "
                "Para otro tipo de proyecto se usa agent_loop con la meta completa.")
    if not re.fullmatch(r"\w[\w .-]*", name) or name.endswith("."):
        return "Error: hace falta project_name, solo con letras, números, espacios, guiones o puntos."
    target = _folder(params) / name
    if target.exists():
        return f"Error: ya existe {target}. No se cambió nada: hace falta otro nombre."
    try:
        (target / "tests").mkdir(parents=True)
        (target / "main.py").write_text(_MAIN.format(name=name), encoding="utf-8")
        (target / "tests" / "test_main.py").write_text(_TEST, encoding="utf-8")
    except OSError as e:
        return f"Error al crear el proyecto {name}: {e}"
    return f"Proyecto {name} creado en {target}, con main.py y una prueba (python -m unittest discover tests)."
