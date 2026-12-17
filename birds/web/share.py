"""« Lien de partage » (docs/SHARE.md): a signed-in person shares a conversation as a read-only SNAPSHOT, mounted by
``server.create_app``.

- **Snapshot.** Taken when the link is made, from the conversation the page sends: the messages written afterwards are
  never in it. The server keeps an ALLOWLIST of what an exchange may carry (``build``): the person's words, Bird's
  answer, its sources, its cards and charts as the tools returned them (stored results: no tool runs again), its
  pictures served by Bird, the energy receipt. Never: an attached file's content (« sent », ``attachments``), an image
  of the person, the steps and their arguments (a run's console too: only the pictures it drew), Bird's reasoning, a
  draft e-mail, a generated file, the personal cards
  (brief, recall, memory notes, project space), the model's name, the alternative versions.
- **Privacy by default.** The person sees the preview the server will store (``POST /api/share/preview``) before the
  link exists; e-mail addresses, phone numbers, IBAN and card numbers are masked by default; the cards made from the
  person's files are out unless ticked. A temporary conversation, a conversation of the secure mode and Bird local's
  own page cannot be shared.
- **Link.** 128 random bits (``secrets.token_urlsafe(16)``); expiry 1 / 7 / 30 days or never; revoked in one click
  (the row is deleted); listed in Réglages. Signed-in people only, rate-limited (per hour here, per day in the database).
- **Public page** ``/s/{id}``: served by Bird under its strict CSP (no third party, no frame), ``noindex``, never
  cached; « Reprendre dans Bird » copies the snapshot into the visitor's own new conversation (``GET /api/s/{id}``).
- **At rest.** The title and the snapshot are sealed by ``workspace.crypto`` (AES-256-GCM, BIRD_DATA_KEY, AAD bound
  to the owner, the kind and the link's id): the database alone reveals no message.

Kill switch: BIRD_SHARE=0 (default) answers ``404 {"code": "share_off"}`` and hides the button; the links stay stored,
their page says « indisponible ».
"""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import hashlib
import hmac
import html
import json
import re
import secrets
from dataclasses import dataclass
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from . import accounts as accounts_mod
from . import assets
from . import share_store as store_mod
from .workspace import crypto

MAX_TURNS = 400
MAX_TEXT = 40_000
MAX_TITLE = 200
MAX_WIDGET_JSON = 400_000
MAX_CHART_JSON = 200_000
MAX_SNAPSHOT_JSON = 2_000_000
MAX_REQUEST = 4_000_000
EXPIRY_DAYS = {"1d": 1, "7d": 7, "30d": 30, "never": None}
DEFAULT_EXPIRY = "7d"
MAX_PER_DAY = 30  # links a person makes per day (database)
MAX_LIVE = 200  # links a person keeps at once
MAX_PER_HOUR = 10  # links a person makes per hour (database, so every instance counts the same)
_ID = re.compile(r"^[A-Za-z0-9_-]{22}$")
_CONV_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_TYPE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
# the cards that belong to the person, never in a shared page: the morning brief (their city, their agenda), the
# personal recall (their past exchanges), the memory's notes and their project space (their count, storage and
# quotas, its button to manage their repositories: project_space.py)
PERSONAL_CARDS = frozenset({"brief", "recall", "memory_notes", "projectspace"})
# the cards made from the person's own files (a spreadsheet, a data file, « Mes comptes » built from their FEC: its
# file name, figures and customers' and suppliers' names): out unless the person ticks them
FILE_CARDS = frozenset({"datacard", "workbook", "ledger"})
# where a card's strings are addresses, never masked (a masked URL would break the card, and it is public data)
_URL_KEYS = frozenset({"url", "href", "src", "osm", "page", "image", "img", "license_url", "licence_url", "link",
                       "source_url", "map", "icon", "logo", "thumb", "id", "type"})  # fmt: skip
_WEB_IMG = re.compile(r"^/(?:api/img\?|static/demo/)")

SHARE_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; font-src 'self'; "
    "connect-src 'self'; frame-src 'none'; manifest-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)


def fail(status: int, code: str, **extra) -> HTTPException:
    return HTTPException(status, {"code": code, "message": code, **extra})


# ---------------------------------------------------------------- personal data in the shared words

_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+")
_IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?(?![A-Za-z0-9])")
_CARD = re.compile(r"(?<![\d])\d{4}(?:[ -]?\d{4}){3}(?![\d])")
_PHONE = re.compile(
    r"(?<![\w+])(?:(?:\+|00)33[ .-]?[1-9]|0[1-9])(?:[ .-]?\d{2}){4}(?![\d,])"  # French
    r"|(?<![\w+])\+[1-9]\d{0,2}(?:[ .-]?\d{1,4}){2,6}(?![\d,])"  # international (E.164: 8 to 15 digits, checked)
)
# a figure, not a phone: what follows a signed number in an answer or a card (a unit, a currency, a count)
_UNIT_AFTER = re.compile(
    r"\s*(?:%|‰|€|\$|£|¥|°|[kMG]?(?:Wh|W|m|g|t)\b|km|kg|ha\b|hab\b|habitants?|personnes?|emplois|euros?|dollars?"
    r"|points?|pts\b|fois\b|ans\b|years?\b|people\b|inhabitants?|jobs\b|times\b|M\b|Md\b|Mds\b|k\b|bn\b)",
    re.I,
)
# a number written with thousands separators (« +2 345 678 », « +12 345 678 901 »): a French figure, never a phone
_THOUSANDS = re.compile(r"^\+\d{1,3}(?: \d{3})+$")
# a card's figure as text (« +2,4 % », « 1 250 000 », « −3,5 € »): never masked (a phone is not written this way)
_FIGURE = re.compile(r"^[+\-−±]?\s?\d{1,3}(?:[  \u202f.]?\d{3})*(?:[.,]\d+)?\s?(?:%|‰|€|\$|£|°C?|pts?)?$")
MASKS = {
    "fr": {"email": "[e-mail masqué]", "phone": "[téléphone masqué]", "iban": "[IBAN masqué]", "card": "[carte masquée]"},
    "en": {"email": "[email hidden]", "phone": "[phone hidden]", "iban": "[IBAN hidden]", "card": "[card hidden]"},
}


