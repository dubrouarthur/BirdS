"""Rebuild the metrics for the unchanged SIL OFL Carlito fonts with fontTools (build time only).

The PDF code uses these trusted metrics, never font programs embedded in uploads.
Source https://github.com/googlefonts/carlito, license birds/web/static/fonts/OFL.txt.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fontTools.ttLib import TTFont


def metrics(path):
    font = TTFont(path)
    scale = 1000 / font["head"].unitsPerEm
    chars = {}
    for number, name in sorted(font.getBestCmap().items()):
        if number > 65535:
            continue
        glyph = font["glyf"][name]
        bounds = [round(getattr(glyph, k, 0) * scale) for k in ("xMin", "yMin", "xMax", "yMax")]
        chars[chr(number)] = [font.getGlyphID(name), round(font["hmtx"][name][0] * scale), *bounds]
    return {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "name": font["name"].getDebugName(6),
            "box": [round(getattr(font["head"], key) * scale) for key in ("xMin", "yMin", "xMax", "yMax")],
            "chars": chars}


if __name__ == "__main__":
    for file in sorted((Path(__file__).resolve().parents[1] / "birds/web/pdf_fonts").glob("carlito-*.ttf")):
        file.with_suffix(".json").write_text(json.dumps(metrics(file), ensure_ascii=False, separators=(",", ":")) + "\n")
