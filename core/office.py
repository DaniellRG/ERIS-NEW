"""LibreOffice without a window: any document it opens becomes a PDF that looks the same.

The old converters copied only the plain text of a Word file, a sheet or a
presentation, so tables, pictures and styles were lost. A private profile lets it
work while he has LibreOffice open. Idea: CLI-Anything (HKUDS), which drives the
real program instead of imitating it; no code copied.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

LIMIT_S = 50               # under the 60 s a tool may take
KINDS = frozenset({".doc", ".docx", ".odt", ".rtf", ".txt", ".html", ".xls", ".xlsx", ".ods", ".csv",
                   ".ppt", ".pptx", ".odp"})


def program() -> Optional[str]:
    """LibreOffice's command, or None when it is not installed."""
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found or os.name != "nt":
        return found
    for base in filter(None, (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"))):
        path = Path(base) / "LibreOffice" / "program" / "soffice.com"
        if path.is_file():
            return str(path)
    return None


def to_pdf(source: Path, target: Path) -> bool:
    """True when ``target`` is the finished PDF; False when LibreOffice could not."""
    source, target, tool = Path(source).resolve(), Path(target).resolve(), program()
    if tool is None or source.suffix.lower() not in KINDS:
        return False
    with tempfile.TemporaryDirectory(prefix="eris_office_", ignore_cleanup_errors=True) as work:
        out = Path(work) / "out"
        command = [tool, f"-env:UserInstallation={(Path(work) / 'profile').as_uri()}", "--headless", "--norestore",
                   "--convert-to", "pdf", "--outdir", str(out), str(source)]
        try:
            subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=LIMIT_S, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f"[ERIS] LibreOffice: {type(exc).__name__}")
            return False
        made = out / (source.stem + ".pdf")
        if not made.is_file() or not made.stat().st_size:
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(made), str(target))
    return True