def _iban_ok(text: str) -> bool:
    s = re.sub(r"\s", "", text)
    if not 15 <= len(s) <= 34:
        return False
    moved = s[4:] + s[:4]
    try:
        return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1
    except ValueError:
        return False


def _luhn_ok(text: str) -> bool:
    digits = [int(c) for c in text if c.isdigit()]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _phone_ok(m: re.Match, text: str) -> bool:
    """A phone number, not a figure: 8 to 15 digits (E.164), not a number with thousands separators, not followed by
    a unit or a count (« +1 250 000 habitants », « +12 14 16 18 °C », « variation +2 345 678 € » stay as they are)."""
    got = m.group(0)
    if not got.startswith("+"):
        return not _UNIT_AFTER.match(text, m.end())
    digits = sum(c.isdigit() for c in got)
    if not 8 <= digits <= 15 or _THOUSANDS.match(got):
        return False
    return not _UNIT_AFTER.match(text, m.end())


def find_personal(text: str) -> list[tuple[int, int, str]]:
    """(start, end, kind) of the e-mail addresses, IBAN (checksum), card numbers (Luhn) and phone numbers in a text.
    A safety net, not a judge: the person reads the preview and decides."""
    text = str(text or "")
    spans: list[tuple[int, int, str]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= s or a >= e for s, e, _ in spans)

    checks = (("email", _EMAIL, None), ("iban", _IBAN, lambda m, _: _iban_ok(m.group(0))),
              ("card", _CARD, lambda m, _: _luhn_ok(m.group(0))), ("phone", _PHONE, _phone_ok))  # fmt: skip
    for kind, rx, ok in checks:
        for m in rx.finditer(text):
            if (ok is None or ok(m, text)) and free(m.start(), m.end()):
                spans.append((m.start(), m.end(), kind))
    return sorted(spans)


def mask_text(text: str, lang: str, found: dict, mask: bool) -> str:
    spans = find_personal(text)
    for _, _, kind in spans:
        found[kind] = found.get(kind, 0) + 1
    if not mask or not spans:
        return text
    labels = MASKS.get(lang, MASKS["fr"])
    out, at = [], 0
    for a, b, kind in spans:
        out.append(text[at:a])
        out.append(labels[kind])
        at = b
    out.append(text[at:])
    return "".join(out)


def _mask_deep(value, lang: str, found: dict, mask: bool, key: str = ""):
    """Every string of a card or a chart, masked like the words; never an address (a URL field) nor a figure written
    as text (« +2 345 678 », « −3,5 % »): the numbers of a card stay exactly as the tool returned them."""
    if isinstance(value, str):
        if key in _URL_KEYS or _FIGURE.match(value.strip()):
            return value
        return mask_text(value, lang, found, mask)
    if isinstance(value, list):
        return [_mask_deep(v, lang, found, mask, key) for v in value]
    if isinstance(value, dict):
        return {k: _mask_deep(v, lang, found, mask, str(k)) for k, v in value.items()}
    return value


# ---------------------------------------------------------------- Bird's answers, signed when they are made
#
# A shared page says « Réalisé avec Bird »: what it shows as Bird's must be what Bird answered. The chat signs each
# answer as it streams it (``signed_event``: HMAC-SHA256 under a key derived from BIRD_DATA_KEY, never sent): the
# words, the sources, the cards, the charts and the pictures, bound to the question the page sent. ``build``
# keeps only the answers whose signature holds for the question shown above them; any other (edited, invented, made
# before signing existed or by Bird local on another computer) is left out and counted (« unverified »). The energy
# receipt is signed the same way, on its own.

_SIG = re.compile(r"^a1\.([a-z0-9]{1,8})\.([A-Za-z0-9_-]{43})$")


