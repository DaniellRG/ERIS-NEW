"""
data_encryption.py — Cifrado de datos: textos y archivos sensibles con AES-256-GCM (core/secret_box.py).

La clave la guarda Windows para la cuenta del dueño; en otro sistema se pide una contraseña.
Lo cifrado antes del 2026-12-29 (un XOR) se sigue leyendo con su clave vieja y no se toca.
"""
import base64
import hashlib
import json
import os
import re
import secrets
from datetime import datetime
from pathlib import Path

from core import secret_box

_BASE = Path(__file__).resolve().parent.parent
_ENCRYPTED_DIR = _BASE / "data" / "encrypted"
_KEY_FILE = _BASE / "config" / "encryption_key.json"  # the old way: only read
_KEYS_FILE = _BASE / "config" / "encryption_keys.json"
_NO_KEEPER = "Esta PC no puede guardar la clave de forma segura: decime una contraseña (password) para cifrar."


def data_encryption(parameters: dict = None, player=None) -> str:
    """
    Cifrado de datos.
    Acciones: encrypt, decrypt, encrypt_file, decrypt_file, list_encrypted, generate_key,
              backup_keys, restore_keys, status, secure_delete, hash_data, verify
    """
    params = parameters or {}
    action = str(params.get("action") or "status").lower()
    _ENCRYPTED_DIR.mkdir(parents=True, exist_ok=True)
    actions = {
        "encrypt": _encrypt_data, "decrypt": _decrypt_data, "encrypt_file": _encrypt_file, "decrypt_file": _decrypt_file,
        "list_encrypted": _list_encrypted, "change_key": _generate_key, "generate_key": _generate_key, "backup_keys": _backup_keys,
        "restore_keys": _restore_keys, "status": _get_status, "secure_delete": _secure_delete, "hash_data": _hash_data,
        "verify": _verify_integrity}
    if action not in actions:
        return "Acciones: " + ", ".join(actions)
    try:
        return actions[action](params)
    except secret_box.NoKeeper as e:
        return f"Error: {_NO_KEEPER} ({e})"
    except secret_box.Wrong as e:
        return f"Error: {e}. No escribí nada."
    except (OSError, ValueError, KeyError) as e:
        return f"Error de cifrado: {type(e).__name__}: {e}"


def _entry_path(name) -> Path:
    name = str(name or "").strip()
    if not name or re.search(r'[\\/:*?"<>|\x00-\x1f]', name) or name in (".", ".."):
        raise ValueError("el nombre no puede llevar barras ni signos")
    return _ENCRYPTED_DIR / f"{name}.json"


def _about(entry: dict) -> bytes:
    """What is tied to the sealed data: changing any of it makes it impossible to open."""
    return json.dumps([entry.get(k) for k in ("v", "name", "original_file", "key_id", "salt")], ensure_ascii=False).encode("utf-8")


def _save(name: str, data: bytes, password: str, original_file: str = "") -> str:
    path = secret_box.free_path(_entry_path(name))
    entry = {"v": 2, "name": path.stem, "original_file": original_file, "key_id": "", "salt": ""}
    if password:
        salt = secrets.token_bytes(16)
        entry["salt"] = base64.b64encode(salt).decode("ascii")
        key = secret_box.from_password(password, salt)
    else:
        entry["key_id"], key = secret_box.Keys(_KEYS_FILE).current()
    entry["sealed"] = base64.b64encode(secret_box.seal(data, key, _about(entry))).decode("ascii")
    entry.update(timestamp=datetime.now().isoformat(), size=len(data))
    with open(path, "x", encoding="utf-8") as out:
        out.write(json.dumps(entry, indent=2, ensure_ascii=False))
    return path.stem


