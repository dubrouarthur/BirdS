"""Small embedding layer for Bird's fixed, OFL-licensed document faces.

Each used Unicode BMP code point is its own character ID. Map it to the original
font's glyph with a CIDToGIDMap and back to the same Unicode through ToUnicode.
The bytes of the font are never derived from an attachment.
"""
from __future__ import annotations

import hashlib
import json
import struct
from functools import lru_cache
from itertools import pairwise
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


@lru_cache(maxsize=3)
def face(bold, *, chinese=False):
    root = Path(__file__).with_name("pdf_fonts")
    filename = "carlito-bold.ttf" if bold else "carlito-regular.ttf"
    path = root / ("bird-sc.ttf" if chinese else filename)
    data = path.read_bytes()
    meta = json.loads(path.with_suffix(".json").read_bytes())
    if meta["sha256"] != hashlib.sha256(data).hexdigest():
        raise ValueError("unverified local type metrics")
    return meta, data


def _checksum(data):
    return sum(word for word, in struct.iter_unpack(">I", data)) & 0xFFFFFFFF


def _subset_sc(data, selected):
    """Keep stable glyph IDs and empty the unused outlines in our own Bird SC.

    scripts/pdf_chinese_font.py builds this single trusted layout with simple
    glyphs, long loca entries and glyf last. Never parse an uploaded font here.
    """
    count, = struct.unpack_from(">H", data, 4)
    tables = {}
    for pos in range(12, 12 + count * 16, 16):
        tag, _, offset, size = struct.unpack_from(">4sIII", data, pos)
        tables[tag] = (pos, offset, size)
    _, head, _ = tables[b"head"]
    loc_entry, loc, loc_size = tables[b"loca"]
    gly_entry, gly, gly_size = tables[b"glyf"]
    if data[head + 50:head + 52] != b"\x00\x01" or not 0 <= len(data) - gly - gly_size < 4:
        raise ValueError("unexpected Bird SC font layout")
    result = bytearray(data[:gly])
    offsets = struct.unpack_from(f">{loc_size // 4}I", data, loc)
    for gid, (start, end) in enumerate(pairwise(offsets)):
        if gid in selected or gid == 0:
            result.extend(data[gly + start:gly + end])
        struct.pack_into(">I", result, loc + 4 * (gid + 1), len(result) - gly)
    struct.pack_into(">I", result, gly_entry + 12, len(result) - gly)
    result.extend(bytes(-len(result) % 4))
    struct.pack_into(">I", result, loc_entry + 4, _checksum(result[loc:loc + loc_size]))
    struct.pack_into(">I", result, gly_entry + 4, _checksum(result[gly:]))
    struct.pack_into(">I", result, head + 8, 0)
    struct.pack_into(">I", result, head + 8, (0xB1B0AFBA - _checksum(result)) & 0xFFFFFFFF)
    return bytes(result)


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


def embed(writer, bold, characters, *, chinese=False):
    meta, data = face(bold, chinese=chinese)
    name = meta["name"]
    add = writer._add_object
    codes = sorted(map(ord, characters))
    gids = bytearray((codes[-1] + 1) * 2)
    widths = ArrayObject()
    for c in codes:
        gid, width, *_ = meta["chars"][chr(c)]
        gids[2*c:2*c+2] = gid.to_bytes(2, "big")
        widths.extend([NumberObject(c), _numbers([width])])
    if chinese:
        data = _subset_sc(data, {meta["chars"][c][0] for c in characters})
        prefix = "".join(chr(65 + n % 26) for n in hashlib.sha256(data).digest()[:6])
        name = f"{prefix}+{name}"
    ascent, descent, cap = (1160, -288, 733) if chinese else (952, -269, 632)
    desc = _dict(Type="FontDescriptor", FontName=name, Flags=NumberObject(32), FontBBox=_numbers(meta["box"]),
                 ItalicAngle=NumberObject(0), Ascent=NumberObject(ascent), Descent=NumberObject(descent),
                 CapHeight=NumberObject(cap), StemV=NumberObject(125 if bold else 80),
                 FontFile2=stream(writer, data, font=True))
    info = _dict(Registry=TextStringObject("Adobe"), Ordering=TextStringObject("Identity"), Supplement=NumberObject(0))
    sub = _dict(Type="Font", Subtype="CIDFontType2", BaseFont=name, CIDSystemInfo=info,
                CIDToGIDMap=stream(writer, bytes(gids)), W=widths, FontDescriptor=add(desc))
    return add(_dict(Type="Font", Subtype="Type0", BaseFont=name, Encoding="Identity-H",
                     DescendantFonts=ArrayObject([add(sub)]), ToUnicode=stream(writer, _unicode(codes))))