def _canon(value):
    """The JSON value as both sides read it: an integral float is an integer (JavaScript writes 1.0 as 1)."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() and abs(value) < 2**53 else value
    if isinstance(value, (list, tuple)):
        return [_canon(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _canon(v) for k, v in value.items()}
    return str(value)


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _sig_key(ring: crypto.Keyring, kid: str) -> bytes:
    return hmac.new(ring.key(kid), b"bird-answer-sig-v1", hashlib.sha256).digest()


def _signed_bytes(domain: str, obj) -> bytes:
    text = json.dumps(_canon(obj), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return domain.encode() + b"|" + text.encode("utf-8", "surrogatepass")


def _answer_part(ans: dict, question: str) -> dict:
    content = ans.get("content")
    return {"q": hashlib.sha256(str(question or "").encode("utf-8", "surrogatepass")).hexdigest(),
            "c": content if isinstance(content, str) else "", "s": _list(ans.get("sources")),
            "w": _list(ans.get("widgets")), "ch": _list(ans.get("charts")), "wi": _list(ans.get("web_images"))}  # fmt: skip


def _mac(ring: crypto.Keyring, kid: str, data: bytes) -> str:
    return base64.urlsafe_b64encode(hmac.new(_sig_key(ring, kid), data, hashlib.sha256).digest()).decode().rstrip("=")


def sign_answer(ring: crypto.Keyring, ans: dict, question: str) -> str:
    """The signature of an answer event (as the page stores it: ``turn.answer``) for the question the model got."""
    kid = ring.active_id
    return f"a1.{kid}.{_mac(ring, kid, _signed_bytes('answer', _answer_part(ans, question)))}"


def sign_usage(ring: crypto.Keyring, usage: dict) -> str:
    kid = ring.active_id
    return f"a1.{kid}.{_mac(ring, kid, _signed_bytes('usage', _usage(usage) or {}))}"


def _check(ring: crypto.Keyring | None, sig, data_of) -> bool:
    m = _SIG.fullmatch(sig) if isinstance(sig, str) else None
    if ring is None or m is None:
        return False
    try:
        key_id = m.group(1)
        ring.key(key_id)
    except crypto.SealError:
        return False
    return any(hmac.compare_digest(_mac(ring, key_id, data), m.group(2)) for data in data_of())


def answer_signed(ring: crypto.Keyring | None, ans: dict, questions: list[str]) -> bool:
    return _check(ring, ans.get("sig"), lambda: (_signed_bytes("answer", _answer_part(ans, q)) for q in questions))


def usage_signed(ring: crypto.Keyring | None, usage: dict) -> bool:
    return _check(ring, usage.get("sig"), lambda: [_signed_bytes("usage", _usage(usage) or {})])


def signed_event(ring: crypto.Keyring | None, event: dict, question: str) -> dict:
    """The chat's stream (server.py): an « answer » or « usage » event with its signature, others as they are."""
    kind = event.get("type")
    if ring is None or kind not in ("answer", "usage"):
        return event
    try:
        wire = json.loads(json.dumps(event, ensure_ascii=False))  # what the page will read back
        sig = sign_answer(ring, wire, question) if kind == "answer" else sign_usage(ring, wire)
    except (TypeError, ValueError):
        return event
    return {**event, "sig": sig}


def _question_shown(turn: dict, ans: dict, ring) -> bool:
    """The answer is Bird's for this very question: signed for the words the page sent (app.js apiMessages: the
    question as shown, its no-break spaces made plain). The text the server added (a file's note) is never needed."""
    return answer_signed(ring, ans, [str(turn.get("content") or "").replace("\u00a0", " ")])


# ---------------------------------------------------------------- the snapshot (an allowlist)


def _str(value, limit: int) -> str:
    text = value if isinstance(value, str) else ""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value else None


def _scalars(d, limit: int = 1000) -> dict:
    """The string, number and boolean fields of a small object (nested values dropped)."""
    out = {}
    if not isinstance(d, dict):
        return out
    for k, v in list(d.items())[:40]:
        if not isinstance(k, str) or len(k) > 40:
            continue
        if isinstance(v, str):
            out[k] = _str(v, limit)
        elif isinstance(v, bool) or _num(v) is not None:
            out[k] = v
    return out


def _http_url(u) -> bool:
    return isinstance(u, str) and len(u) <= 2000 and u.lower().startswith(("https://", "http://"))


def _json_size(obj) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


@dataclass
class Options:
    lang: Literal["fr", "en"] = "fr"
    mask: bool = True
    files: bool = False


def _usage(u) -> dict | None:
    """The energy receipt: figures only (never the model's name, the endpoint or the machine)."""
    if not isinstance(u, dict):
        return None
    out = {k: _num(u.get(k)) for k in ("energy_wh", "co2_g", "seconds", "prompt_tokens", "completion_tokens")}
    out = {k: v for k, v in out.items() if v is not None}
    if u.get("energy_kind") in ("measured", "estimated"):
        out["energy_kind"] = u["energy_kind"]
    if u.get("tokens_kind") in ("counted", "estimated", "scripted"):
        out["tokens_kind"] = u["tokens_kind"]
    return out or None


def _count(out_of: dict, key: str, n: int = 1) -> None:
    out_of[key] = out_of.get(key, 0) + n


_CELL = (str, int, float, type(None))
_PICTURES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})


def _run_pictures(w: dict, opt: Options, found: dict) -> dict | None:
    """A run on Bird Runner shares only the pictures it drew: its console (the program, what it printed, the files it
    wrote) is a step's detail, never shared like the steps (the page shows the pictures as their own card). None when
    it drew none."""
    pics = [{"name": mask_text(_str(i.get("name"), 120), opt.lang, found, opt.mask), "mime": i["mime"], "data": i["data"]}
            for i in _list(w.get("images"))
            if isinstance(i, dict) and i.get("mime") in _PICTURES and isinstance(i.get("data"), str) and i["data"]]  # fmt: skip
    return {"type": "terminal", "v": 1, "images": pics[:8]} if pics else None


