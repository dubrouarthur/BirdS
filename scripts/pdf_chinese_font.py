"""Rebuild Bird's PDF face offline with Python 3 and fontTools 4.61.1.

python -B -m scripts.pdf_chinese_font /usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc
Source: Noto Sans CJK SC 2.004 from Debian fonts-noto-cjk, https://github.com/notofonts/noto-cjk
The renamed, unhinted TrueType derivative is licensed under birds/web/pdf_fonts/OFL-sc.txt.
"""
from __future__ import annotations

import hashlib
import io
import json
import sys
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, reorderFontTables

from scripts.pdf_font_metrics import metrics

_SOURCE_SHA256 = "b76b0433203017ca80401b2ee0dd69350349871c4b19d504c34dbdd80541690a"


def repertoire():
    # Simplified Chinese, full-width and Latin punctuation, numbers and units.
    for a in range(0xa1, 0xf8):
        for b in range(0xa1, 0xff):
            yield from bytes((a, b)).decode("gb2312", "ignore")
    for start, end in [(32, 0x250), (0x2000, 0x2300), (0x3000, 0x3040), (0xff01, 0xfff0)]:
        yield from map(chr, range(start, end))


def build(source, target):
    if hashlib.sha256(source.read_bytes()).hexdigest() != _SOURCE_SHA256:
        raise ValueError("unexpected Noto CJK collection")
    src = TTFont(source, fontNumber=2)
    cmap = src.getBestCmap()
    selected = {c: cmap[c] for c in sorted(set(map(ord, repertoire()))) if c in cmap and chr(c).isprintable()}
    order = list(dict.fromkeys([".notdef", *selected.values()]))
    out = FontBuilder(1000, isTTF=True)
    out.setupGlyphOrder(order)
    out.setupCharacterMap(selected)
    glyphs = {}
    outlines = src.getGlyphSet()
    for name in order:
        # Simple contours only. At runtime any unused glyph can be dropped independently.
        pen = TTGlyphPen(None)
        outlines[name].draw(Cu2QuPen(pen, max_err=1, reverse_direction=True))
        glyphs[name] = pen.glyph()
    out.setupGlyf(glyphs)
    out.setupHorizontalMetrics({name: src["hmtx"][name] for name in order})
    out.setupHorizontalHeader(ascent=1160, descent=-288)
    out.setupNameTable({
        "familyName": "Bird SC", "styleName": "Regular", "fullName": "Bird SC Regular",
        "psName": "BirdSC-Regular", "uniqueFontIdentifier": "BirdSC-Regular-1.0", "version": "Version 1.0",
        "copyright": src["name"].getDebugName(0), "licenseDescription": src["name"].getDebugName(13),
        "licenseInfoURL": src["name"].getDebugName(14),
    })
    out.setupOS2(sTypoAscender=880, sTypoDescender=-120, usWinAscent=1160, usWinDescent=288, sCapHeight=733)
    out.setupPost(keepGlyphNames=False)
    out.font["head"].created = out.font["head"].modified = src["head"].modified
    raw = io.BytesIO()
    out.save(raw)
    # Keep offsets stable when subsetting. The last table is the only one that changes length.
    tables = [t for t in out.font.keys() if t not in ("GlyphOrder", "glyf")]
    with target.open("wb") as stream:
        reorderFontTables(raw, stream, tableOrder=[*tables, "glyf"])
    target.with_suffix(".json").write_text(json.dumps(metrics(target), ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(__file__).resolve().parents[1] / "birds/web/pdf_fonts/bird-sc.ttf")
