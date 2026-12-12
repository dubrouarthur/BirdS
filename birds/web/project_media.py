"""Small raster assets from one version of a private code project, for its offline canvas.

Only images that the canvas already knows how to resolve are eligible. Resolve a revision once in
the caller so that media and source always refer to the same snapshot. No URL fetches, links or
data from other revisions. The originals stay available via the project's ZIP.
"""
from __future__ import annotations

import base64
import hashlib
import io
import re

from birds.canvas import gitrepo

_LIMIT = 24  # match the canvas document validator
_MAX_BYTES = 2_500_000  # base64 plus the canvas files must fit in the hosted response
_IMAGE = re.compile(r"images/[a-z0-9][a-z0-9-]{0,47}\.(jpg|png)")


def _identity(path: str, oid: str, taken: set[str]) -> str:
    """Keep the original stamp across checkouts but change it on a same-name photo replacement."""
    key = hashlib.sha256(f"{path}:{oid}".encode()).digest()
    n = int.from_bytes(key[:5], "big")
    for offset in range(_LIMIT + 1):
        k, i = divmod(n + offset, 10000)
        mid = f"{chr(97 + (k // 26) % 26)}{chr(97 + k % 26)}{i:04d}"
        if mid not in taken:
            return mid
    raise AssertionError("exhausted media identifiers")


def _size(data: bytes, fmt: str):
    from PIL import Image

    try:
        # Never pass SVG, a disguised HTML document or an unbounded bitmap to the preview.
        with Image.open(io.BytesIO(data), formats=[fmt.upper()]) as image:
            if image.width * image.height > 16_000_000 or max(image.size) >= 20_000 or getattr(image, "is_animated", False):
                return None
            image.verify()
        # verify() checks PNG chunks but doesn't decode a JPEG (a truncated scan can pass).
        with Image.open(io.BytesIO(data), formats=[fmt.upper()]) as image:
            image.load()
            return image.size
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def collect(repo, rev: str, files: list[dict]) -> dict:
    tree = repo.read_tree(repo.commit_of(rev).tree)
    text = "\n".join(f["text"] for f in files if f.get("text"))
    wanted = {m.group() for m in _IMAGE.finditer(text)}
    paths = [path for path, (mode, _) in tree.items() if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)
             and _IMAGE.fullmatch(path)]
    media, skipped, seen = [], [], set()
    left = _MAX_BYTES
    for path in sorted(paths, key=lambda p: (p not in wanted, p)):
        if len(media) >= _LIMIT:
            skipped.append(path)
            continue
        oid = tree[path][1]
        data = repo.get(oid)[1]
        fmt = "jpeg" if path.endswith(".jpg") else "png"
        size = _size(data, fmt) if len(data) <= left else None
        if size is None:
            skipped.append(path)
            continue
        mid = _identity(path, oid, seen)
        seen.add(mid)
        left -= len(data)
        media.append({"id": mid, "file": path, "kind": "user", "fmt": fmt, "w": size[0], "h": size[1],
                      "data": base64.b64encode(data).decode("ascii")})
    return {"media": media, "mediaWarnings": skipped}
