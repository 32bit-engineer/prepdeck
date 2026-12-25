"""Each user's own model API keys, encrypted at rest.

KEY_ENCRYPTION_KEYS holds one or more Fernet keys, newest first: the first one encrypts, any of them decrypts. To rotate:
put a new key in front, restart (every saved key is re-encrypted on start), then delete the old one.

    python -m api.keys new         print a new encryption key
    python -m api.keys rekey       re-encrypt every saved key with the first encryption key
    python -m api.keys forget-all  delete every saved key (if the encryption key leaked together with the database)

SELF_HOST=true switches all of this off: the model keys then come from .env, as on your own machine."""

import json
import os
import sys
import time

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from api import db
from utils.errors import APIError


def self_host() -> bool:
    return os.getenv("SELF_HOST", "").strip().lower() in ("1", "true", "yes")


def _box() -> MultiFernet:
    keys = [k.strip() for k in os.getenv("KEY_ENCRYPTION_KEYS", "").split(",") if k.strip()]
    try:
        return MultiFernet([Fernet(k) for k in keys])
    except ValueError:  # none set, or one is not a Fernet key
        raise APIError("This site cannot store API keys yet. Ask its owner to switch it on.")


def _open(row: dict) -> str:
    """The key, or "" when no current encryption key opens it. The owner is sealed in with it, so a row copied to another account is useless."""
    try:
        owner, _, key = _box().decrypt(row["sealed"].encode()).decode().partition("\n")
    except (InvalidToken, APIError):
        return ""
    return key if owner == f"{row['user_id']}:{row['provider']}" else ""


def _seal(uid: int, provider: str, key: str) -> str:
    return _box().encrypt(f"{uid}:{provider}\n{key}".encode()).decode()


def save(uid: int, provider: str, key: str) -> float:
    """Returns when it was added: with that, remove() finds this key again."""
    key = (key or "").strip()
    if not 8 <= len(key) <= 400 or not key.isascii() or any(c.isspace() for c in key):
        raise APIError("That does not look like an API key.")
    added = time.time()
    db.upsert("llm_keys", "user_id, provider", user_id=uid, provider=provider, sealed=_seal(uid, provider, key), tail=key[-4:], added=added, shared=True)
    return added


def swap(uid: int, provider: str, key: str, test):
    """Save this key if it works. test: () -> (ok, message), asked with the new key in place; if it fails, the key from before is back."""
    before = get(uid, provider)
    added = save(uid, provider, key)
    ok, message = test()
    if not ok:
        save(uid, provider, before) if before else remove(uid, provider, added)
    return ok, message


CUSTOM = "custom"  # a user's own server: its address, key, extra headers and model names, kept together as one sealed JSON text


def save_custom(uid: int, server: dict) -> float:
    """server: {url, key, headers, models}. Sealed like a key, so the headers (which can hold secrets) are as private as one."""
    text = json.dumps(server, separators=(",", ":"))
    if len(text) > 4000:
        raise APIError("That server's settings are too long.")
    added = time.time()
    db.upsert("llm_keys", "user_id, provider", user_id=uid, provider=CUSTOM, sealed=_seal(uid, CUSTOM, text), tail=(server.get("key") or "····")[-4:], added=added, shared=True)
    return added


def custom(uid) -> dict:
    """The saved server, or {} when there is none."""
    try:
        return json.loads(get(uid, CUSTOM) or "{}") if uid else {}
    except ValueError:
        return {}


def remove(uid: int, provider: str, added: float) -> bool:
    """Remove this key, not one saved in its place since. False: it was already gone."""
    with db.connect(shared=True) as con:
        return bool(con.execute("DELETE FROM llm_keys WHERE user_id = ? AND provider = ? AND added = ?", (uid, provider, added)).rowcount)


def get(uid: int, provider: str) -> str:
    rows = db.query("SELECT * FROM llm_keys WHERE user_id = ? AND provider = ?", uid, provider, shared=True)
    return _open(rows[0]) if rows else ""


def saved(uid: int) -> list:
    """[{provider, tail, ok, added}] for the settings page. Never the key itself."""
    rows = db.query("SELECT * FROM llm_keys WHERE user_id = ? ORDER BY added", uid, shared=True)
    return [{"provider": r["provider"], "tail": r["tail"], "ok": bool(_open(r)), "added": r["added"]} for r in rows]


def rekey() -> tuple:
    """(re-encrypted, unreadable). An unreadable row is left alone: its old encryption key may still be put back."""
    done = lost = 0
    for row in db.query("SELECT * FROM llm_keys", shared=True):
        key = _open(row)
        if not key:
            lost += 1
            continue
        db.execute("UPDATE llm_keys SET sealed = ? WHERE user_id = ? AND provider = ?",
                   _seal(row["user_id"], row["provider"], key), row["user_id"], row["provider"], shared=True)
        done += 1
    return done, lost


def main(command: str) -> None:
    from utils.config import Config

    if command == "new":
        print(Fernet.generate_key().decode())
        return
    Config()  # loads .env
    if command == "rekey":
        _box()
        print("re-encrypted {}, unreadable {}".format(*rekey()))
    elif command == "forget-all":
        db.execute("DELETE FROM llm_keys", shared=True)
        print("deleted every saved key")
    else:
        raise SystemExit("usage: python -m api.keys new|rekey|forget-all")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
