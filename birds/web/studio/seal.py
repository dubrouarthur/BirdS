"""Secrets of Bird AI Studio (an MCP server's bearer token or header value): sealed with AES-256-GCM.

Why AES-GCM with a server key rather than Supabase Vault (docs/STUDIO.md, « Secrets »):

- one mechanism for both storages: with an account the sealed value sits in ``studio.mcp_servers``; without one
  (local mode) the browser keeps the **sealed** value only, never the token, and hands it back with each run;
- the key lives outside the database (``BIRD_STUDIO_KEY``): a dump or a backup of the database alone opens nothing,
  and a leaked publishable key reads nothing either (the schema is private);
- the associated data binds a sealed value to its owner and to the exact server URL: a sealed token copied into
  another account, or pointed at another server, does not open (no token replay to an attacker's server).

The plaintext exists only in the server's memory during a connection; it is never logged, never echoed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "bsk1."  # Bird Studio Key, version 1
MAX_SECRET = 12_000  # a token typed by the person (4 096 at most), or an OAuth bundle (access + refresh tokens)


class SealError(ValueError):
    """The value cannot be opened here (other key, other owner, other server, or tampered)."""


def studio_key(env_key: str | None, signing_secret: bytes) -> bytes:
    """``BIRD_STUDIO_KEY`` (32 bytes in base64 or hex) when set; otherwise derived from the signing secret (a
    restart with an ephemeral signing secret then makes earlier sealed tokens unreadable: they must be typed again)."""
    raw = (env_key or "").strip()
    if raw:
        candidates = []
        try:
            candidates.append(bytes.fromhex(raw))
        except ValueError:
            pass
        try:
            candidates.append(base64.urlsafe_b64decode(raw.replace("+", "-").replace("/", "_") + "=" * (-len(raw) % 4)))
        except ValueError:
            pass
        for key in candidates:
            if len(key) == 32:
                return key
        return hashlib.sha256(b"bird-studio-key:" + raw.encode("utf-8")).digest()  # a passphrase: stretched once
    return hmac.new(signing_secret, b"bird-studio:aes-gcm-key:v1", hashlib.sha256).digest()


def key_from_env(signing_secret: bytes) -> bytes:
    return studio_key(os.environ.get("BIRD_STUDIO_KEY"), signing_secret)


def _aad(owner: str, url: str) -> bytes:
    return f"bird-studio|v1|{owner}|{url}".encode()


def seal(key: bytes, secret: str, *, owner: str, url: str) -> str:
    if not isinstance(secret, str) or not secret or len(secret) > MAX_SECRET:
        raise SealError("empty or too long secret")
    nonce = secrets.token_bytes(12)
    box = AESGCM(key).encrypt(nonce, secret.encode("utf-8"), _aad(owner, url))
    return PREFIX + base64.urlsafe_b64encode(nonce + box).decode("ascii").rstrip("=")


def open_sealed(key: bytes, sealed: str, *, owner: str, url: str) -> str:
    if not isinstance(sealed, str) or not sealed.startswith(PREFIX) or len(sealed) > 2 * MAX_SECRET:
        raise SealError("not a sealed value")
    body = sealed[len(PREFIX) :]
    try:
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        return AESGCM(key).decrypt(raw[:12], raw[12:], _aad(owner, url)).decode("utf-8")
    except (ValueError, InvalidTag) as e:
        raise SealError("cannot open this sealed value") from e


def looks_sealed(value: object) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)
