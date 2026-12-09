"""A picture of the conversation placed in a document or a deck: a figure a run drew on the remote computer
(« figure-1.png »), a converted page, a photo sent with the message.

An image part may name a FILE of the conversation instead of a search (``::: image file="figure-1.png"``, a Markdown
``![légende](figure-1.png)``, or the harness's own insertion, ``inserts.plan``). The name is data: it is matched
against the names the conversation really holds, never opened as a path. The bytes are the conversation's (what the
browser sent back, untrusted like an attachment): the picture is decoded and re-encoded here (PNG or JPEG, metadata
dropped, long side and weight bounded, ``office_media.prepare``) before it enters the document; an SVG, a file that
is not a picture or a name the conversation does not hold never does, and nothing is searched on the web under a
file's name.
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata

NAME = re.compile(r"[A-Za-z0-9À-ÿ_][A-Za-z0-9À-ÿ._ ()+,=@-]{0,119}\.(?:png|jpe?g|webp|gif)", re.I)


def file_name(target: str) -> str:
    """'figure-1.png' for a target that is a picture file's name (« ./figure-1.png », « bird_out/runner/figure-1.png »:
    its last part), '' for an address or anything else."""
    t = str(target or "").strip().strip("<>\"'")
    if not t or re.match(r"(?i)^(?:[a-z][a-z0-9+.-]*:|//)", t):
        return ""
    base = t.replace("\\", "/").rsplit("/", 1)[-1].strip()
    return base if NAME.fullmatch(base) else ""


def _fold(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9.]+", "-", s).strip("-")


def label_of(name: str) -> str:
    """'figure-1.png' → 'Figure 1', 'ventes_2026.png' → 'Ventes 2026': what a file's name says, for a title."""
    stem = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", str(name or ""))
    words = re.sub(r"[_\-.]+", " ", stem).strip()
    return (words[:1].upper() + words[1:])[:80]


def title_of(name: str) -> str:
    """The title of the section a picture is placed in: what its name says, without a number of its own (« figure-1.png »
    → « Figure »): the document numbers its figures itself, and « Figure 1 » above « Figure 3 » reads as a mistake."""
    label = label_of(name)
    return "Figure" if not label or re.fullmatch(r"(?i)(?:fig(?:ure)?|image|img|plot|chart|graph\w*)\s*\d*", label) else label


def find(name: str, pictures: list[dict] | None) -> dict | None:
    """The conversation's picture of that name (case, accents and separators aside), the newest first."""
    want = _fold(name)
    for p in pictures or []:
        if _fold(p.get("name")) == want:
            return p
    return None


def _raw(picture: dict) -> bytes:
    if isinstance(picture.get("raw"), bytes | bytearray):
        return bytes(picture["raw"])
    try:
        return base64.b64decode(picture.get("b64") or "", validate=True)
    except (binascii.Error, ValueError):
        return b""


def media_of(picture: dict, mid: str, alt: str = ""):
    """The picture re-encoded as a document's media (``office_media.Media``, kind « user »), or None when the file
    is not a picture Pillow reads (PNG, JPEG, WebP, GIF) within the size bounds."""
    from birds.harness import office_media as om

    from .images import SHOW_BYTES

    raw = _raw(picture)
    if not raw or len(raw) > 20_000_000:
        return None
    name = str(picture.get("name") or "")
    meta = {"alt": (alt or label_of(name))[:160], "title": name[:120]}
    try:
        im = om._open(raw)  # bounded before decoding, first frame, oriented
        flat = _png(im, SHOW_BYTES) if om._sniff(raw) == "png" else None
        if flat is not None:  # a drawn figure (flat colours, thin lines) stays a PNG: sharper and lighter than JPEG
            data, w, h = flat
            return om.Media(id=mid, kind="user", data=data, fmt="png", w=w, h=h, **meta)
        return om.prepare(raw, mid, "user", max_bytes=SHOW_BYTES, **meta)
    except om.ImageError:
        return None


