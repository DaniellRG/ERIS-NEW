"""Real encryption for the owner's files and texts: AES-256-GCM of the `cryptography` library.

What was changed, cut or opened with the wrong password is an error (`Wrong`), never garbage.
A file goes in pieces, each one sealed with its number and with whether it is the last, so
none can be moved, dropped or added.

The key of this PC is never written in clear: Windows keeps it for the owner's account
(DPAPI). Where there is no such keeper there is no key of the PC, and a password is asked.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import struct
from datetime import datetime
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"ERISENC2"
PIECE = 4 * 1024 * 1024
_N, _R, _P = 2 ** 17, 8, 1  # ~128 MB and a few tenths of a second for each password tried


class Wrong(Exception):
    """The key or the password is not the one, or the data was changed."""


class NoKeeper(Exception):
    """This PC cannot keep a key safely: a password is needed."""


def from_password(password: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=_N, r=_R, p=_P).derive(password.encode("utf-8"))


def seal(data: bytes, key: bytes, about: bytes = b"") -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(key).encrypt(nonce, data, about)


def unseal(sealed: bytes, key: bytes, about: bytes = b"") -> bytes:
    try:
        return AESGCM(key).decrypt(sealed[:12], sealed[12:], about)
    except (InvalidTag, ValueError) as exc:
        raise Wrong("la contraseña no es la correcta o los datos fueron cambiados") from exc


def free_path(path: Path) -> Path:
    """The same path, or 'name (1)' when something is there already: nothing is ever written over."""
    n, free = 0, path
    while free.exists():
        n += 1
        free = path.with_name(f"{path.stem} ({n}){path.suffix}")
    return free


def is_sealed_file(path: Path) -> bool:
    with open(path, "rb") as file:
        return file.read(len(MAGIC)) == MAGIC


def _whole(target: Path, pieces) -> Path:
    """Write every piece or leave nothing."""
    target = free_path(target)
    part = target.with_name(f"{target.name}.{secrets.token_hex(4)}.part")
    try:
        with open(part, "xb") as out:
            for piece in pieces:
                out.write(piece)
        os.rename(part, target)
    finally:
        part.unlink(missing_ok=True)
    return target


def seal_file(source: Path, target: Path, password: str) -> Path:
    salt, prefix = secrets.token_bytes(16), secrets.token_bytes(7)
    head = MAGIC + salt + prefix
    box = AESGCM(from_password(password, salt))

    def pieces():
        yield head
        with open(source, "rb") as file:
            number, piece = 0, file.read(PIECE)
            while True:
                after = file.read(PIECE)
                yield box.encrypt(prefix + struct.pack(">I?", number, not after), piece, head)
                if not after:
                    return
                number, piece = number + 1, after
    return _whole(target, pieces())


def unseal_file(source: Path, target: Path, password: str) -> Path:
    def pieces():
        with open(source, "rb") as file:
            head = file.read(len(MAGIC) + 23)
            salt, prefix = head[len(MAGIC):-7], head[-7:]
            if len(head) != len(MAGIC) + 23 or not head.startswith(MAGIC):
                raise Wrong("el archivo no está entero")
            box = AESGCM(from_password(password, salt))
            number, piece = 0, file.read(PIECE + 16)
            while True:
                after = file.read(PIECE + 16)
                try:
                    yield box.decrypt(prefix + struct.pack(">I?", number, not after), piece, head)
                except (InvalidTag, ValueError) as exc:
                    raise Wrong("la contraseña no es la correcta o el archivo fue cambiado") from exc
                if not after:
                    return
                number, piece = number + 1, after
    return _whole(target, pieces())


# ── the keys of this PC ──

def _dpapi(data: bytes, back: bool) -> bytes:
    if os.name != "nt":
        raise NoKeeper("este sistema no guarda claves por su cuenta")
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]
    buffer = ctypes.create_string_buffer(data, len(data))
    given, got = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32")
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    call = crypt.CryptUnprotectData if back else crypt.CryptProtectData
    if not call(ctypes.byref(given), None, None, None, None, 1, ctypes.byref(got)):  # 1: never show a window
        raise NoKeeper(f"Windows no pudo {'abrir' if back else 'guardar'} la clave (error {ctypes.get_last_error()})")
    try:
        return ctypes.string_at(got.data, got.size)
    finally:
        kernel.LocalFree(ctypes.cast(got.data, ctypes.c_void_p))


def protect(key: bytes) -> str:
    return base64.b64encode(_dpapi(key, back=False)).decode("ascii")


def unprotect(kept: str) -> bytes:
    return _dpapi(base64.b64decode(kept), back=True)


class Keys:
    """The keys of this PC, newest last. Old ones stay, so what they closed can still be opened."""

    def __init__(self, path: Path):
        self.path = path

    def _load(self) -> list:
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text(encoding="utf-8"))["keys"]  # damaged: an error, never "empty"

    def _keep(self, name: str, key: bytes) -> None:
        kept = self._load()
        kept.append({"id": name, "protected": protect(key), "created": datetime.now().isoformat(timespec="seconds")})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_name(self.path.name + ".part")
        part.write_text(json.dumps({"keys": kept}, indent=2), encoding="utf-8")
        os.replace(part, self.path)

    def new(self) -> tuple[str, bytes]:
        name, key = secrets.token_hex(4), secrets.token_bytes(32)
        self._keep(name, key)
        return name, key

    def current(self) -> tuple[str, bytes]:
        kept = self._load()
        return (kept[-1]["id"], unprotect(kept[-1]["protected"])) if kept else self.new()

    def get(self, name: str) -> bytes:
        for kept in self._load():
            if kept["id"] == name:
                return unprotect(kept["protected"])
        raise Wrong("la clave con la que se cifró no está en esta PC")

    def count(self) -> int:
        return len(self._load())

    def export(self) -> dict:
        return {k["id"]: base64.b64encode(unprotect(k["protected"])).decode("ascii") for k in self._load()}

    def bring(self, keys: dict) -> int:
        """Add the keys of a copy that are not here. The one in use stays the newest."""
        here = {k["id"] for k in self._load()}
        fresh = {name: base64.b64decode(key) for name, key in keys.items() if name not in here}
        current = self.current() if here else None
        for name, key in fresh.items():
            self._keep(name, key)
        if fresh and current:
            kept = self._load()
            kept.sort(key=lambda k: k["id"] == current[0])
            part = self.path.with_name(self.path.name + ".part")
            part.write_text(json.dumps({"keys": kept}, indent=2), encoding="utf-8")
            os.replace(part, self.path)
        return len(fresh)
