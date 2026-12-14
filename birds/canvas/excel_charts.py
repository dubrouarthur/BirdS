"""One native chart vocabulary for Excel edits. Import openpyxl only when editing a workbook."""

from __future__ import annotations

# Old saved edits call vertical columns "bar" and horizontal bars "hbar".
# Book.chart has always used "column" and "bar" respectively.
ALIASES = {"bar": "column", "hbar": "bar", "donut": "doughnut"}
KINDS = ("column", "bar", "hbar", "line", "pie", "donut", "doughnut", "stacked", "area", "stacked_area",
         "percent_area", "stacked_bar", "percent_bar", "percent_column", "radar", "radar_filled",
         "scatter", "bubble", "combo")
XY = ("scatter", "bubble")


def build(ws, kind, top, last, columns, title):
    """The first column holds labels or actual numeric X. Bubble has exactly one Y and one size column."""
    from .birdsheet import BookError, native_chart

    if kind not in KINDS:
        raise BookError(f"unknown Excel chart type {kind!r}")
    if not 2 <= len(columns) <= 61 or not 1 <= last - top <= 2_000:
        raise BookError("use 2 to 61 columns and 1 to 2000 data rows")
    if kind == "bubble" and len(columns) != 3:
        raise BookError("bubble needs exactly three numeric columns: X, Y, positive size")
    sizes = [columns[-1]] if kind == "bubble" else []
    ys = columns[1:-1] if sizes else columns[1:]
    return native_chart(ws, ALIASES.get(kind, kind), top, last, columns[0], ys, title=title, sizes=sizes)


def from_ranges(kind, spans, categories, title):
    """For Office edits the ranges may include their headers or start on the first observation."""
    from .birdsheet import BookError

    ws, _, first, _, last = spans[0]
    if any(sh is not ws or low != first or high != last for sh, _, low, _, high in spans):
        raise BookError("use aligned columns of the same sheet")
    if sum(c2 - c1 + 1 for _, c1, _, c2, _ in spans) > 61 or last - first > 2_000:
        raise BookError("use up to 61 columns and 2000 data rows")
    cols = [col for _, left, _, right, _ in spans for col in range(left, right + 1)]

    def label(row, col):
        cell = ws.cell(row, col)
        return cell.data_type == "s" and bool(cell.value)

    # A title row must name all numeric series, never infer it from labels in X alone.
    if first < last and all(label(first, col) for col in cols):
        first += 1
    if categories:
        sh, c1, r1, c2, r2 = categories
        if sh is not ws or c1 != c2 or r1 not in (first, first - 1) or r2 != last or c1 in cols:
            raise BookError("categories must be one aligned column outside the values")
        cols.insert(0, c1)
    elif kind not in XY and cols[0] > 1 and not label(first, cols[0]) and all(
            label(row, cols[0] - 1) for row in range(first, last + 1)):
        # When only the numbers were supplied, keep their adjacent row labels.
        cols.insert(0, cols[0] - 1)
    return build(ws, kind, first - 1, last, cols, title)
