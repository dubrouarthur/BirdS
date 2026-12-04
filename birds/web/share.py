"""« Lien de partage » (docs/SHARE.md): a signed-in person shares a conversation as a read-only SNAPSHOT, mounted by
``server.create_app``.

- **Snapshot.** Taken when the link is made, from the conversation the page sends: the messages written afterwards are
  never in it. The server keeps an ALLOWLIST of what an exchange may carry (``build``): the person's words, Bird's
  answer, its sources, its cards and charts as the tools returned them (stored results: no tool runs again), its
  pictures served by Bird, the energy receipt. Never: an attached file's content (« sent », ``attachments``), an image
  of the person, the steps and their arguments, Bird's reasoning, a draft e-mail, a generated file, the personal cards
  (brief, recall, memory notes), the model's name, the alternative versions.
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
import datetime as dt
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
_ID = re.compile(r"^[A-Za-z0-9_-]{22}$")
_CONV_ID = re.compile(r"^[\w-]{1,80}$", re.A)
_TYPE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
# the cards that belong to the person, never in a shared page: the morning brief (their city, their agenda), the
# personal recall (their past exchanges) and the memory's notes
PERSONAL_CARDS = frozenset({"brief", "recall", "memory_notes"})
# the cards made from the person's own files (a spreadsheet, a data file): out unless the person ticks them
FILE_CARDS = frozenset({"datacard", "workbook"})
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
    r"(?<![\w+])(?:(?:\+|00)33[ .-]?[1-9]|0[1-9])(?:[ .-]?\d{2}){4}(?!\d)"  # French
    r"|(?<![\w+])\+\d{1,3}(?:[ .-]?\d{2,4}){2,5}(?!\d)"  # international
)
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


def find_personal(text: str) -> list[tuple[int, int, str]]:
    """(start, end, kind) of the e-mail addresses, IBAN (checksum), card numbers (Luhn) and phone numbers in a text.
    A safety net, not a judge: the person reads the preview and decides."""
    text = str(text or "")
    spans: list[tuple[int, int, str]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= s or a >= e for s, e, _ in spans)

    for kind, rx, ok in (("email", _EMAIL, None), ("iban", _IBAN, _iban_ok), ("card", _CARD, _luhn_ok),
                         ("phone", _PHONE, None)):  # fmt: skip
        for m in rx.finditer(text):
            if (ok is None or ok(m.group(0))) and free(m.start(), m.end()):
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
    if isinstance(value, str):
        return value if key in _URL_KEYS else mask_text(value, lang, found, mask)
    if isinstance(value, list):
        return [_mask_deep(v, lang, found, mask, key) for v in value]
    if isinstance(value, dict):
        return {k: _mask_deep(v, lang, found, mask, str(k)) for k, v in value.items()}
    return value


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


def _assistant(turn: dict, opt: Options, found: dict, out_of: dict) -> dict | None:
    ans = turn.get("answer")
    if not isinstance(ans, dict):
        out_of["unanswered"] = out_of.get("unanswered", 0) + 1
        return None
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
        if _json_size(w) > MAX_WIDGET_JSON:
            out_of["too_large"] = out_of.get("too_large", 0) + 1
            continue
        widgets.append(_mask_deep(w, opt.lang, found, opt.mask))
    if widgets:
        answer["widgets"] = widgets[:12]
    charts = [c for c in (ans.get("charts") or []) if isinstance(c, dict) and _json_size(c) <= MAX_CHART_JSON]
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
    usage = _usage(turn.get("usage"))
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
    """Why this conversation can never be shared, or None."""
    if conv.get("temp"):
        return "temporary"
    if conv.get("secure") or any(isinstance(t, dict) and t.get("secure") for t in conv.get("turns") or []):
        return "secure"
    return None


def build(conv: dict, opt: Options) -> tuple[dict, dict]:
    """(snapshot, report). The report says what went out of the snapshot and which personal data was found."""
    found: dict = {}
    out_of: dict = {}
    turns = []
    for t in (conv.get("turns") or [])[: MAX_TURNS + 1]:
        if not isinstance(t, dict):
            continue
        if t.get("role") == "user":
            got = _user(t, opt, found, out_of)
        elif t.get("role") == "assistant":
            got = _assistant(t, opt, found, out_of)
        else:
            got = None
        if got:
            turns.append(got)
    title = mask_text(_str(conv.get("title"), MAX_TITLE).strip(), opt.lang, found, opt.mask)
    snap = {"v": 1, "title": title, "lang": opt.lang, "turns": turns}
    report = {"messages": sum(1 for t in turns if t["role"] == "user"),
              "answers": sum(1 for t in turns if t["role"] == "assistant"),
              "cards": sum(len(t.get("answer", {}).get("widgets", [])) for t in turns),
              "charts": sum(len(t.get("answer", {}).get("charts", [])) for t in turns),
              "excluded": out_of, "found": found, "masked": opt.mask}  # fmt: skip
    return snap, report


# ---------------------------------------------------------------- request bodies


class ConvIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=r"^[\w-]{1,80}$")
    title: str = Field(default="", max_length=2000)
    turns: list = Field(default_factory=list, max_length=MAX_TURNS * 2)
    temp: bool = False
    secure: bool = False


class ShareBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    conv: ConvIn
    expires: Literal["1d", "7d", "30d", "never"] = DEFAULT_EXPIRY
    mask: bool = True
    files: bool = False
    lang: Literal["fr", "en"] = "fr"


class RevokeAllBody(BaseModel):
    confirm: bool = False


# ---------------------------------------------------------------- configuration


@dataclass
class ShareConfig:
    ring: crypto.Keyring | None
    store: store_mod.Shares | None
    mode: str = "0"
    admin_emails: frozenset = frozenset()
    enabled: bool = False  # accounts on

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
    )


# ---------------------------------------------------------------- the public page

PAGE_TEXT = {
    "fr": {
        "shared": "Conversation partagée", "snapshot": "Instantané du {date}", "later": "les messages suivants ne sont "
        "pas inclus", "resume": "Reprendre dans Bird", "try": "Essayer Bird", "made": "Réalisé avec Bird, conçu en "
        "France", "brand": "Rapprocher les besoins de l'énergie disponible", "gone.title": "Ce lien n'est plus "
        "disponible", "gone.text": "La personne qui l'a partagé l'a retiré, ou il a expiré.", "off.text": "Le partage "
        "est momentanément indisponible.", "noscript": "Cette page a besoin de JavaScript pour afficher la "
        "conversation (quelques petits fichiers servis par Bird, aucun tiers).", "expires": "expire le {date}",
        "readonly": "Lecture seule",
    },
    "en": {
        "shared": "Shared conversation", "snapshot": "Snapshot of {date}", "later": "later messages are not included",
        "resume": "Continue in Bird", "try": "Try Bird", "made": "Made with Bird, designed in France",
        "brand": "Bringing needs closer to available energy", "gone.title": "This link is no longer available",
        "gone.text": "The person who shared it removed it, or it expired.", "off.text": "Sharing is unavailable for "
        "now.", "noscript": "This page needs JavaScript to show the conversation (a few small files served by Bird, "
        "no third party).", "expires": "expires on {date}", "readonly": "Read only",
    },
}  # fmt: skip

MARK = ('<svg class="sh-mark" viewBox="0 0 64 56" aria-hidden="true" focusable="false"><path d="M5 49C15 45.5 26 40.5 '
        '36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 '
        '49.5 5 49z"/><path d="M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 '
        '11.3z"/><path d="M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z"/></svg>')
# the widgets' own sheets (lazy.js loads them in the chat): the page links them at once
CARD_SHEETS = ("finance.css", "plot.css", "draw.css", "route.css", "identifier.css", "water.css", "brief.css")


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
        text = tx["off.text"] if code == "share_off" else tx["gone.text"]
        return (_head(lang, tx["gone.title"], ver) + '</head><body class="sh-page sh-gone">' + top +
                f'<main class="sh-main sh-gone-main"><div class="sh-gone-card">{MARK}<h1>{html.escape(tx["gone.title"])}'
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
        f'<p class="sh-brandline">{html.escape(tx["brand"])}</p><p id="sh-energy" class="sh-energy" hidden></p></footer>'
        f'</main><script type="application/json" id="sh-data">{data}</script></body></html>'
    )  # fmt: skip


# ---------------------------------------------------------------- the routes


def register(app, cfg: ShareConfig, *, same_origin, client_ip) -> ShareConfig:
    app.state.share = cfg
    windows = {"make": accounts_mod.Window(10, 3600), "preview": accounts_mod.Window(60, 3600),
               "own": accounts_mod.Window(60, 60), "view": accounts_mod.Window(120, 60)}  # fmt: skip

    async def call(op: str, uid: str | None, args: dict) -> dict:
        try:
            return await asyncio.to_thread(cfg.store.call, op, uid, args)
        except store_mod.ShareError as e:
            raise fail(404 if e.code == "not_found" else 502, "not_found" if e.code == "not_found" else "store_error") from None
        except Exception:  # noqa: BLE001 - network or database: never the details to the browser
            raise fail(502, "store_unreachable") from None

    def gate(request: Request, kind: str):
        same_origin(request)
        member = accounts_mod.require_user(request)
        if not cfg.offered(member, app):
            raise fail(404, "share_off")
        if not windows[kind].allow(member.id):
            raise fail(429, "rate_limited")
        return member

    async def body_of(request: Request) -> ShareBody:
        if int(request.headers.get("content-length") or 0) > MAX_REQUEST:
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
        snap, report = build(body.conv.model_dump(), Options(lang=body.lang, mask=body.mask, files=body.files))
        if not snap["turns"] or not report["answers"]:
            raise fail(422, "empty")
        if sum(1 for t in snap["turns"]) > MAX_TURNS:
            raise fail(413, "too_long")
        if _json_size(snap) > MAX_SNAPSHOT_JSON:
            raise fail(413, "too_large")
        return snap, report

    def link(request: Request, sid: str) -> str:
        return str(request.base_url).rstrip("/") + f"/s/{sid}"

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

    async def opened(request: Request, sid: str, count: bool) -> tuple[dict | None, dict | None, str]:
        """(row, snapshot, code): the link's stored snapshot, opened; or (None, None, why)."""
        if not windows["view"].allow(client_ip(request)):
            raise fail(429, "rate_limited")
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
            raise fail(404, code)
        return {"id": sid, "created": row.get("created"), "snapshot": snap}

    @app.api_route("/s/{sid}", methods=["GET", "HEAD"], include_in_schema=False)
    async def share_page(sid: str, request: Request) -> HTMLResponse:
        lang = assets.page_lang(request.headers.get("accept-language"))
        row, snap, code = await opened(request, sid, count=request.method == "GET")
        headers = {"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow, noarchive",
                   "Vary": "Accept-Language"}  # fmt: skip
        return HTMLResponse(page_html(row, snap, lang, code), status_code=200 if snap else 404, headers=headers)

    return cfg