def _chart(c, opt: Options, found: dict, out_of: dict) -> dict | None:
    """A chart as the tool made it, checked (its type, its columns and rows of plain values) and masked like the words;
    one drawn from the person's file stays out unless they tick « mes fichiers » (one from their message's figures is
    in: their message is shared too)."""
    if not isinstance(c, dict):
        return None
    if _json_size(c) > MAX_CHART_JSON:
        _count(out_of, "too_large")
        return None
    if c.get("source") == "file" and not opt.files:
        _count(out_of, "file_cards")
        return None
    cols, rows = c.get("columns"), c.get("rows")
    shaped = isinstance(c.get("type"), str) and _TYPE.fullmatch(c["type"]) and (
        (cols is None and rows is None)
        or (isinstance(cols, list) and 1 <= len(cols) <= 60 and all(isinstance(x, _CELL) for x in cols)
            and isinstance(rows, list) and len(rows) <= 10_000
            and all(isinstance(r, list) and len(r) <= len(cols) and all(isinstance(v, _CELL) for v in r) for r in rows))
    )  # fmt: skip
    ds = c.get("data_source")
    if ds is not None and not (isinstance(ds, dict) and (ds.get("url") is None or _http_url(ds.get("url")))):
        shaped = False
    if not shaped:
        _count(out_of, "invalid")
        return None
    return _mask_deep(c, opt.lang, found, opt.mask)


def _assistant(turn: dict, opt: Options, found: dict, out_of: dict, ring=None) -> dict | None:
    ans = turn.get("answer")
    content = mask_text(_str(ans.get("content"), MAX_TEXT), opt.lang, found, opt.mask)
    answer: dict = {"content": content}
    sources = []
    for s in ans.get("sources") or []:
        if isinstance(s, dict) and _http_url(s.get("url")) and _num(s.get("n")) is not None:
            sources.append(_scalars(s, 600))
    if sources:
        answer["sources"] = sources[:60]
    widgets = []
    for w in ans.get("widgets") or []:
        if not isinstance(w, dict) or not isinstance(w.get("type"), str) or not _TYPE.fullmatch(w["type"]):
            continue
        if w["type"] in PERSONAL_CARDS:
            out_of["personal_cards"] = out_of.get("personal_cards", 0) + 1
            continue
        if w["type"] in FILE_CARDS and not opt.files:
            out_of["file_cards"] = out_of.get("file_cards", 0) + 1
            continue
        if w["type"] == "pagecheck":
            # Text masking cannot redact a private page captured in the sandbox.
            w = {k: v for k, v in w.items() if k != "previews"}
        if w["type"] == "terminal" and not (w := _run_pictures(w, opt, found)):
            continue
        if _json_size(w) > MAX_WIDGET_JSON:
            out_of["too_large"] = out_of.get("too_large", 0) + 1
            continue
        widgets.append(w if w["type"] == "terminal" else _mask_deep(w, opt.lang, found, opt.mask))
    if widgets:
        answer["widgets"] = widgets[:12]
    charts = [c for c in (_chart(c, opt, found, out_of) for c in _list(ans.get("charts"))) if c]
    if charts:
        answer["charts"] = charts[:3]
    images = []
    for img in ans.get("web_images") or []:
        if isinstance(img, dict) and isinstance(img.get("src"), str) and _WEB_IMG.match(img["src"]):
            clean = _scalars(img, 600)
            if clean.get("page") and not _http_url(clean["page"]):
                clean.pop("page")
            images.append(clean)
    if images:
        answer["web_images"] = images[:4]
    for key, what in (("canvas", "canvas"), ("draft_email", "drafts")):
        if ans.get(key):
            out_of[what] = out_of.get(what, 0) + 1
    files = [f for f in (turn.get("files") or []) if f]
    if files:
        out_of["files"] = out_of.get("files", 0) + len(files)
    out = {"role": "assistant", "id": _str(turn.get("id"), 80) or secrets.token_hex(4), "answer": answer}
    raw_usage = turn.get("usage")
    usage = _usage(raw_usage) if isinstance(raw_usage, dict) and usage_signed(ring, raw_usage) else None
    if usage:
        out["usage"] = usage
    return out


def _user(turn: dict, opt: Options, found: dict, out_of: dict) -> dict | None:
    if turn.get("hidden"):
        return None
    out = {"role": "user", "id": _str(turn.get("id"), 80) or secrets.token_hex(4),
           "content": mask_text(_str(turn.get("content"), MAX_TEXT), opt.lang, found, opt.mask)}  # fmt: skip
    att = [a for a in (turn.get("attachments") or []) if a]
    img = [i for i in (turn.get("images") or []) if i]
    if att:
        out_of["attachments"] = out_of.get("attachments", 0) + len(att)
        out["att"] = len(att)
        if opt.files:  # the names only, never the content
            names = [a.get("name") if isinstance(a, dict) else a for a in att]
            out["att_names"] = [mask_text(_str(n, 120), opt.lang, found, opt.mask) for n in names if isinstance(n, str)][:10]
    if img:
        out_of["images"] = out_of.get("images", 0) + len(img)
        out["img"] = len(img)
    return out


def refused(conv: dict) -> str | None:
    """Why this conversation can never be shared, or None (Bird local's own page is refused by ``ShareConfig``)."""
    if conv.get("temp"):
        return "temporary"
    return None


