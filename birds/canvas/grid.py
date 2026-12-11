"""Free slide composition: a slide laid out on a 12 x 6 grid of boxes, chosen by the model (docs/CANVAS.md § 20).

The fixed layouts (birds/canvas/layouts.py) decide where everything goes; a « grid » slide says it itself: each part
carries ``box`` = [column, row, width, height] (1-based, in grid cells) and an optional ``fill`` (soft, accent, dark).
Parts with the same box form one cell. This module is the ONE rule for that slide, pure and deterministic, mirrored
line for line by ``birds/web/static/canvas-grid.js`` (the preview) and checked on a shared fixture
(``tests/fixtures/canvas_grid.json``, pytest and node):

- geometry: the body of a slide (below the title, above the footer) in inches, the same frame the fixed layouts draw
  in (deck_pptx: x 0.75 in, y 2.0 in, 11.83 x 4.6 in; the preview's 1 in = 7.5 cqi);
- fit: the text size of a cell, the largest from its type's start size down to 12 pt whose estimated height fits the
  box (the office engine's line estimate: Calibri/Carlito at 0.5 em a character);
- check: the boxes inside the grid, no two cells overlapping, each type at least its minimum size, every content part
  placed, the text of every cell fitting at 12 pt at least, a fill whose text reads (WCAG AA, 4.5:1).

A slide that fails the check is drawn with a fixed layout (``layouts.pick``): never a spilled box, never content
dropped. Nothing here invents content: it only places what the model wrote.
"""

from __future__ import annotations

import math
import re

from . import tokens

COLS, ROWS = 12, 6
X0, Y0, WIDTH, HEIGHT, GAP = 0.75, 2.0, 11.8333, 4.6, 0.2  # inches (deck_pptx: M, the body top, CW, its height)
PAD = 0.22  # inner margin of a filled cell
FILLS = ("soft", "accent", "dark")
# the parts a cell may hold (steps, cards, timelines and comparisons keep their own fixed layouts)
PARTS = ("text", "list", "heading", "callout", "quote", "kpi", "image", "chart", "table")
TEXTUAL = ("text", "list", "heading", "callout", "quote")
MIN = {"image": (3, 2), "chart": (4, 3), "table": (4, 2), "kpi": (2, 2)}  # (width, height) in cells
START = {"heading": 32, "quote": 26}  # start size in pt (others: 22)
FLOOR = 12
AA = 4.5


def cell_w() -> float:
    return (WIDTH - GAP * (COLS - 1)) / COLS


def cell_h() -> float:
    return (HEIGHT - GAP * (ROWS - 1)) / ROWS


def rect(box) -> tuple[float, float, float, float]:
    """(x, y, w, h) in inches of a box [column, row, width, height] (1-based cells)."""
    c, r, w, h = box
    x = X0 + (c - 1) * (cell_w() + GAP)
    y = Y0 + (r - 1) * (cell_h() + GAP)
    return (round(x, 4), round(y, 4), round(w * cell_w() + (w - 1) * GAP, 4), round(h * cell_h() + (h - 1) * GAP, 4))


def box_of(value) -> list[int] | None:
    """A box as written (« 1,1,6,4 », « 1 1 6 4 », a list) -> [c, r, w, h] clamped inside the grid, or None."""
    if isinstance(value, str):
        nums = [int(x) for x in re.findall(r"\d{1,2}", value)]
    elif isinstance(value, list | tuple):
        nums = [x for x in value if isinstance(x, int) and not isinstance(x, bool)]
    else:
        return None
    if len(nums) != 4:
        return None
    c, r, w, h = nums
    if not (1 <= c <= COLS and 1 <= r <= ROWS and w >= 1 and h >= 1):
        return None
    return [c, r, min(w, COLS - c + 1), min(h, ROWS - r + 1)]


_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_NOTE = re.compile(r"\[\^[\w-]{1,8}\]")


def plain(text: str) -> str:
    """The visible text of a line: links as their label, notes and emphasis marks out (canvas-grid.js plain)."""
    s = _NOTE.sub("", str(text or ""))
    s = _LINK.sub(lambda m: m.group(1), s)
    return s.replace("**", "").replace("`", "")


