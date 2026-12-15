"""Recognise and recolour native BirdDeck slides without executing their embedded source.

Only exact generator colours are eligible. The slide canvas, gradients in editable
motif groups, and the chart series each have their own mapping. Preserve overrides.
"""
from __future__ import annotations

import math
from collections import Counter
from functools import lru_cache

from . import birddeck

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
RGB = A + "srgbClr"


def colours(slide):
    """Count the palette used by the content. One ornament can contain dozens of intermediate tones."""
    counts = Counter(e.get("val", "").upper() for e in slide.iter(RGB))
    for group in slide.findall(f"{P}cSld/{P}spTree/{P}grpSp"):
        label = group.find(f"{P}nvGrpSpPr/{P}cNvPr")
        if label is not None and label.get("name", "").startswith("Bird · "):
            counts.subtract(e.get("val", "").upper() for e in group.iter(RGB))
    for plain in ("", "FFFFFF", "000000"):
        counts.pop(plain, None)
    return +counts


@lru_cache(maxsize=20)
def _ink(name):
    c = birddeck.THEMES[name]
    return birddeck._legible(c["accent"], c["tint"])


def identify(counts) -> str:
    """Require several distinct, consistent colours in addition to the author tag."""
    if not counts:
        return ""
    scores = []
    for name, palette in birddeck.THEMES.items():
        known = counts.keys() & ({*palette.values(), _ink(name)} | set(palette["chart"].split(",")))
        if len(known) >= 3:
            scores.append((sum(counts[v] for v in known), name))
    scores.sort(reverse=True)
    if not scores:
        return ""
    n, name = scores[0]
    return name if n >= 6 and n >= .8 * sum(counts.values()) and (len(scores) == 1 or n > scores[1][0]) else ""


def _art(p):
    """Exact stops of native v9 motifs. Never interpolate unrelated colours in the file."""
    mix = birddeck._blend
    a, b = p["accent"], p["accent2"]
    for n in (6, 12, 19):
        for i in range(1, n):
            yield mix(a, b, i / n)
    for i in range(22):
        yield mix(b, a, i / 22)
        yield mix(a, b, .35 + .65 * i / 22)
    for i in range(1, 9):
        yield mix(a, p["on-dark"], i / 12)
    for i in range(16):
        yield mix(a, b, .23 + .38 * (1 + math.cos(math.tau * i / 16 + 1)))
    for k in (.1, .45, .8):
        yield mix(b, "FFFFFF", k)
        yield mix(a, b, k)
        yield mix(p["dark"], a, k)
        yield mix(mix(a, b, k), b, .4)
    blue = p["chart"].split(",")[2]
    yield mix(b, p["bg"], .58)
    yield mix(blue, p["bg"], .24)
    yield mix(blue, p["dark"], .42)
    yield mix(blue, p["bg"], .48)
    yield mix(a, p["bg"], .53)
    yield mix(a, p["bg"], .23)
    for k in (.63, .31, 0):
        yield mix(birddeck._legible(a, p["bg"], 3), p["bg"], k)


@lru_cache(maxsize=64)
def _mapping(old, new):
    source, target = birddeck.THEMES[old], birddeck.THEMES[new]
    base = {v: target[k] for k, v in source.items() if k != "chart"}
    art = dict(zip(_art(source), _art(target), strict=True)) | base
    chart = base | dict(zip(source["chart"].split(","), target["chart"].split(","), strict=True))
    text = base | {_ink(old): _ink(new)}
    return base, art, chart, text


def repaint(root, old: str, new: str) -> int:
    """Preserve native shapes, IDs, geometry, fonts, media, embedded data and notes."""
    if not old or new not in birddeck.THEMES or "night" in (old, new) or old == new:
        raise ValueError("unsupported palette change")
    base, art, chart, text = _mapping(old, new)
    changes = 0
    for node in root.iter(RGB):
        colour = node.get("val", "").upper()
        tags = {p.tag for p in node.iterancestors()}
        if P + "pic" in tags or A + "blip" in tags:
            continue
        if tags & {A + "rPr", A + "defRPr", A + "endParaRPr"}:
            palette = text
        elif P + "grpSp" in tags:
            palette = art
        elif root.tag == P + "sld":
            palette = base
        else:
            palette = chart
        if colour in palette and palette[colour] != colour:
            node.set("val", palette[colour])
            changes += 1
    return changes