def build(conv: dict, opt: Options, ring: crypto.Keyring | None = None) -> tuple[dict, dict]:
    """(snapshot, report). The report says what went out of the snapshot and which personal data was found.

    Only the answers Bird signed for the question shown above them are in (``_question_shown``); a question goes in
    with its first answer, never alone. A conversation longer than MAX_TURNS keeps its latest exchanges."""
    found: dict = {}
    out_of: dict = {}
    raw = [t for t in (conv.get("turns") or []) if isinstance(t, dict) and t.get("role") in ("user", "assistant")]
    if len(raw) > MAX_TURNS:
        cut = len(raw) - MAX_TURNS
        while cut < len(raw) and raw[cut].get("role") != "user":
            cut += 1
        _count(out_of, "earlier", sum(1 for t in raw[:cut] if t.get("role") == "user" and not t.get("hidden")))
        raw = raw[cut:]
    turns: list[dict] = []
    question: dict | None = None  # the user turn the next answers belong to
    asked = False  # that question is in the snapshot already
    answered = False
    for t in raw:
        if t.get("role") == "user":
            if question is not None and not answered and not question.get("hidden"):
                _count(out_of, "unanswered")
            question, asked, answered = t, False, False
            continue
        ans = t.get("answer")
        if not isinstance(ans, dict):
            continue  # still running, or stopped before a word: nothing to show
        answered = True
        if question is None or not _question_shown(question, ans, ring):
            _count(out_of, "unverified")
            continue
        if not asked:
            asked = True
            got = _user(question, opt, found, out_of)
            if got:
                turns.append(got)
        turns.append(_assistant(t, opt, found, out_of, ring))
    if question is not None and not answered and not question.get("hidden"):
        _count(out_of, "unanswered")
    title = mask_text(_str(conv.get("title"), MAX_TITLE).strip(), opt.lang, found, opt.mask)
    snap = {"v": 2, "verified": True, "title": title, "lang": opt.lang, "turns": turns}
    report = {"messages": sum(1 for t in turns if t["role"] == "user"),
              "answers": sum(1 for t in turns if t["role"] == "assistant"),
              "cards": sum(len(t.get("answer", {}).get("widgets", [])) for t in turns),
              "charts": sum(len(t.get("answer", {}).get("charts", [])) for t in turns),
              "excluded": out_of, "found": found, "masked": opt.mask}  # fmt: skip
    return snap, report


# ---------------------------------------------------------------- request bodies


class ConvIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    title: str = Field(default="", max_length=2000)
    turns: list = Field(default_factory=list, max_length=MAX_TURNS * 2)  # the page sends its latest turns at most
    temp: bool = False


class ShareBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    conv: ConvIn
    expires: Literal["1d", "7d", "30d", "never"] = DEFAULT_EXPIRY
    mask: bool = True
    files: bool = False
    lang: Literal["fr", "en"] = "fr"


class RevokeAllBody(BaseModel):
    confirm: bool = False


class ForgetBody(BaseModel):
    """The conversations the person just deleted: their links go too."""

    conv_ids: list[str] = Field(default_factory=list, max_length=500)


