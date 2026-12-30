"""What she encrypts is really closed, and what was closed the old way still opens."""
import base64
import hashlib
import json
import os

import pytest

from actions import data_encryption as de
from actions import file_encryptor as fe
from core import secret_box


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    monkeypatch.setattr(de, "_BASE", tmp_path)
    monkeypatch.setattr(de, "_ENCRYPTED_DIR", tmp_path / "data" / "encrypted")
    monkeypatch.setattr(de, "_KEY_FILE", tmp_path / "config" / "encryption_key.json")
    monkeypatch.setattr(de, "_KEYS_FILE", tmp_path / "config" / "encryption_keys.json", raising=False)
    monkeypatch.setattr(fe, "DATA_FILE", tmp_path / "log.json")
    monkeypatch.setattr(secret_box, "_N", 2 ** 10)  # a quick one for the tests
    # A keeper that works on every system: the key turned around, never as it is.
    monkeypatch.setattr(secret_box, "_dpapi", lambda data, back: bytes(255 - b for b in data))
    return tmp_path


def call(**params):
    return de.data_encryption(params)


def test_a_text_goes_and_comes_back(place):
    assert "cifrados" in call(action="encrypt", text="mi secreto ñ", name="uno")
    raw = (place / "data" / "encrypted" / "uno.json").read_text(encoding="utf-8")
    assert "secreto" not in raw and hashlib.sha256("mi secreto ñ".encode()).hexdigest() not in raw
    assert call(action="decrypt", name="uno") == "Descifrado: mi secreto ñ"
    assert "VERIFICADA" in call(action="verify", name="uno")


def test_the_same_text_never_looks_the_same(place):
    zeros = "\0" * 64
    call(action="encrypt", text=zeros, name="a")
    call(action="encrypt", text=zeros, name="b")
    a, b = (base64.b64decode(json.loads((place / "data" / "encrypted" / f"{n}.json").read_text())["sealed"]) for n in "ab")
    assert a[12:] != b[12:] and a[12:44] != a[44:76]  # the old way repeated its key every 32 letters


def test_the_key_is_never_in_clear(place):
    call(action="encrypt", text="x", name="uno")
    key = secret_box.Keys(de._KEYS_FILE).current()[1]
    for path in place.rglob("*"):
        if path.is_file():
            raw = path.read_bytes()
            assert key not in raw and base64.b64encode(key) not in raw and key.hex().encode() not in raw
    assert not de._KEY_FILE.exists()


@pytest.mark.parametrize("field", ["sealed", "name", "original_file"])
def test_a_change_is_noticed(place, field):
    call(action="encrypt", text="pagar 10", name="uno")
    path = place / "data" / "encrypted" / "uno.json"
    entry = json.loads(path.read_text(encoding="utf-8"))
    if field == "sealed":
        raw = bytearray(base64.b64decode(entry["sealed"]))
        raw[15] ^= 1
        entry["sealed"] = base64.b64encode(raw).decode()
    else:
        entry[field] = "otro"
    path.write_text(json.dumps(entry), encoding="utf-8")
    assert "Error" in call(action="decrypt", name="uno")
    assert "COMPROMETIDA" in call(action="verify", name="uno")


def test_what_was_closed_the_old_way_still_opens(place):
    """Exactly what the old code left on the disk; not a byte of it changes."""
    key = base64.b64encode(b"k" * 32).decode()
    mask = hashlib.sha256(key.encode()).digest()
    data = "lo de antes, ñandú".encode()
    (place / "config").mkdir()
    de._ENCRYPTED_DIR.mkdir(parents=True)
    de._KEY_FILE.write_text(json.dumps({"key": key}), encoding="utf-8")
    old = de._ENCRYPTED_DIR / "viejo.json"
    old.write_text(json.dumps({"name": "viejo", "original_file": "v.txt", "hash": hashlib.sha256(data).hexdigest(), "size": len(data),
                               "encrypted_data": base64.b64encode(bytes(b ^ mask[i % 32] for i, b in enumerate(data))).decode()}))
    before = old.read_bytes(), de._KEY_FILE.read_bytes()
    assert "lo de antes, ñandú" in call(action="decrypt", name="viejo")
    assert "descifrado" in call(action="decrypt_file", name="viejo")
    assert (place / "data" / "decrypted" / "v.txt").read_bytes() == data
    assert "VERIFICADA" in call(action="verify", name="viejo")
    assert "débil" in call(action="status") and "débil" in call(action="list_encrypted")
    call(action="encrypt", text="nuevo", name="viejo")  # the same name never writes over it
    call(action="generate_key")
    assert (old.read_bytes(), de._KEY_FILE.read_bytes()) == before
    assert call(action="decrypt", name="viejo (1)") == "Descifrado: nuevo"


