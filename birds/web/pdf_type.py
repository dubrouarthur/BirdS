"""Small embedding layer for Bird's two fixed, OFL-licensed document faces.

Each used Unicode BMP code point is its own character ID. Map it to the original
font's glyph with a CIDToGIDMap and back to the same Unicode through ToUnicode.
The bytes of the font are never derived from an attachment.
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject, TextStringObject


def _dict(**values):
    return DictionaryObject({NameObject("/" + k): NameObject("/" + v) if type(v) is str else v
                             for k, v in values.items()})


def _numbers(values):
    return ArrayObject(NumberObject(v) for v in values)


def stream(writer, data, *, font=False):
    obj = DecodedStreamObject()
    obj.set_data(data)
    compressed = obj.flate_encode()
    if font:
        compressed[NameObject("/Length1")] = NumberObject(len(data))
    return writer._add_object(compressed)


@lru_cache(maxsize=2)
def face(bold):
    root = Path(__file__).with_name("pdf_fonts")
    path = root / ("carlito-bold.ttf" if bold else "carlito-regular.ttf")
    data = path.read_bytes()
    meta = json.loads(path.with_suffix(".json").read_bytes())
    if meta["sha256"] != hashlib.sha256(data).hexdigest():
        raise ValueError("unverified local type metrics")
    return meta, data


def _unicode(codes):
    lines = [
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /BirdUnicode def /CMapType 2 def",
        "1 begincodespacerange <0000> <FFFF> endcodespacerange",
    ]
    for pos in range(0, len(codes), 100):
        batch = codes[pos:pos + 100]
        lines.append(f"{len(batch)} beginbfchar")
        lines.extend(f"<{c:04X}> <{c:04X}>" for c in batch)
        lines.append("endbfchar")
    lines.append("endcmap CMapName currentdict /CMap defineresource pop end end")
    return "\n".join(lines).encode("ascii")


def embed(writer, bold, characters):
    meta, data = face(bold)
    name = meta["name"]
    add = writer._add_object
    codes = sorted(map(ord, characters))
    gids = bytearray((codes[-1] + 1) * 2)
    widths = ArrayObject()
    for c in codes:
        gid, width, *_ = meta["chars"][chr(c)]
        gids[2*c:2*c+2] = gid.to_bytes(2, "big")
        widths.extend([NumberObject(c), _numbers([width])])
    desc = _dict(Type="FontDescriptor", FontName=name, Flags=NumberObject(32), FontBBox=_numbers(meta["box"]),
                 ItalicAngle=NumberObject(0), Ascent=NumberObject(952), Descent=NumberObject(-269),
                 CapHeight=NumberObject(632), StemV=NumberObject(125 if bold else 80),
                 FontFile2=stream(writer, data, font=True))
    info = _dict(Registry=TextStringObject("Adobe"), Ordering=TextStringObject("Identity"), Supplement=NumberObject(0))
    sub = _dict(Type="Font", Subtype="CIDFontType2", BaseFont=name, CIDSystemInfo=info,
                CIDToGIDMap=stream(writer, bytes(gids)), W=widths, FontDescriptor=add(desc))
    return add(_dict(Type="Font", Subtype="Type0", BaseFont=name, Encoding="Identity-H",
                     DescendantFonts=ArrayObject([add(sub)]), ToUnicode=stream(writer, _unicode(codes))))
