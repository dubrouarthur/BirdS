"""Local redraw geometry for a separate, unsigned PDF, in top-left PDF points.

Keep the content stream order. In particular a horizontal sweep would interleave
adjacent columns and separate a person's name from the title above it.
"""

from __future__ import annotations

import math
from dataclasses import replace

from .pdf_layout import Block, Page

Box = tuple[float, float, float, float]


def _intersects(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _obstacles(page: Page) -> list[Box]:
    return list(dict.fromkeys([*page.protected, *page.signatures]))


def _check(page: Page, boxes: list[Box]) -> None:
    obstacles = _obstacles(page)
    for box in boxes:
        if (not all(map(math.isfinite, box)) or not 0 <= box[0] < box[2] <= page.width
                or not 0 <= box[1] < box[3] <= page.height):
            raise ValueError("invalid PDF segment geometry")
        if any(_intersects(box, other) for other in obstacles):
            # Never silently discard a line hidden by a widget or merged into a
            # neighbouring column. A reconstruction would be ambiguous.
            raise ValueError("overlapping PDF segments or protected artwork")
        obstacles.append(box)


def _flush_right(b: Block, others: list[Block]) -> bool:
    # A note may have a common right edge well inside the page, e.g. beside a
    # barcode. Require three distinct baselines with ragged left edges. Do not
    # reclassify justified body paragraphs or a page-centred heading.
    if b.align != "left" or b.lines != 1:
        return False
    local = [c for c in others if c.lines == 1 and abs(c.size - b.size) < .1
             and abs(c.x1 - b.x1) < .25 * b.size and abs(c.baseline - b.baseline) <= 4 * b.size]
    return (len({round(c.baseline, 1) for c in local}) >= 3
            and max(c.x0 for c in local) - min(c.x0 for c in local) > b.size)


def blocks(page: Page) -> list[Block]:
    """All useful text, including numbers. Only designated artwork stays in the background."""
    art = set(page.protected).difference(page.signatures)
    rows = [b for b in page.blocks if not (b.box in art and (
        (len(b.text.strip()) == 1 and b.size >= 20) or b.y1 - b.y0 > 2 * b.size))]
    _check(page, [b.box for b in rows])
    notes = [b for b in rows if _flush_right(b, rows)]
    # A final note can be split across two fonts on one baseline. Preserve
    # both runs and anchor the leading fragment immediately before its suffix.
    return [replace(b, align="right") if (b in notes or any(
        abs(b.baseline - c.baseline) < .1 * b.size and 0 <= c.x0 - b.x1 < .5 * b.size
        for c in notes)) else b for b in rows]


def _split(left: Block, right: Block) -> tuple[float, float]:
    """Divide a horizontal gap, leaving the neighbouring column's leading edge intact."""
    gap = right.x0 - left.x1
    gutter = min(gap * .4, .45 * min(left.size, right.size))
    free = gap - gutter
    if left.align == right.align == "left":
        extra = free
    elif left.align == right.align == "right":
        extra = 0
    elif left.text.isdecimal():
        extra = min(free / 2, left.size)
    elif right.text.isdecimal():
        extra = max(free / 2, free - right.size)
    else:
        extra = free / 2
    return left.x1 + extra, right.x0 - (free - extra)


def _widths(page: Page, rows: list[Block]) -> list[tuple[float, float]]:
    # Infer the outer margins from content, but a page containing only a
    # single short label must still have room for a longer translation.
    margin = min(page.width * .1, min(b.x0 for b in rows), page.width - max(b.x1 for b in rows))
    rights = [page.width - margin for _ in rows]
    lefts = [margin for _ in rows]
    columns = []
    protected = _obstacles(page)
    for i, left in enumerate(rows):
        next_edge = None
        for j, right in enumerate(rows):
            if left.x1 > right.x0 or left.y0 >= right.y1 or right.y0 >= left.y1:
                continue
            end, start = _split(left, right)
            rights[i] = min(rights[i], end)
            lefts[j] = max(lefts[j], start)
            if left.align == right.align == "left" and right.x0 - left.x0 >= 6 * left.size:
                next_edge = min(next_edge or right.x0, right.x0)
        if next_edge is not None:
            columns.append((left, next_edge))
        for x0, y0, x1, y1 in protected:
            if left.y0 < y1 and y0 < left.y1:
                if left.x1 <= x0:
                    rights[i] = min(rights[i], max(left.x1, x0 - 1))
                elif x1 <= left.x0:
                    lefts[i] = max(lefts[i], min(left.x0, x1 + 1))
    widths = []
    for i, b in enumerate(rows):
        left, right = lefts[i], rights[i]
        if b.align == "left":
            # Neighbouring columns can finish on different rows. Carry their
            # gutter over short holes, never across a full-width paragraph.
            for ref, edge in columns:
                if page.illustrated and b.reach and b.size > 1.25 * ref.size:
                    continue  # a slide's title over its columns: the picture says how far it may run
                if (b.x1 <= edge and abs(b.x0 - ref.x0) < .5 * b.size
                        and max(b.y0 - ref.y1, ref.y0 - b.y1) <= 5 * b.size):
                    right = min(right, max(b.x1, edge - .45 * b.size))
            left = b.x0
        elif b.align == "right":
            right = b.x1
        widths.append((min(left, b.x0), max(right, b.x1)))
    return widths


def zones(page: Page) -> list[Box]:
    """Available rectangles in blocks(page) order. Preserve the source anchors when drawing."""
    rows = blocks(page)
    if not rows:
        return []
    widths = _widths(page, rows)
    protected = _obstacles(page)
    result = []
    for i, (b, (x0, x1)) in enumerate(zip(rows, widths, strict=True)):
        # Share the vertical whitespace only after allocating widths. Blocks
        # that were diagonal neighbours may now span the same horizontal range.
        top, bottom = max(0., b.y0 - .45 * b.size), min(page.height, b.y1 + 2 * b.leading)
        for j, (other, (left, right)) in enumerate(zip(rows, widths, strict=True)):
            if i == j or left >= x1 or right <= x0:
                continue
            if other.y1 <= b.y0:
                top = max(top, (other.y1 + b.y0) / 2)
            elif b.y1 <= other.y0:
                bottom = min(bottom, (b.y1 + other.y0) / 2)
        for left, y0, right, y1 in protected:
            if left < x1 and right > x0:
                if y1 <= b.y0:
                    top = max(top, min(b.y0, y1 + 1))
                if b.y1 <= y0:
                    bottom = min(bottom, max(b.y1, y0 - 1))
        if page.illustrated:
            # Empty space on a page of artwork can contain a map or photo.
            # Stay anchored within the original column, even on sparse pages.
            # Only where the picture itself is an even surface (a slide's background, the inside
            # of a card) may a longer translation run on, up to the edge found there.
            x0 = max(x0, b.back if b.back is not None else b.x0 - .35 * b.size)
            x1 = min(x1, max(b.x1 + .85 * b.size, b.reach or 0))
            top = max(top, b.y0 - .32 * b.size)
            bottom = min(bottom, max(b.y1 + .35 * b.size, b.drop or 0))
        result.append((x0, top, x1, bottom))
    _check(page, result)
    return result
