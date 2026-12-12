"""The turn's images for a model that reads them in its own generations (birds/harness/models.py ``vision``).

Every model gets the transcription of each attached image (``backends._read_images``: the text the later turns keep
and ``read_file`` returns). A model with vision ALSO gets the pixels in the agent's generations, as OpenAI
``image_url`` parts of the turn's request (``chatroute.openai_messages``): the photo, the screenshot, the chart, the
scanned PDF page itself, not only what was read in it.

``prepare`` keeps that safe and small: only data URLs of the formats Bird accepts (never a remote URL: the server
would fetch it, and the images never go to a third party), at most ``count`` images, each re-encoded with its longest
side at most ``side`` pixels and at most ``bytes`` bytes once encoded (a larger one is re-encoded smaller, then left
out). Pixels are decoded with Pillow's own limits (decompression bombs refused). Pure function, no I/O.
"""

from __future__ import annotations

import base64
import binascii
import io
import re

_DATA = re.compile(r"^data:image/(png|jpeg|jpg|webp|gif);base64,([A-Za-z0-9+/=\s]+)$", re.S)
MAX_PIXELS = 50_000_000  # one decoded image (Pillow refuses a bomb above twice its own limit; this is ours)


def _encode(img, fmt: str, quality: int = 88) -> bytes:
    buf = io.BytesIO()
    if fmt == "PNG":
        img.save(buf, "PNG", optimize=True)
    else:
        img.convert("RGB").save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def prepare_one(url: str, side: int, max_bytes: int, *, strip_metadata: bool = False) -> str | None:
    """One image as a data URL within the limits, or None (not an accepted image, unreadable, still too big)."""
    from PIL import Image

    m = _DATA.match(url or "")
    if not m or side <= 0 or max_bytes <= 0:
        return None
    try:
        raw = base64.b64decode(re.sub(r"\s+", "", m.group(2)), validate=True)
    except (binascii.Error, ValueError):
        return None
    try:
        img = Image.open(io.BytesIO(raw))
        if img.width * img.height > MAX_PIXELS:
            return None
        img.load()
        # A previous Bird JPEG carries the prompt and version history in EXIF. Only the visible
        # pixels belong in the vision agent's context, including when a small image fits unchanged.
        strip_metadata = strip_metadata and (img.format != "PNG" or bool(img.info))
        if strip_metadata:
            from PIL import ImageOps

            img = ImageOps.exif_transpose(img)
            if "transparency" in img.info:
                img = img.convert("RGBA")
            img.info.clear()
    except Exception:  # noqa: BLE001 - not an image Pillow can read: left out, the transcription still says why
        return None
    if getattr(img, "is_animated", False):
        img.seek(0)  # a GIF: its first frame
    fmt = "PNG" if img.mode in ("RGBA", "LA", "P") and m.group(1) == "png" else "JPEG"
    if max(img.size) > side:
        img = img.copy()
        img.thumbnail((side, side))
    elif not strip_metadata and len(raw) <= max_bytes and m.group(1) in ("png", "jpeg", "jpg"):
        return f"data:image/{'jpeg' if m.group(1) == 'jpg' else m.group(1)};base64," + base64.b64encode(raw).decode()
    data = _encode(img, fmt)
    for q in (80, 65):  # still too big: JPEG, then lower quality
        if len(data) <= max_bytes:
            break
        fmt, data = "JPEG", _encode(img, "JPEG", q)
    if len(data) > max_bytes:
        return None
    return f"data:image/{'png' if fmt == 'PNG' else 'jpeg'};base64," + base64.b64encode(data).decode()


def prepare(images: list[dict], limits, *, strip_metadata: bool = False) -> tuple[list[str], int]:
    """(data URLs to send, images left out) for the turn's ``images`` ([{"name", "url"}]) under ``limits``
    ({"count", "side", "bytes"}, models.ModelSpec.image_limits)."""
    count, side, max_bytes = int(limits.get("count") or 0), int(limits.get("side") or 0), int(limits.get("bytes") or 0)
    out, left = [], 0
    for img in images or []:
        url = (prepare_one(str((img or {}).get("url") or ""), side, max_bytes, strip_metadata=strip_metadata)
               if len(out) < count else None)
        if url is None:
            left += 1
        else:
            out.append(url)
    return out, left