def _open(entry: dict, password: str) -> tuple[bytes, str]:
    """The data of an entry and a word about how it was closed."""
    if entry.get("v") == 2:
        if entry.get("salt"):
            if not password:
                raise ValueError("se cifró con una contraseña: decímela (password)")
            key = secret_box.from_password(password, base64.b64decode(entry["salt"]))
        else:
            key = secret_box.Keys(_KEYS_FILE).get(entry["key_id"])
        return secret_box.unseal(base64.b64decode(entry["sealed"]), key, _about(entry)), ""
    key = _old_key()
    if not key:
        raise ValueError("falta la clave vieja (config/encryption_key.json)")
    data = _old_xor(base64.b64decode(entry["encrypted_data"]), hashlib.sha256(key.encode()).digest())
    if entry.get("hash") and hashlib.sha256(data).hexdigest() != entry["hash"]:
        raise secret_box.Wrong("la clave vieja no es la de este dato o fue cambiado")
    return data, "\n(Cifrado con el método viejo, que es débil. Si te importa, volvé a cifrarlo y después borrá el viejo.)"


def _old_key() -> str:
    try:
        return json.loads(_KEY_FILE.read_text(encoding="utf-8")).get("key", "")
    except (OSError, ValueError):
        return ""


def _old_xor(data: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def _encrypt_data(params: dict) -> str:
    text = params.get("text", "")
    if not text:
        return "Error: se requiere 'text'"
    name = _save(params.get("name") or f"data_{datetime.now():%Y%m%d_%H%M%S}", text.encode("utf-8"), params.get("password", ""))
    return "Datos cifrados: '{}' ({} chars)".format(name, len(text))


def _load(name) -> dict | None:
    path = _entry_path(name)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _decrypt_data(params: dict) -> str:
    name = params.get("name", "")
    if name:
        entry = _load(name)
        if entry is None:
            return "No encontrado: {}".format(name)
    elif params.get("text"):
        entry = {"encrypted_data": params["text"]}  # only the old way gave loose texts
    else:
        return "Error: se requiere 'name'"
    data, note = _open(entry, params.get("password", ""))
    return "Descifrado: {}{}".format(data.decode("utf-8"), note)


def _encrypt_file(params: dict) -> str:
    filepath = params.get("filepath", "")
    if not filepath:
        return "Error: se requiere 'filepath'"
    path = Path(filepath)
    if not path.is_file():
        return "Archivo no existe: {}".format(filepath)
    data = path.read_bytes()
    name = _save(path.stem, data, params.get("password", ""), path.name)
    return "Archivo cifrado: '{}' ({} bytes) con el nombre '{}'. El original sigue sin cifrar en su lugar.".format(path.name, len(data), name)


def _decrypt_file(params: dict) -> str:
    name = params.get("name", "")
    if not name:
        return "Error: se requiere 'name'"
    entry = _load(name)
    if entry is None:
        return "No encontrado: {}".format(name)
    data, note = _open(entry, params.get("password", ""))
    output = params.get("output") or _BASE / "data" / "decrypted" / Path(entry.get("original_file") or name).name
    path = secret_box.free_path(Path(output))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return "Archivo descifrado: {}{}".format(path, note)


def _entries():
    for path in _ENCRYPTED_DIR.glob("*.json"):
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            entry = None
        if not isinstance(entry, dict) or "encrypted_data" in entry or "sealed" in entry:
            yield path, entry


def _list_encrypted(params: dict = None) -> str:
    files = sorted(_entries(), key=lambda x: x[0].stat().st_mtime, reverse=True)
    if not files:
        return "No hay archivos cifrados"
    lines = ["Archivos cifrados ({}):".format(len(files))]
    for path, entry in files:
        if not isinstance(entry, dict):
            lines.append("  {} (error)".format(path.stem))
            continue
        how = ("con contraseña" if entry.get("salt") else "clave de esta PC") if entry.get("v") == 2 else "método viejo, débil"
        lines.append("  {} | {} bytes | {} | {}".format(path.stem, entry.get("size", 0), str(entry.get("timestamp", "?"))[:10], how))
    return "\n".join(lines)


def _generate_key(params: dict) -> str:
    if params.get("key"):
        return "Las claves las hago yo al azar. Para cifrar con algo tuyo, usá password al cifrar."
    secret_box.Keys(_KEYS_FILE).new()
    return "Clave nueva: la uso para lo próximo que cifres. Lo que ya estaba cifrado se sigue abriendo con la suya."


def _backup_keys(params: dict) -> str:
    password = params.get("password", "")
    if not password:
        return "Error: la copia de las claves va cerrada con una contraseña: decímela (password)."
    keys = secret_box.Keys(_KEYS_FILE).export()
    if not keys:
        return "No hay claves para respaldar"
    salt = secrets.token_bytes(16)
    sealed = secret_box.seal(json.dumps(keys).encode("ascii"), secret_box.from_password(password, salt), b"eris-keys")
    path = secret_box.free_path(Path(params.get("output") or _BASE / "data" / f"claves_{datetime.now():%Y%m%d}.eriskeys"))
    path.write_text(json.dumps({"salt": base64.b64encode(salt).decode("ascii"), "sealed": base64.b64encode(sealed).decode("ascii")}),
                    encoding="utf-8")
    return f"Copia de {len(keys)} claves en {path}. Guardala fuera de esta PC: si reinstalás Windows, sin ella no se abre lo cifrado."


def _restore_keys(params: dict) -> str:
    path, password = Path(params.get("filepath") or ""), params.get("password", "")
    if not path.is_file() or not password:
        return "Error: se requiere 'filepath' (la copia de las claves) y 'password'"
    kept = json.loads(path.read_text(encoding="utf-8"))
    key = secret_box.from_password(password, base64.b64decode(kept["salt"]))
    added = secret_box.Keys(_KEYS_FILE).bring(json.loads(secret_box.unseal(base64.b64decode(kept["sealed"]), key, b"eris-keys")))
    return f"Claves recuperadas: {added}"


def _get_status(params: dict = None) -> str:
    files = [(p, e) for p, e in _entries()]
    old = sum(1 for _, e in files if isinstance(e, dict) and e.get("v") != 2)
    said = "Cifrado: {} cifrados ({:.1f}KB) | Claves de esta PC: {}".format(
        len(files), sum(p.stat().st_size for p, _ in files) / 1024, secret_box.Keys(_KEYS_FILE).count())
    if old:
        said += f" | {old} con el método viejo, que es débil: se abren igual; para protegerlos hay que cifrarlos de nuevo"
    return said


def _secure_delete(params: dict) -> str:
    name = params.get("name", "")
    if not name:
        return "Error: se requiere 'name'"
    entry_path = _entry_path(name)
    if not entry_path.exists():
        return "No encontrado: {}".format(name)
    size = entry_path.stat().st_size
    entry_path.write_bytes(os.urandom(size))
    entry_path.unlink()
    return " '{}' eliminado".format(name)


def _hash_data(params: dict) -> str:
    text = params.get("text", "")
    algorithm = params.get("algorithm", "sha256")
    if not text:
        return "Error: se requiere 'text'"

    if algorithm == "sha256":
        result = hashlib.sha256(text.encode()).hexdigest()
    elif algorithm == "sha512":
        result = hashlib.sha512(text.encode()).hexdigest()
    elif algorithm == "md5":
        result = hashlib.md5(text.encode()).hexdigest()
    elif algorithm == "sha1":
        result = hashlib.sha1(text.encode()).hexdigest()
    else:
        return "Algoritmos: sha256, sha512, md5, sha1"

    return "{}({}) = {}".format(algorithm, text[:30], result)


def _verify_integrity(params: dict) -> str:
    name = params.get("name", "")
    if not name:
        return "Error: se requiere 'name'"
    entry = _load(name)
    if entry is None:
        return "No encontrado: {}".format(name)
    try:
        _open(entry, params.get("password", ""))
    except secret_box.Wrong as e:
        return "INTEGRIDAD COMPROMETIDA: '{}': {}".format(name, e)
    return "Integridad VERIFICADA: '{}' se abre y está entero".format(name)