def test_a_new_key_leaves_the_old_things_open(place):
    call(action="encrypt", text="uno", name="uno")
    call(action="generate_key")
    call(action="encrypt", text="dos", name="dos")
    assert "uno" in call(action="decrypt", name="uno") and "dos" in call(action="decrypt", name="dos")


def test_the_copy_of_the_keys_is_closed_and_works_elsewhere(place):
    call(action="encrypt", text="uno", name="uno")
    assert "contraseña" in call(action="backup_keys")
    copy = place / "copia.eriskeys"
    call(action="backup_keys", password="abc", output=str(copy))
    key = secret_box.Keys(de._KEYS_FILE).current()[1]
    assert base64.b64encode(key) not in copy.read_bytes()
    de._KEYS_FILE.unlink()  # another PC
    assert "Error" in call(action="decrypt", name="uno")
    assert "Error" in call(action="restore_keys", filepath=str(copy), password="mal")
    assert "1" in call(action="restore_keys", filepath=str(copy), password="abc")
    assert "uno" in call(action="decrypt", name="uno")


def test_without_a_keeper_it_asks_for_a_password(place, monkeypatch):
    def nobody(data, back):
        raise secret_box.NoKeeper("no hay")
    monkeypatch.setattr(secret_box, "_dpapi", nobody)
    assert "contraseña" in call(action="encrypt", text="x", name="uno")
    assert not de._KEYS_FILE.exists() and not list(de._ENCRYPTED_DIR.glob("*"))
    call(action="encrypt", text="x", name="uno", password="abc")
    assert "contraseña" in call(action="decrypt", name="uno")
    assert "Error" in call(action="decrypt", name="uno", password="mal")
    assert call(action="decrypt", name="uno", password="abc") == "Descifrado: x"


def test_a_name_never_leaves_the_folder(place):
    for name in ("../fuera", "..\\fuera", "C:fuera", ".."):
        assert "Error" in call(action="encrypt", text="x", name=name)
        assert "Error" in call(action="secure_delete", name=name)
    assert not list(place.rglob("fuera*"))


@pytest.mark.skipif(os.name != "nt", reason="Windows keeps the key")
def test_windows_keeps_a_key(monkeypatch):
    monkeypatch.undo()
    key = os.urandom(32)
    kept = secret_box.protect(key)
    assert key not in base64.b64decode(kept) and secret_box.unprotect(kept) == key


# ── files with a password ──

@pytest.mark.parametrize("size", [0, 5, 16, 33])
def test_a_file_goes_and_comes_back(place, monkeypatch, size):
    monkeypatch.setattr(secret_box, "PIECE", 16)
    path, data = place / "nota.txt", os.urandom(size)
    path.write_bytes(data)
    assert "encriptado" in fe.file_encryptor({"action": "encrypt", "path": str(path), "password": "abc"})
    closed = place / "nota.txt.enc"
    assert path.read_bytes() == data and secret_box.is_sealed_file(closed)
    assert "nota (1).txt" in fe.file_encryptor({"action": "decrypt", "path": str(closed), "password": "abc"})
    assert (place / "nota (1).txt").read_bytes() == data and path.read_bytes() == data


@pytest.mark.parametrize("harm", ["password", "byte", "cut", "swap", "more"])
def test_a_wrong_or_changed_file_writes_nothing(place, monkeypatch, harm):
    monkeypatch.setattr(secret_box, "PIECE", 16)
    path = place / "nota.txt"
    path.write_bytes(os.urandom(64))
    fe.file_encryptor({"action": "encrypt", "path": str(path), "password": "abc"})
    path.unlink()
    closed = place / "nota.txt.enc"
    raw, head = bytearray(closed.read_bytes()), 31
    if harm == "byte":
        raw[-1] ^= 1
    if harm == "cut":
        raw = raw[:head + 32 * 2]  # whole pieces are missing at the end
    if harm == "swap":
        raw[head:head + 32], raw[head + 32:head + 64] = raw[head + 32:head + 64], raw[head:head + 32]
    if harm == "more":
        raw += raw[-32:]
    closed.write_bytes(raw)
    said = fe.file_encryptor({"action": "decrypt", "path": str(closed), "password": "mal" if harm == "password" else "abc"})
    assert "Error" in said and sorted(p.name for p in place.glob("nota*")) == ["nota.txt.enc"]


def test_an_old_file_still_opens(place):
    data, salt = b"una carta de antes" * 5, b"s" * 16
    key = hashlib.pbkdf2_hmac("sha256", b"abc", salt, 200000)
    old = place / "carta.txt.enc"
    old.write_bytes(salt + bytes(b ^ key[i % 32] for i, b in enumerate(data)))
    before = old.read_bytes()
    assert "formato viejo" in fe.file_encryptor({"action": "decrypt", "path": str(old), "password": "abc"})
    assert (place / "carta.txt").read_bytes() == data and old.read_bytes() == before