def lines(text: str, size: float, width: float) -> int:
    """Wrapped lines of ``text`` at ``size`` pt in ``width`` inches (office._lines, in inches)."""
    per = max(1, math.floor(width * 72 / (size * 0.5)))
    n = 0
    for para in str(text).split("\n"):
        n += 1
        cur = 0
        for word in para.split():
            if cur and cur + 1 + len(word) > per:
                n += 1
                cur = len(word)
            else:
                cur += (1 if cur else 0) + len(word)
    return max(1, n)


def rows_of(parts: list[dict]) -> list[tuple[str, str]]:
    """The text rows of a cell, top to bottom: (kind, text)."""
    out: list[tuple[str, str]] = []
    for p in parts:
        t = p.get("t")
        if t == "list":
            for it in p.get("items") or []:
                if str(it).strip():
                    out.append(("sub" if str(it).startswith("  ") else "item", plain(str(it).strip())))
        elif t == "heading":
            out.append(("head", plain(p.get("text") or "")))
        elif t == "callout":
            out.append(("callout", plain(p.get("text") or "")))
        elif t == "quote":
            out.append(("quote", plain(p.get("text") or "")))
            if p.get("by"):
                out.append(("by", plain("— " + str(p["by"]))))
        elif t == "text":
            out.append(("text", plain(p.get("text") or "")))
    return out


def text_height(rows: list[tuple[str, str]], size: float, width: float) -> float:
    """Height in inches of the rows at ``size`` (the drawing of deck_pptx.draw_grid: line 1.2 em, 0.12 in apart)."""
    total = 0.0
    for kind, val in rows:
        s = size * (0.85 if kind in ("sub", "by") else 1.2 if kind == "head" else 1)
        w = width - (0.35 if kind in ("item", "sub") else 0) - (0.3 if kind == "callout" else 0)
        total += lines(val, s, w) * s * 1.2 / 72 + 0.12 + (0.2 if kind == "callout" else 0)
    return total


def start_size(parts: list[dict]) -> int:
    kinds = {p.get("t") for p in parts}
    if kinds == {"heading"}:
        return START["heading"]
    if "quote" in kinds:
        return START["quote"]
    return 22


def inner(box, fill: str | None) -> tuple[float, float]:
    _, _, w, h = rect(box)
    pad = PAD if fill else 0.0
    return w - 2 * pad, h - 2 * pad


def fit(parts: list[dict], box, fill: str | None = None) -> tuple[int, bool]:
    """(size in pt, fits) of a text cell: the largest size from its start down to 12 pt that fits its box."""
    rows = rows_of(parts)
    w, h = inner(box, fill)
    size = start_size(parts)
    while size > FLOOR and text_height(rows, size, w) > h:
        size -= 1
    return size, text_height(rows, size, w) <= h


def kpi_sizes(part: dict, box, fill: str | None = None) -> tuple[int, int]:
    """(value pt, label pt) of a key-figures cell: the items side by side, the value as large as its room allows."""
    items = [k for k in part.get("items") or [] if isinstance(k, dict)][:4] or [{}]
    w, h = inner(box, fill)
    each = w / len(items)
    longest = max(len(str(k.get("value") or "")) for k in items) or 1
    value = min(54, math.floor(h * 72 * 0.42), math.floor(each * 72 / (longest * 0.58)))
    value = max(14, value)
    return value, max(FLOOR, min(18, round(value * 0.36)))


def table_size(part: dict, box) -> int:
    n = max(1, len(part.get("rows") or []))
    _, _, _, h = rect(box)
    return max(9, min(16, math.floor(h * 72 / (n * 1.9))))


def ink_on(fill: str | None, pal: dict) -> str | None:
    """The text colour of a cell on its fill (palette hex values, deck_pptx.PALETTES keys), or None when no text
    colour reads at AA on it (the fill is then refused). No fill: the slide's ink."""
    if not fill:
        return pal["ink"]
    bg = {"soft": pal["soft"], "accent": pal["accent"], "dark": pal["dark"]}[fill]
    for fg in (("FFFFFF", pal["bg"], "111111") if fill == "accent" else (pal["on-dark"], "FFFFFF") if fill == "dark"
               else (pal["ink"], pal["head"])):  # fmt: skip
        if tokens.contrast(fg, bg) >= AA:
            return fg
    return None


