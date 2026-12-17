"""Encryption at rest of the synced workspace (docs/SYNC.md § Chiffrement): AES-256-GCM with a key kept OUT of the
database (``BIRD_DATA_KEY``), distinct from the Studio's key.

- ``BIRD_DATA_KEY="k2:<base64url of 32 bytes>,k1:<…>"``: the first key seals, every listed key opens (rotation:
  put the new key first, redeploy, run ``scripts/rekey_workspace.py``, then drop the old one);
- **no fallback**: without a valid key the workspace is off (``Keyring.from_env()`` returns None), never a key derived
  from something else (a lost or changed derivation would make every stored row unreadable without a word);
- the associated data binds a record to its owner, its kind and its id: a row copied into another account, or under
  another conversation id, does not open;
- a record is compact JSON, zlib level 6, then ``b"\\x01" + nonce(12) + ciphertext``. Nothing of its content is ever
  logged: a failure is ``SealError``, the route answers ``500 {"code": "unreadable"}``.

This is encryption by Bird's server, not end-to-end: the server holds the key. What it protects: a dump, a backup or
a leaked database credential alone reveals no title, no message, no setting and no memory note.
"""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import zlib

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = b"\x01"
KINDS = ("conv", "meta", "prefs", "mem", "share", "share_meta", "project", "code", "setting", "case", "eval", "poc",
         "poc_docs", "poc_meta", "engine_session", "engine_call", "engine_file", "incident")
# incident: the short excerpt of a severe usage-policy incident (birds/web/incidents.py, 30 days)
# engine_*: one turn of Bird's engine, its tool calls and their files (birds/engine/store.py, 24 h)
# share*: birds/web/share.py (docs/SHARE.md); code: a code project's repository (birds/web/codegit_store.py);
# setting: the sealed settings of the console (birds/web/vault.py, docs/ADMIN.md); case, eval: a Studio use case and its
# evaluation grades (birds/web/studio/cases_store.py); poc*: a shared trial version (birds/web/studio/poc_share.py)
_KEY_ID = re.compile(r"^[a-z0-9]{1,8}$")
MAX_PLAIN = 16_000_000  # a decompressed record is never larger than this (a zlib bomb stops here)


class SealError(ValueError):
    """The record cannot be opened or sealed here (no key with that id, another owner or id, tampered, too large)."""


class Keyring:
    """The data keys, the active (first) one sealing. Built from ``BIRD_DATA_KEY`` only."""

    def __init__(self, keys: list[tuple[str, bytes]]):
        if not keys:
            raise ValueError("no data key")
        self._keys = dict(keys)
        self.active_id = keys[0][0]

    def __repr__(self) -> str:  # never the key bytes
        return f"Keyring(active={self.active_id!r}, ids={list(self._keys)!r})"

    @classmethod
    def parse(cls, raw: str | None) -> Keyring | None:
        """The keyring of a ``BIRD_DATA_KEY`` value, or None when it is absent or any part of it is invalid."""
        text = (raw or "").strip()
        if not text:
            return None
        keys: list[tuple[str, bytes]] = []
        for part in text.split(","):
            kid, sep, b64text = part.strip().partition(":")
            if not sep or not _KEY_ID.fullmatch(kid) or any(k == kid for k, _ in keys):
                return None
            b64text = b64text.strip().replace("+", "-").replace("/", "_")
            try:
                key = base64.urlsafe_b64decode(b64text + "=" * (-len(b64text) % 4))
            except ValueError:
                return None
            if len(key) != 32:
                return None
            keys.append((kid, key))
        return cls(keys) if keys else None

    @classmethod
    def from_env(cls) -> Keyring | None:
        return cls.parse(os.environ.get("BIRD_DATA_KEY"))

    def key(self, key_id: str) -> bytes:
        try:
            return self._keys[key_id]
        except KeyError:
            raise SealError("unknown key") from None

    def ids(self) -> tuple[str, ...]:
        return tuple(self._keys)


def _aad(uid: str, kind: str, rid: str) -> bytes:
    if kind not in KINDS:
        raise SealError("unknown kind")
    return b"bird-data|v1|" + str(uid).encode() + b"|" + kind.encode() + b"|" + str(rid).encode()


def seal(ring: Keyring, obj, *, uid: str, kind: str, rid: str) -> tuple[str, bytes]:
    """(key id, sealed bytes) of a JSON-able object for this owner, kind and record id."""
    plain = zlib.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)
    nonce = secrets.token_bytes(12)
    box = AESGCM(ring.key(ring.active_id)).encrypt(nonce, plain, _aad(uid, kind, rid))
    return ring.active_id, VERSION + nonce + box


def open_(ring: Keyring, key_id: str, blob: bytes, *, uid: str, kind: str, rid: str):
    """The object sealed by ``seal`` with the same owner, kind and id; ``SealError`` otherwise."""
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < 1 + 12 + 16 or blob[:1] != VERSION:
        raise SealError("not a sealed record")
    try:
        plain = AESGCM(ring.key(key_id)).decrypt(bytes(blob[1:13]), bytes(blob[13:]), _aad(uid, kind, rid))
        z = zlib.decompressobj()
        raw = z.decompress(plain, MAX_PLAIN)
        if z.unconsumed_tail:
            raise SealError("too large")
        return json.loads(raw.decode("utf-8"))
    except SealError:
        raise
    except (InvalidTag, ValueError, zlib.error):
        raise SealError("cannot open this record") from None


def seal_bytes(ring: Keyring, data: bytes, *, uid: str, kind: str, rid: str) -> tuple[str, bytes]:
    """``seal`` for raw bytes (a code project's archive): zlib level 1, then the same box and associated data."""
    nonce = secrets.token_bytes(12)
    box = AESGCM(ring.key(ring.active_id)).encrypt(nonce, zlib.compress(bytes(data), 1), _aad(uid, kind, rid))
    return ring.active_id, VERSION + nonce + box


def open_bytes(ring: Keyring, key_id: str, blob: bytes, *, uid: str, kind: str, rid: str,
               limit: int = MAX_PLAIN) -> bytes:  # fmt: skip
    """The bytes sealed by ``seal_bytes`` with the same owner, kind and id (at most ``limit`` once inflated)."""
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < 1 + 12 + 16 or blob[:1] != VERSION:
        raise SealError("not a sealed record")
    try:
        plain = AESGCM(ring.key(key_id)).decrypt(bytes(blob[1:13]), bytes(blob[13:]), _aad(uid, kind, rid))
        z = zlib.decompressobj()
        raw = z.decompress(plain, limit)
        if z.unconsumed_tail:
            raise SealError("too large")
        return raw
    except SealError:
        raise
    except (InvalidTag, ValueError, zlib.error):
        raise SealError("cannot open this record") from None


def b64(blob: bytes) -> str:
    return base64.b64encode(bytes(blob)).decode("ascii")


def unb64(text: str | None) -> bytes:
    """bytea back from the database: base64 (what the SQL function encodes) or PostgREST's ``\\x`` hex."""
    if not text:
        return b""
    if text.startswith("\\x"):
        return bytes.fromhex(text[2:])
    return base64.b64decode(text)