class KillBody(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{22}$")
    confirm: bool = False


# ---------------------------------------------------------------- configuration


@dataclass
class ShareConfig:
    ring: crypto.Keyring | None
    store: store_mod.Shares | None
    mode: str = "0"
    admin_emails: frozenset = frozenset()
    enabled: bool = False  # accounts on
    origin: str | None = None  # BIRD_SHARE_ORIGIN: the public address the links are written with

    def deploy(self, app=None) -> bool:
        if app is not None and getattr(app.state, "bird_local", None) is not None:
            return False  # Bird local's own page, the secure mode: nothing leaves this computer
        return self.enabled and self.ring is not None and self.store is not None and self.mode != "0"

    def offered(self, member, app=None) -> bool:
        if not self.deploy(app) or member is None:
            return False
        return self.mode == "1" or (self.mode == "owner" and member.email.lower() in self.admin_emails)


def config_from(s, *, store=None, ring=None, enabled=True) -> ShareConfig:
    return ShareConfig(
        ring=ring if ring is not None else crypto.Keyring.from_env(),
        store=store if store is not None else store_mod.from_settings(s),
        mode=getattr(s, "share_mode", "0"),
        admin_emails=frozenset(e.lower() for e in (s.admin_emails or ())),
        enabled=enabled,
        origin=getattr(s, "share_origin", None),
    )


_HOST = re.compile(r"^[A-Za-z0-9.-]{1,253}(?::\d{1,5})?$")


def public_origin(request: Request, configured: str | None = None) -> str:
    """Where a link points: the configured public origin, or the address the person reached, the scheme and host the
    TLS proxy forwarded (``X-Forwarded-Proto``, ``X-Forwarded-Host``) as accounts.py and sso.py read them."""
    if configured:
        return configured.rstrip("/")
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    scheme = "https" if request.url.scheme == "https" or proto == "https" else (proto or request.url.scheme)
    if scheme not in ("http", "https"):
        scheme = "https"
    host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    if not _HOST.fullmatch(host):
        host = request.headers.get("host") or request.url.netloc
    if not _HOST.fullmatch(host):
        host = request.url.netloc
    return f"{scheme}://{host}"


# ---------------------------------------------------------------- the public page

PAGE_TEXT = {
    "fr": {
        "shared": "Conversation partagée", "snapshot": "Instantané du {date}", "later": "les messages suivants ne sont "
        "pas inclus", "resume": "Reprendre dans Bird", "try": "Essayer Bird", "made": "Réalisé avec Bird, conçu en "
        "France", "brand": "Rapprocher les besoins de l'énergie disponible", "gone.title": "Ce lien n'est plus "
        "disponible", "gone.text": "La personne qui l'a partagé l'a retiré, ou il a expiré.", "off.text": "Le partage "
        "est momentanément indisponible.", "noscript": "Cette page a besoin de JavaScript pour afficher la "
        "conversation (quelques petits fichiers servis par Bird, aucun tiers).", "expires": "expire le {date}",
        "readonly": "Lecture seule", "busy.title": "Beaucoup de visites d'un coup", "busy.text": "Réessayez dans "
        "une minute : la conversation est toujours là.", "proof": "Réponses de Bird authentifiées par sa signature · "
        "questions écrites par la personne qui a partagé", "report": "Signaler ce contenu",
    },
    "en": {
        "shared": "Shared conversation", "snapshot": "Snapshot of {date}", "later": "later messages are not included",
        "resume": "Continue in Bird", "try": "Try Bird", "made": "Made with Bird, designed in France",
        "brand": "Bringing needs closer to available energy", "gone.title": "This link is no longer available",
        "gone.text": "The person who shared it removed it, or it expired.", "off.text": "Sharing is unavailable for "
        "now.", "noscript": "This page needs JavaScript to show the conversation (a few small files served by Bird, "
        "no third party).", "expires": "expires on {date}", "readonly": "Read only",
        "busy.title": "Many visits at once", "busy.text": "Try again in a minute: the conversation is still here.",
        "proof": "Bird's answers authenticated by its signature · questions written by the person who shared",
        "report": "Report this content",
    },
}  # fmt: skip

MARK = ('<svg class="sh-mark" viewBox="0 0 64 56" aria-hidden="true" focusable="false"><path d="M5 49C15 45.5 26 40.5 '
        '36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 '
        '49.5 5 49z"/><path d="M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 '
        '11.3z"/><path d="M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z"/></svg>')
# the widgets' own sheets (lazy.js loads them in the chat): the page links them at once
CARD_SHEETS = ("finance.css", "plot.css", "draw.css", "diagram.css", "qr.css", "route.css", "identifier.css", "water.css", "brief.css",
               "ledger.css", "air.css", "risks.css", "dpe.css", "medicine.css", "fuel.css", "schools.css",
               "terminal.css")  # the pictures a run on Bird Runner drew (its console stays out of the page)


def _date(iso: str | None, lang: str) -> str:
    if not iso:
        return ""
    try:
        d = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return ""
    months = {"fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                     "novembre", "décembre"],
              "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                     "November", "December"]}  # fmt: skip
    m = months[lang][d.month - 1]
    return f"{d.day} {m} {d.year}" if lang == "fr" else f"{m} {d.day}, {d.year}"


def _head(lang: str, title: str, ver: str) -> str:
    b = f"/static/v/{ver}/"
    sheets = "".join(f'<link rel="stylesheet" href="{b}{n}" />' for n in (assets.BUNDLE, *CARD_SHEETS, "share.css"))
    return (
        f'<!doctype html><html lang="{lang}" class="sh-html"><head><meta charset="utf-8" />'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />'
        '<meta name="color-scheme" content="light dark" /><meta name="robots" content="noindex, nofollow, noarchive" />'
        '<meta name="referrer" content="no-referrer" />'
        f"<title>{html.escape(title)} · Bird</title>"
        f'<meta property="og:title" content="{html.escape(title)}" /><meta property="og:site_name" content="Bird" />'
        f'<link rel="icon" href="{b}brand/favicon.svg" type="image/svg+xml" />{sheets}'
        f'<script src="{b}theme.js"></script>'
    )


def page_html(row: dict | None, snap: dict | None, lang: str, code: str = "") -> str:
    """The public page: the shell drawn here (header, title, the snapshot's date, the footer), the exchanges drawn by
    share-page.js from the snapshot embedded as JSON (never executed: ``type="application/json"``, ``<`` escaped)."""
    tx = PAGE_TEXT[lang]
    ver = assets.version()
    b = f"/static/v/{ver}/"
    top = (f'<header class="sh-top"><a class="sh-brand" href="/" aria-label="Bird">{MARK}<span>Bird</span></a>'
           f'<a class="btn btn-primary sh-try" href="/">{html.escape(tx["try"])}</a></header>')  # fmt: skip
    if snap is None:
        busy = code == "rate_limited"
        heading = tx["busy.title"] if busy else tx["gone.title"]
        text = tx["busy.text"] if busy else tx["off.text"] if code == "share_off" else tx["gone.text"]
        return (_head(lang, heading, ver) + '</head><body class="sh-page sh-gone">' + top +
                f'<main class="sh-main sh-gone-main"><div class="sh-gone-card">{MARK}<h1>{html.escape(heading)}'
                f'</h1><p>{html.escape(text)}</p><a class="btn btn-primary" href="/">{html.escape(tx["try"])}</a>'
                f'</div></main></body></html>')  # fmt: skip
    title = snap.get("title") or tx["shared"]
    data = json.dumps({"id": row["id"], "snap": snap, "created": row.get("created"), "ui": lang},
                      ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e")
    data = data.replace("&", "\\u0026")
    when = tx["snapshot"].format(date=_date(row.get("created"), lang))
    expires = f' · {html.escape(tx["expires"].format(date=_date(row["expires"], lang)))}' if row.get("expires") else ""
    snap_lang = snap.get("lang") if snap.get("lang") in ("fr", "en") else lang
    return (
        _head(lang, title, ver)
        + f'<script type="module" src="{b}share-page.js"></script></head>'
        f'<body class="sh-page">{top}<main class="sh-main" id="sh-main">'
        f'<div class="sh-head"><p class="sh-eyebrow"><span class="sh-pill">{html.escape(tx["readonly"])}</span>'
        f'{html.escape(tx["shared"])}</p><h1 class="sh-title" lang="{snap_lang}">{html.escape(title)}</h1>'
        f'<p class="sh-when">{html.escape(when)} · {html.escape(tx["later"])}{expires}</p></div>'
        f'<div id="sh-thread" class="sh-thread" lang="{snap_lang}" aria-busy="true"></div>'
        f'<noscript><p class="sh-noscript">{html.escape(tx["noscript"])}</p></noscript>'
        f'<div class="sh-cta"><a id="sh-resume" class="btn btn-primary sh-resume" href="/?partage={row["id"]}">'
        f'{html.escape(tx["resume"])}</a></div>'
        f'<footer class="sh-foot"><p class="sh-made">{MARK}<span>{html.escape(tx["made"])}</span></p>'
        f'<p class="sh-brandline">{html.escape(tx["brand"])}</p><p id="sh-energy" class="sh-energy" hidden></p>'
        f'<p class="sh-proof">{html.escape(tx["proof"])}</p><p class="sh-report-line"><button id="sh-report" '
        f'class="link sh-report" type="button">{html.escape(tx["report"])}</button></p></footer>'
        f'</main><script type="application/json" id="sh-data">{data}</script></body></html>'
    )  # fmt: skip


# ---------------------------------------------------------------- the routes


def register(app, cfg: ShareConfig, *, same_origin, client_ip) -> ShareConfig:
    app.state.share = cfg
    # in this process; the hourly and daily caps on making links are the database's (every instance counts the same)
    windows = {"make": accounts_mod.Window(MAX_PER_HOUR, 3600), "preview": accounts_mod.Window(60, 3600),
               "own": accounts_mod.Window(60, 60), "view": accounts_mod.Window(120, 60),
               "report": accounts_mod.Window(5, 3600)}  # fmt: skip

    async def call(op: str, uid: str | None, args: dict) -> dict:
        try:
            return await asyncio.to_thread(cfg.store.call, op, uid, args)
        except store_mod.ShareError as e:
            raise fail(404 if e.code == "not_found" else 502, "not_found" if e.code == "not_found" else "store_error") from None
        except Exception:  # noqa: BLE001 - network or database: never the details to the browser
            raise fail(502, "store_unreachable") from None

    def gate(request: Request, kind: str, *, offered: bool = True):
        same_origin(request)
        member = accounts_mod.require_user(request)
        if not (cfg.offered(member, app) if offered else cfg.deploy(app)):
            raise fail(404, "share_off")
        if not windows[kind].allow(member.id):
            raise fail(429, "rate_limited")
        return member

    async def body_of(request: Request) -> ShareBody:
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            raise fail(400, "invalid_request") from None
        if declared > MAX_REQUEST:
            raise fail(413, "too_large")
        raw = await request.body()
        if len(raw) > MAX_REQUEST:
            raise fail(413, "too_large")
        try:
            body = ShareBody.model_validate_json(raw)
        except ValueError:
            raise fail(422, "invalid_request") from None
        why = refused(body.conv.model_dump())
        if why:
            raise fail(422, "not_shareable", reason=why)
        if not body.conv.turns:
            raise fail(422, "empty")
        return body

    def snapshot(body: ShareBody) -> tuple[dict, dict]:
        snap, report = build(body.conv.model_dump(), Options(lang=body.lang, mask=body.mask, files=body.files),
                             cfg.ring)  # fmt: skip
        if not snap["turns"] or not report["answers"]:
            raise fail(422, "unverified" if report["excluded"].get("unverified") else "empty")
        if _json_size(snap) > MAX_SNAPSHOT_JSON:
            raise fail(413, "too_large")
        return snap, report

    def link(request: Request, sid: str) -> str:
        return public_origin(request, cfg.origin) + f"/s/{sid}"

    @app.get("/api/share/state", include_in_schema=False)
    def share_state(request: Request) -> dict:
        member = accounts_mod.current_user(request)
        return {"available": cfg.offered(member, app), "expiry": list(EXPIRY_DAYS), "default": DEFAULT_EXPIRY}

    @app.post("/api/share/preview", include_in_schema=False)
    async def share_preview(request: Request) -> dict:
        gate(request, "preview")
        body = await body_of(request)
        snap, report = snapshot(body)
        return {"snapshot": snap, "report": report}

    @app.post("/api/share", include_in_schema=False)
    async def share_make(request: Request) -> dict:
        member = gate(request, "make")
        body = await body_of(request)
        snap, report = snapshot(body)
        sid = secrets.token_urlsafe(16)
        days = EXPIRY_DAYS[body.expires]
        expires = (dt.datetime.now(dt.UTC) + dt.timedelta(days=days)).isoformat() if days else None
        kid, blob = crypto.seal(cfg.ring, snap, uid=member.id, kind="share", rid=sid)
        _, meta = crypto.seal(cfg.ring, {"title": snap["title"]}, uid=member.id, kind="share_meta", rid=sid)
        got = await call("create", member.id, {
            "id": sid, "conv_id": body.conv.id, "expires": expires, "n": len(snap["turns"]), "key_id": kid,
            "meta": crypto.b64(meta), "body": crypto.b64(blob), "max_day": MAX_PER_DAY, "max_live": MAX_LIVE,
            "max_hour": MAX_PER_HOUR,
        })  # fmt: skip
        if not got.get("ok"):
            raise fail(429, got.get("code") or "limit_day")
        # one line, never a title or a word of the conversation
        print(json.dumps({"event": "share_made", "n": len(snap["turns"]), "expires": body.expires,
                          "masked": sum(report["found"].values()) if body.mask else 0}), flush=True)  # fmt: skip
        return {"id": sid, "url": link(request, sid), "created": got.get("created"), "expires": got.get("expires"),
                "report": report}  # fmt: skip

    @app.get("/api/share", include_in_schema=False)
    async def share_list(request: Request) -> dict:
        member = gate(request, "own")
        got = await call("list", member.id, {})
        items = []
        for row in got.get("items") or []:
            try:
                meta = crypto.open_(cfg.ring, row["key_id"], crypto.unb64(row["meta"]), uid=member.id,
                                    kind="share_meta", rid=row["id"])  # fmt: skip
            except crypto.SealError:
                meta = {"title": ""}
            items.append({"id": row["id"], "url": link(request, row["id"]), "conv_id": row.get("conv_id"),
                          "title": str(meta.get("title") or "")[:MAX_TITLE], "created": row.get("created"),
                          "expires": row.get("expires"), "views": int(row.get("views") or 0),
                          "n": int(row.get("n") or 0)})  # fmt: skip
        return {"items": items}

    @app.delete("/api/share/{sid}", include_in_schema=False)
    async def share_revoke(sid: str, request: Request) -> dict:
        member = gate(request, "own")
        if not _ID.fullmatch(sid):
            raise fail(404, "not_found")
        got = await call("revoke", member.id, {"id": sid})
        if not got.get("ok"):
            raise fail(404, "not_found")
        print(json.dumps({"event": "share_revoked"}), flush=True)
        return {"ok": True}

    @app.post("/api/share/revoke-all", include_in_schema=False)
    async def share_revoke_all(body: RevokeAllBody, request: Request) -> dict:
        member = gate(request, "own")
        if not body.confirm:
            raise fail(400, "confirm")
        got = await call("revoke_all", member.id, {})
        return {"ok": True, "revoked": int(got.get("revoked") or 0)}

    @app.post("/api/share/forget", include_in_schema=False)
    async def share_forget(body: ForgetBody, request: Request) -> dict:
        """A conversation deleted on the page (or all of them): its public links go too, at once."""
        member = gate(request, "own", offered=False)
        ids = sorted({c for c in body.conv_ids if _CONV_ID.fullmatch(c)})
        if not ids:
            return {"ok": True, "revoked": 0}
        got = await call("revoke_conv", member.id, {"conv_ids": ids})
        if got.get("revoked"):
            print(json.dumps({"event": "share_forgotten", "n": int(got.get("revoked") or 0)}), flush=True)
        return {"ok": True, "revoked": int(got.get("revoked") or 0)}

    @app.post("/api/share/admin/kill", include_in_schema=False)
    async def share_kill(body: KillBody, request: Request) -> dict:
        """The owner removes any link (a report, an abuse): Bird's admin addresses only."""
        same_origin(request)
        member = accounts_mod.require_user(request)
        if not cfg.deploy(app) or member.email.lower() not in cfg.admin_emails:
            raise fail(404, "not_found")
        if not body.confirm:
            raise fail(400, "confirm")
        got = await call("kill", None, {"id": body.id})
        print(json.dumps({"event": "share_killed", "ok": bool(got.get("ok"))}), flush=True)
        if not got.get("ok"):
            raise fail(404, "not_found")
        return {"ok": True}

    @app.post("/api/s/{sid}/report", include_in_schema=False)
    async def share_report(sid: str, request: Request) -> dict:
        """« Signaler ce contenu »: one line in the server's log (the link's id, for the owner's kill), never the
        reader's address; a few per address and hour."""
        same_origin(request)
        if not windows["report"].allow(client_ip(request)):
            raise fail(429, "rate_limited")
        if not cfg.deploy(app) or not _ID.fullmatch(sid):
            raise fail(404, "not_found")
        print(json.dumps({"event": "share_reported", "id": sid}), flush=True)
        return {"ok": True}

    async def opened(request: Request, sid: str, count: bool) -> tuple[dict | None, dict | None, str]:
        """(row, snapshot, code): the link's stored snapshot, opened; or (None, None, why)."""
        if not windows["view"].allow(client_ip(request)):
            return None, None, "rate_limited"
        if not cfg.deploy(app):
            return None, None, "share_off"
        if not _ID.fullmatch(sid):
            return None, None, "not_found"
        got = await call("get", None, {"id": sid, "count": count})
        if not got.get("ok"):
            return None, None, got.get("code") or "not_found"
        try:
            snap = crypto.open_(cfg.ring, got["key_id"], crypto.unb64(got["body"]), uid=str(got["owner"]),
                                kind="share", rid=sid)  # fmt: skip
        except crypto.SealError:
            print(json.dumps({"event": "share", "error": "unreadable"}), flush=True)
            return None, None, "not_found"
        return got, snap, ""

    @app.get("/api/s/{sid}", include_in_schema=False)
    async def share_public_json(sid: str, request: Request) -> dict:
        """« Reprendre dans Bird »: the snapshot, for the visitor's own new conversation (not counted as a view)."""
        same_origin(request)
        row, snap, code = await opened(request, sid, count=False)
        if snap is None:
            raise fail(429 if code == "rate_limited" else 404, code)
        return {"id": sid, "created": row.get("created"), "snapshot": snap}

    @app.api_route("/s/{sid}", methods=["GET", "HEAD"], include_in_schema=False)
    async def share_page(sid: str, request: Request) -> HTMLResponse:
        lang = assets.page_lang(request.headers.get("accept-language"))
        row, snap, code = await opened(request, sid, count=request.method == "GET")
        headers = {"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow, noarchive",
                   "Vary": "Accept-Language"}  # fmt: skip
        status = 200 if snap else 429 if code == "rate_limited" else 404
        if status == 429:
            headers["Retry-After"] = "60"
        return HTMLResponse(page_html(row, snap, lang, code), status_code=status, headers=headers)

    return cfg