def cells(block: dict) -> list[dict]:
    """The cells of a slide, in order: consecutive parts with the same box form one cell
    ({'box', 'fill', 'parts', 'index'}). Parts without a box are left out (``check`` refuses them)."""
    out: list[dict] = []
    for k, p in enumerate(block.get("parts") or []):
        bx = p.get("box")
        if not bx:
            continue
        if out and out[-1]["box"] == list(bx) and out[-1]["index"][-1] == k - 1:
            out[-1]["parts"].append(p)
            out[-1]["index"].append(k)
            out[-1]["fill"] = out[-1]["fill"] or p.get("fill")
        else:
            out.append({"box": list(bx), "fill": p.get("fill") or None, "parts": [p], "index": [k]})
    return out


def _overlap(a, b) -> bool:
    return not (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])


def check(block: dict, pal: dict | None = None) -> list[str]:
    """Why this slide cannot be drawn on its grid ([] = it can). ``pal``: the deck's palette (fills checked)."""
    parts = block.get("parts") or []
    if not any(p.get("box") for p in parts):
        return ["no box"]
    why: list[str] = []
    for p in parts:
        if not p.get("box"):
            why.append(f"{p.get('t')} without a box")
        elif p.get("t") not in PARTS:
            why.append(f"{p.get('t')} cannot sit in a box")
    cs = cells(block)
    for i, c in enumerate(cs):
        b = c["box"]
        if b[0] + b[2] - 1 > COLS or b[1] + b[3] - 1 > ROWS:
            why.append(f"cell {i + 1} outside the grid")
        for p in c["parts"]:
            mw, mh = MIN.get(p.get("t"), (2, 1))
            if b[2] < mw or b[3] < mh:
                why.append(f"cell {i + 1}: {p.get('t')} smaller than {mw}x{mh}")
        visual = [p for p in c["parts"] if p.get("t") not in TEXTUAL]
        if visual and len(c["parts"]) > 1:
            why.append(f"cell {i + 1}: a {visual[0].get('t')} shares its box")
        if not visual:
            _, ok = fit(c["parts"], b, c["fill"])
            if not ok:
                why.append(f"cell {i + 1}: text overflows its box")
        if c["fill"] and pal is not None and ink_on(c["fill"], pal) is None:
            why.append(f"cell {i + 1}: no text colour reads on its fill")
        for j in range(i):
            if _overlap(cs[j]["box"], b):
                why.append(f"cells {j + 1} and {i + 1} overlap")
    return why


def ok(block: dict, pal: dict | None = None) -> bool:
    return block.get("layout") == "grid" and not check(block, pal)


def strip(block: dict) -> None:
    """The slide back to a fixed layout: boxes and fills removed, ``layouts.pick`` decides."""
    for p in block.get("parts") or []:
        p.pop("box", None)
        p.pop("fill", None)
    if block.get("layout") == "grid":
        block.pop("layout", None)


def settle(block: dict, pal: dict | None = None, repairs: list[str] | None = None) -> bool:
    """A slide the model composed: kept on its grid when it passes ``check``, else drawn with a fixed layout (the
    reasons in ``repairs``). Returns whether it stays a grid slide."""
    if not any(p.get("box") for p in block.get("parts") or []):
        if block.get("layout") == "grid":
            block.pop("layout", None)
        return False
    why = check(block, pal)
    if why:
        if repairs is not None:
            repairs.append(f"grid slide '{str(block.get('title') or '')[:40]}' drawn with a fixed layout: "
                           + "; ".join(why[:3]))  # fmt: skip
        strip(block)
        return False
    block["layout"] = "grid"
    return True


def plan(block: dict, pal: dict) -> list[dict]:
    """What the preview and the .pptx draw for a grid slide: per cell its rectangle, fill, text colour and sizes
    (the shared fixture compares this, field for field, with canvas-grid.js)."""
    out = []
    for c in cells(block):
        x, y, w, h = rect(c["box"])
        kinds = [p.get("t") for p in c["parts"]]
        cell = {"box": c["box"], "rect": [x, y, w, h], "fill": c["fill"], "ink": ink_on(c["fill"], pal),
                "kinds": kinds}  # fmt: skip
        if kinds[0] == "kpi":
            cell["sizes"] = list(kpi_sizes(c["parts"][0], c["box"], c["fill"]))
        elif kinds[0] == "table":
            cell["size"] = table_size(c["parts"][0], c["box"])
        elif kinds[0] in TEXTUAL:
            cell["size"] = fit(c["parts"], c["box"], c["fill"])[0]
        out.append(cell)
    return out
