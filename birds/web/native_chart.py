"""Small, read-only previews from the values already saved in a slide chart.

Never follow formulas, workbook links or relationships. Unsupported and ambiguous
plots keep their original shape in the editor and their native data in the file.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_KINDS = {C + kind + "Chart": kind for kind in ("line", "pie", "doughnut", "area", "radar", "scatter", "bubble")}
_MAX_POINTS = 64
_MAX_SERIES = 8


def _attr(node, tag, default=None):
    child = node.find(C + tag)
    return default if child is None else child.get("val", default)


def _label(raw):
    if len(raw) > 160:
        raise ValueError("long chart label")
    return " ".join(raw.split())


def _index(raw):
    if not raw or not re.fullmatch(r"[0-9]{1,3}", raw):
        raise ValueError("invalid chart index")
    return int(raw)


def _number(raw):
    if len(raw) > 48 or not re.fullmatch(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[Ee][+-]?[0-9]{1,3})?", raw):
        raise ValueError("invalid chart number")
    value = float(raw)
    # Reserve headroom for the renderer to aggregate or rescale points and
    # distinguish genuine zeros from underflow during conversion to a double.
    if value == 0 and re.search("[1-9]", raw.lower().partition("e")[0]):
        raise ValueError("chart number underflow")
    if value and not 1e-100 <= abs(value) <= 1e100:
        raise ValueError("chart number out of bounds")
    return value


def _points(node, *, numeric):
    """Return values by original point index. A missing point is never zero."""
    if node is None:
        raise ValueError("missing series data")
    paths = [C + "numLit", f"{C}numRef/{C}numCache"]
    if not numeric:
        paths.extend([C + "strLit", f"{C}strRef/{C}strCache"])
    cache, = (found for path in paths for found in node.iterfind(path))
    count = _index(_attr(cache, "ptCount")) if cache.find(C + "ptCount") is not None else None
    if count is not None and not 1 <= count <= _MAX_POINTS:
        raise ValueError("oversized chart")
    seen = {}
    for point in cache.iterfind(C + "pt"):
        idx = _index(point.get("idx"))
        if idx >= (count or _MAX_POINTS) or idx in seen:
            raise ValueError("out-of-bounds or duplicate chart point")
        raw = point.findtext(C + "v", "").strip()
        if numeric:
            seen[idx] = _number(raw) if raw else None
        else:
            seen[idx] = _label(raw)
    size = count or max(seen) + 1
    return [seen.get(i, None if numeric else "") for i in range(size)], cache.findtext(C + "formatCode", "")


def _text(node):
    if node is None:
        return ""
    if node.find(C + "rich") is not None:
        paragraphs = node.iterfind(f"{C}rich/{A}p")
        return _label(" ".join("".join(t.text or "" for t in p.iterfind(f"{A}r/{A}t")) for p in paragraphs))
    if node.find(C + "v") is not None:
        return _label(node.findtext(C + "v", ""))
    if node.find(f"{C}strRef/{C}strCache") is not None:
        labels, _ = _points(node, numeric=False)
        return labels[0] if len(labels) == 1 else ""
    return ""


def _colour(node, palette):
    for path in (C + "spPr", f"{C}spPr/{A}ln", f"{C}marker/{C}spPr"):
        fill = node.find(f"{path}/{A}solidFill")
        if fill is None or len(fill) != 1:
            continue
        source = fill[0]
        if any(mod.tag != A + "alpha" or mod.get("val") == "0" for mod in source):
            continue
        code = source.get("val", "")
        if source.tag == A + "srgbClr":
            color = "#" + code
        elif source.tag == A + "schemeClr":
            color = palette.get(code, "")
        else:
            continue
        if isinstance(color, str) and re.fullmatch("#[0-9a-fA-F]{6}", color):
            return color
    return None


def _paint(node, series, palette):
    color = _colour(node, palette)
    if color:
        series["color"] = color
    if node.find(C + "dPt") is None:
        return
    colors = [color] * len(series["values"])
    for point in node.iterfind(C + "dPt"):
        idx = _index(_attr(point, "idx"))
        if idx >= len(colors):
            raise ValueError("invalid point style")
        colors[idx] = _colour(point, palette) or color
    if all(colors):
        series["colors"] = colors


def _categories(node, xml, area):
    labels, fmt = _points(node, numeric=False)
    if area.find(C + "dateAx") is not None:
        # Office stores dates as serial days. Bird uses this for non-consecutive years.
        mac = _attr(xml, "date1904") in ("1", "true")
        origin = date(1904, 1, 1) if mac else date(1899, 12, 30)
        dates = []
        for label in labels:
            day = _number(label)
            if not day.is_integer() or (not mac and day == 60):
                raise ValueError("unsupported date")
            value = origin + timedelta(days=int(day) + int(not mac and day < 60))
            dates.append(str(value.year) if fmt.lower() == "yyyy" else value.isoformat())
        labels = dates
    return labels


def _format(spec, formats):
    if len(formats) != 1:
        return
    code = formats.pop()
    # Excel multiplies by 100 for 0.0%, but Bird's 0.0 "%" uses literal points.
    if re.fullmatch(r"[#0., ]+%", code):
        spec["format"] = "percent"
    elif match := re.fullmatch(r'[#0., ]*[0#] *"([^"]{1,24})"', code):
        spec["unit"] = match[1]


def chart_spec(xml, palette) -> dict | None:
    """Read exactly one native plot. Fall back rather than present partial data."""
    if xml is None or xml.tag != C + "chartSpace":
        return None
    chart = xml.find(C + "chart")
    area = xml.find(f"{C}chart/{C}plotArea")
    if area is None:
        return None
    try:
        plot, = (child for child in area if isinstance(child.tag, str) and child.tag.endswith("Chart"))
        kind = _KINDS.get(plot.tag)
        if plot.tag == C + "barChart":
            kind = {"col": "column", "bar": "bar"}.get(_attr(plot, "barDir"))
        nodes = plot.findall(C + "ser")
        ring = kind in ("pie", "doughnut")
        xy = kind in ("scatter", "bubble")
        if not kind or not 1 <= len(nodes) <= _MAX_SERIES or (ring and len(nodes) != 1):
            return None
        if all(node.find(C + "order") is not None for node in nodes):
            nodes.sort(key=lambda node: _index(_attr(node, "order")))
            if len({_index(_attr(node, "order")) for node in nodes}) != len(nodes):
                return None
        spec = {"kind": kind, "series": [], "legend": chart.find(C + "legend") is not None}
        if area.find(C + "dTable") is not None:
            spec["dataTable"] = True
        if title := _text(chart.find(f"{C}title/{C}tx")):
            spec["title"] = title
        grouping = _attr(plot, "grouping")
        if grouping not in (None, "standard", "clustered", "stacked", "percentStacked"):
            return None
        if grouping in ("stacked", "percentStacked"):
            spec["stacked"] = True
        if grouping == "percentStacked":
            spec["percent"] = True
        formats = set()
        labels = None
        for node in nodes:
            values, code = _points(node.find(C + ("yVal" if xy else "val")), numeric=True)
            numbers = [n for n in values if n is not None]
            if not numbers or (ring and (min(numbers) < 0 or not max(numbers))):
                return None
            series = {"name": _text(node.find(C + "tx")), "values": values}
            formats.add(code)
            if xy:
                if None in values:
                    return None
                for key, source in (("x", "xVal"), ("sizes", "bubbleSize")):
                    if key == "sizes" and kind != "bubble":
                        continue
                    points, _ = _points(node.find(C + source), numeric=True)
                    if len(points) != len(values) or None in points or (key == "sizes" and min(points) <= 0):
                        return None
                    series[key] = points
            elif node.find(C + "cat") is not None:
                categories = _categories(node.find(C + "cat"), xml, area)
                if labels is not None and labels != categories:
                    return None
                labels = categories
            _paint(node, series, palette)
            spec["series"].append(series)
        if not xy:
            labels = labels or [""] * len(spec["series"][0]["values"])
            if any(len(s["values"]) != len(labels) for s in spec["series"]):
                return None
        if kind == "line" and area.find(C + "dateAx") is not None and all(re.fullmatch(r"[0-9]{4}", x) for x in labels):
            years = [int(year) for year in labels]
            if len(set(years)) != len(years):
                return None
            for series in spec["series"]:
                series["x"] = years
        spec["labels"] = labels or []
        if not xy and not spec.get("percent") and formats <= {"", "General"}:
            axis = area.find(f"{C}valAx/{C}numFmt")
            if axis is not None:
                formats = {axis.get("formatCode", "")}
        _format(spec, formats)
        return spec
    except (ValueError, OverflowError):
        return None
