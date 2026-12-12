"""Bird Academy: signed tickets, receipts and certificates (pure, no I/O). docs/ACADEMY.md § 6.

Every token is ``base64url(compact JSON payload) + "." + base64url(HMAC-SHA-256(K, payload)[:16])`` with
``K = HMAC-SHA-256(signing_secret, "bird-academy-v1")``: the raw signing secret never signs anything here, and a token
of another part of Bird (``birds.web.tokens``) is never accepted as an Academy token (different key, different shape).
The certificate is a token its holder keeps and chooses to share. Only pass receipts can sync with a Bird account.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
import unicodedata

VERSION = 1
KEY_LABEL = b"bird-academy-v1"
MAX_TOKEN = 4096  # a certificate with a 60-character name, 8 courses and 3 pledges is about 400 characters
TICKET_TTL = 2 * 3600  # a quiz or the exam is answered within two hours of being served
RECEIPT_TTL = 366 * 24 * 3600  # a course receipt counts for a certificate during one year
CLOCK_SKEW = 300
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
NAME_MIN, NAME_MAX = 2, 60
_SPACES = re.compile(r"\s+")


def public_url(base_url, path: str) -> str:
    """Keep printed links tied to the public site even behind a serverless proxy."""
    host = os.getenv("BIRD_CANONICAL_HOST", "").strip().lower()
    if os.getenv("VERCEL_ENV") == "production":
        host = host or "www.askbird.io"
    if re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}", host):
        return "https://" + host + path
    return str(base_url).rstrip("/") + path


class BadToken(ValueError):
    """A token that is not one of ours, altered, of the wrong kind or too old; ``reason`` is a short code."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def derive_key(secret: bytes) -> bytes:
    return hmac.new(secret, KEY_LABEL, hashlib.sha256).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]*", text):
        raise BadToken("format")
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError) as exc:
        raise BadToken("format") from exc


def _body(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def sign(payload: dict, key: bytes) -> str:
    body = _body({**payload, "v": VERSION})
    return _b64(body) + "." + _b64(hmac.new(key, body, hashlib.sha256).digest()[:16])


def verify(
    token: str, key: bytes, *, kind: str | None = None, ttl: int | None = None, now: float | None = None
) -> dict:
    """The payload of a token we signed, of ``kind`` when given, issued less than ``ttl`` seconds ago when given."""
    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN or token.count(".") != 1:
        raise BadToken("format")
    head, tail = token.split(".")
    body, mac = _unb64(head), _unb64(tail)
    if not hmac.compare_digest(mac, hmac.new(key, body, hashlib.sha256).digest()[:16]):
        raise BadToken("signature")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise BadToken("format") from exc
    if not isinstance(payload, dict) or payload.get("v") != VERSION:
        raise BadToken("version")
    if kind is not None and payload.get("k") != kind:
        raise BadToken("kind")
    iat = payload.get("iat")
    if not isinstance(iat, int):
        raise BadToken("format")
    now = time.time() if now is None else now
    if iat > now + CLOCK_SKEW:
        raise BadToken("future")
    if ttl is not None and now - iat > ttl:
        raise BadToken("expired")
    return payload


def valid_quiz_score(payload: dict, size: int, minimum: float) -> bool:
    """Validate a verified course receipt's marks before counting them toward any certificate."""
    score, total = payload.get("s"), payload.get("n")
    return (
        type(score) is int
        and type(total) is int
        and total == size
        and total > 0
        and 0 <= score <= total
        and score / total >= minimum
    )


def short_id(token: str, key: bytes) -> str:
    """« BA-7K2M-Q9XD-4FTP-H3WN »: 80 bits of HMAC(K, "id" + payload) in Crockford base32, four groups of four."""
    head = token.split(".")[0]
    digest = hmac.new(key, b"id" + _unb64(head), hashlib.sha256).digest()[:10]
    bits = int.from_bytes(digest, "big")
    chars = "".join(CROCKFORD[(bits >> (5 * i)) & 31] for i in range(15, -1, -1))
    return "BA-" + "-".join(chars[i : i + 4] for i in range(0, 16, 4))


def normalize_id(text: str) -> str:
    """A short ID as typed or pasted (lower case, spaces, O for 0…) in its canonical form, or ""."""
    raw = re.sub(r"[\s-]", "", str(text or "")).upper().translate(str.maketrans("OIL", "011"))
    if raw.startswith("BA"):
        raw = raw[2:]
    if len(raw) != 16 or any(c not in CROCKFORD for c in raw):
        return ""
    return "BA-" + "-".join(raw[i : i + 4] for i in range(0, 16, 4))


def normalize_name(name: object) -> str:
    """The name printed on a certificate: NFC, inner spaces folded, 2-60 characters; control and bidirectional
    formatting characters refused (a name cannot reorder or hide the text around it). Raises ``ValueError``."""
    if not isinstance(name, str):
        raise ValueError("name")
    text = unicodedata.normalize("NFC", name)
    for ch in text:
        cat = unicodedata.category(ch)
        if ch in "\t\n\r":
            continue
        if cat in ("Cc", "Cf", "Cs", "Co", "Cn") or unicodedata.bidirectional(ch) in (
            "LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"
        ):  # fmt: skip
            raise ValueError("name_chars")
    text = _SPACES.sub(" ", text).strip()
    if not NAME_MIN <= len(text) <= NAME_MAX or not any(ch.isalpha() for ch in text):
        raise ValueError("name_length")
    return text


def revoked_ids(raw: str | None) -> frozenset[str]:
    """``BIRD_ACADEMY_REVOKED``: short IDs separated by commas or spaces (exceptional revocation, nothing stored)."""
    return frozenset(i for i in (normalize_id(x) for x in re.split(r"[,\s]+", raw or "") if x) if i)
