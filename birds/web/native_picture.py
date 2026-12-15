"""Replace only a selected, embedded slide picture. Never rewrite a shared image part."""
from __future__ import annotations

import base64
import io
import posixpath
from urllib.parse import unquote

from lxml import etree as ET
from PIL import Image, ImageOps

from .native_slides import (
    CT,
    TYPES,
    A,
    P,
    R,
    _bytes,
    _link,
    _path,
    _picture,
    _relationships,
    _target,
    _xml,
)


def _raster(url):
    # Re-encode just the pixels. Don't add the original filename, EXIF, profiles or trailing data.
    if not isinstance(url, str) or len(url) > 700_000:
        raise ValueError("invalid image")
    prefix, _, data = url.partition(",")
    fmt = {"data:image/jpeg;base64": "JPEG", "data:image/png;base64": "PNG"}[prefix]
    raw = base64.b64decode(data, validate=True)
    if len(raw) > 512 * 1024:
        raise ValueError("oversized image")
    with Image.open(io.BytesIO(raw), formats=[fmt]) as image:
        if max(image.size) > 16000 or image.width * image.height > 12_000_000 or getattr(image, "is_animated", False):
            raise ValueError("unsupported image")
        alpha = "A" in image.getbands() or "transparency" in image.info
        clean = ImageOps.exif_transpose(image).convert("RGBA" if alpha else "RGB")
        clean.info.clear()
        buf = io.BytesIO()
        clean.save(buf, format=fmt, quality=92)
        return buf.getvalue(), fmt.lower(), clean.size


def _fit(shape, size):
    # Use a reversible, centred Office crop in the original frame, without stretching.
    frame = shape.find(f"{P}spPr/{A}xfrm/{A}ext")
    ratio = int(frame.get("cx")) * size[1] / (int(frame.get("cy")) * size[0])
    fill = shape.find(P + "blipFill")
    for previous in fill.findall(A + "srcRect"):
        fill.remove(previous)
    trim = round((1 - min(ratio, 1 / ratio)) * 50000)
    if trim >= 50000:
        raise ValueError("invalid aspect ratio")
    if trim:
        crop = ET.Element(A + "srcRect")
        for edge in ("lr" if ratio < 1 else "tb"):
            crop.set(edge, str(trim))
        fill.insert(fill.index(fill.find(A + "stretch")), crop)


class PictureEdits:
    def __init__(self, z, changes):
        self.z, self.changes = z, changes
        self.types = _xml(z, TYPES)
        self.used = {unquote(name).casefold() for name in z.NameToInfo}
        self.used.update(unquote(n.get("PartName", "")).lstrip("/").casefold() for n in self.types)
        self.obsolete = set()

    def replace(self, name, slide, shape, url):
        refs = _relationships(name)
        rels = _xml(self.z, refs, self.changes)
        blip = shape.find(f"{P}blipFill/{A}blip")
        rid = blip.get(R + "embed")
        link, = [r for r in rels if r.get("Id") == rid]
        old = _target(self.z, name, link)
        if link.get("Type") != R[1:-1] + "/image" or not _picture(shape, old):
            raise ValueError("unsupported picture")
        raw, suffix, size = _raster(url)
        _fit(shape, size)
        # Multiple objects can share the same relationship, even within a single slide.
        path = next(f"ppt/media/image{i}.{suffix}" for i in range(1, len(self.used) + 2)
                    if f"ppt/media/image{i}.{suffix}" not in self.used)
        self.used.add(path)
        ET.SubElement(self.types, CT + "Override", PartName="/" + path, ContentType="image/" + suffix)
        self.changes[path] = raw
        blip.set(R + "embed", _link(rels, name, "image", path))
        props = shape.find(f"{P}nvPicPr/{P}cNvPr")
        for key in ("descr", "title"):
            props.attrib.pop(key, None)
        if not any(rid in el.attrib.values() for el in slide.iter()):
            rels.remove(link)
            self.obsolete.add(old)
        self.changes[refs] = _bytes(rels)

    def finish(self):
        # Drop orphaned media, but never remove an image used on another slide, master, etc.
        unused = {unquote(path).casefold(): path for path in self.obsolete}
        for name in self.z.NameToInfo:
            if not unused:
                break
            if name.lower().endswith(".rels"):
                base = posixpath.dirname(posixpath.dirname(name))
                for rel in _xml(self.z, name, self.changes):
                    path = _path(base, unquote(rel.get("Target", "").split("#", 1)[0]))
                    unused.pop(path.casefold(), None)
        for node in list(self.types):
            if unquote(node.get("PartName", "")).lstrip("/").casefold() in unused:
                self.types.remove(node)
        self.changes[TYPES] = _bytes(self.types)
        for path in unused.values():
            self.changes[path] = None