def _png(im, max_bytes: int) -> tuple[bytes, int, int] | None:
    """``im`` written again as a PNG (no text chunk, no metadata), its long side bounded: (bytes, w, h), or None
    when it does not fit ``max_bytes`` (a photo saved as PNG: JPEG then)."""
    import io

    from PIL import Image

    from birds.harness.office_media import MAX_SIDE

    im = im.copy()
    if max(im.size) > MAX_SIDE:
        im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    for colours in (0, 128):  # as it is, then with a palette (a chart has few colours)
        out = im if not colours else im.convert("RGB").quantize(colours, method=Image.Quantize.MEDIANCUT)
        if colours and im.mode == "RGBA":
            return None
        buf = io.BytesIO()
        out.save(buf, "PNG", optimize=True)
        if buf.tell() <= max_bytes:
            return buf.getvalue(), im.size[0], im.size[1]
    return None


def named(part: dict) -> str:
    """The file an image part without a picture names ('' when it is a search like any other)."""
    if part.get("t") != "image" or part.get("media"):
        return ""
    return file_name(part.get("file") or "") or file_name(part.get("query") or "")


def place(doc: dict, pictures: list[dict] | None) -> tuple[list[dict], list[str]]:
    """Give the image parts that name a file of the conversation their picture: (the browser entries of the
    pictures placed, the names the conversation does not hold). ``doc['media']`` gets the metadata, each part its
    ``media`` id; a file already placed in this document keeps its id (its bytes are in the browser already). A
    name the conversation does not hold becomes a « missing » placeholder (« Importer »): never a web search."""
    from .images import next_media_id, to_entry

    if doc.get("kind") not in ("deck", "doc"):
        return [], []
    media = doc.setdefault("media", {}) if isinstance(doc.get("media"), dict) or doc.get("media") is None else {}
    if doc.get("media") is None:
        doc["media"] = media
    have = {_fold(m.get("query")): mid for mid, m in media.items()
            if isinstance(m, dict) and m.get("kind") == "user" and file_name(m.get("query") or "")}
    entries, unknown = [], []
    for b in doc.get("blocks") or []:
        for p in b.get("parts") or []:
            name = named(p)
            if not name:
                p.pop("file", None)
                continue
            p.pop("file", None)
            key = _fold(name)
            if key in have:
                p["media"] = have[key]
                p.pop("missing", None)
                continue
            pic = find(name, pictures)
            alt = str(p.get("alt") or "")
            m = media_of(pic, next_media_id(doc, "u"), "" if file_name(alt) else alt) if pic else None
            if m is None:
                unknown.append(name)
                p["missing"] = True
                p["query"] = label_of(name)[:120]
                continue
            entry = to_entry(m, pic["name"])
            media[m.id] = {k: entry[k] for k in ("kind", "alt", "credit", "licence", "source", "w", "h", "query",
                                                 "title")}  # fmt: skip
            p["media"], p["query"] = m.id, pic["name"][:120]
            p["alt"] = m.alt
            p.pop("missing", None)
            have[key] = m.id
            entries.append(entry)
    return entries, unknown


def offer_text(pictures: list[dict] | None, lang: str = "fr") -> str:
    """The pictures the conversation holds, for a patch the model writes (« mets la figure dans la section 2 et
    commente-la »): their names and the block that places one, never an address to invent."""
    names = [str(p.get("name")) for p in pictures or [] if NAME.fullmatch(str(p.get("name") or ""))][:4]
    if not names:
        return ""
    block = f'::: image file="{names[0]}" caption="…"\n:::'
    if lang == "en":
        return ("[Conversation] Pictures of this conversation that can go into the document as they are "
                f"({', '.join(names)}). To place one, write this block with its exact name:\n{block}")
    return ("[Conversation] Images de cette conversation qui peuvent entrer telles quelles dans le document "
            f"({', '.join(names)}). Pour en placer une, écris ce bloc avec son nom exact :\n{block}")
