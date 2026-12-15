"""Use the native slide editor's checked chart sources for chat edits.

A point has two copies: a numeric cell in the embedded spreadsheet and a
cached value used by the presentation reader. A script can change only one.
Compare both with the original before propagating a change in either direction.
"""
from __future__ import annotations

import io
import re
import zipfile
from collections import Counter

from lxml.etree import XMLSyntaxError

from birds.web import native_slides as slides
from birds.web.native_chart_edit import C, ChartEdits, ChartValues, R, Source, _fits

_ERRORS = (ValueError, KeyError, TypeError, IndexError, ArithmeticError, XMLSyntaxError, zipfile.BadZipFile)


def _sources(data: bytes, slide=None, *, compare=False) -> dict[str, Source]:
    """Only direct chart references with unique, unambiguous ids are writable."""
    found = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if not any(k.startswith("ppt/charts/") for k in z.NameToInfo):
                return {}
            if len(z.NameToInfo) != len(z.infolist()):
                return {}
            writer = ChartEdits(z, {}, {})
            _, names = slides._slides(z)
            for i, name in enumerate(names, 1):
                rels = slides._relationships(name)
                if (slide is not None and slide != i) or rels not in z.NameToInfo:
                    continue
                links = {r.get("Id"): r for r in slides._xml(z, rels) if r.get("Type") == R[1:-1] + "/chart"}
                if not links:
                    continue
                root = slides._xml(z, name)
                counts = Counter(n.get("id") for n in root.iter(slides.P + "cNvPr"))
                for shape in root.iter(slides.P + "graphicFrame"):
                    desc = shape.find(f"{slides.P}nvGraphicFramePr/{slides.P}cNvPr")
                    chart = shape.find(f"{slides.GRAPHIC}/{C}chart")
                    ident = desc.get("id", "") if desc is not None else ""
                    if chart is None or not re.fullmatch(r"[1-9][0-9]{0,9}", ident) or counts[ident] != 1:
                        continue
                    link = links.get(chart.get(R + "id"))
                    if link is not None and (source := writer.source(name, shape, link, compare=compare)):
                        found[f"s{i}.{ident}"] = source
    except _ERRORS:
        return {}  # Unsupported packages are still readable by the normal slide map.
    return found


def _points(source):
    for series, row in zip(source.spec["series"], source.rows, strict=True):
        for label, (pt, cell) in zip(source.spec["labels"], row, strict=True):
            yield cell.getparent().get("r"), series["name"], label, float(pt.text), float(cell.text)


def values(data, slide=None):
    """Include checked cell addresses in read_file and in the before/after diff."""
    return {oid: {address: f"{series} · {label} = {shown:.15g}" for address, series, label, shown, _ in _points(src)}
            for oid, src in _sources(data, slide).items()}


def _save(data, changes, expected):
    if not changes:
        return data
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        result = slides._save(z, changes)
    checked = _sources(result)
    for oid, matrix in expected.items():
        if oid not in checked or [s["values"] for s in checked[oid].spec["series"]] != matrix:
            raise ValueError(f"{oid}: chart and workbook do not agree after saving")
    return result


def edit(data, ops, log):
    """A chart uses its original shape id and its workbook's real numeric cell addresses."""
    sources = _sources(data)
    expected, changes = {}, {}
    for op in ops:
        oid, _, key = op["id"].partition("!")
        source = sources.get(oid)
        if source is not None and set(op) == {"op", "id", "value"}:
            cells = {cell.getparent().get("r"): (r, c) for r, row in enumerate(source.rows)
                     for c, (_, cell) in enumerate(row)}
            if key in cells:
                r, c = cells[key]
                matrix = expected.setdefault(oid, [s["values"][:] for s in source.spec["series"]])
                matrix[r][c] = op["value"]
                log.append(f"set_value {op['id']}")
                continue
        log.append(f"refused set_value on {op['id']}: use a numeric point id shown by read_file")
    for oid, matrix in expected.items():
        try:
            sources[oid].write(matrix, changes)
        except ChartValues:
            raise ValueError(f"{oid}: specify numbers within the chart axis limits") from None
    return _save(data, changes, expected)


def reconcile(before, after):
    """Repair a one-sided script edit only when the original proves which side changed."""
    expected, changes = {}, {}
    original = None
    for oid, source in _sources(after, compare=True).items():
        if (all(shown == value for _, _, _, shown, value in _points(source))
                and _fits([s["values"] for s in source.spec["series"]], source.spec, source.bounds)):
            continue
        if original is None:
            original = _sources(before, compare=True)
        prior = original.get(oid)
        if not prior or (prior.path, prior.book_path) != (source.path, source.book_path):
            raise ValueError(f"{oid}: chart and workbook disagree without a verified original")
        previous_points = list(_points(prior))
        if prior.bounds == source.bounds and previous_points == list(_points(source)):
            # An unrelated script edit must not block on or silently repair an existing mismatch.
            continue
        if any(shown != value for _, _, _, shown, value in previous_points):
            raise ValueError(f"{oid}: conflicting changes to a chart that already disagreed with its workbook")
        old = {(addr, series, label): value for addr, series, label, value, _ in previous_points}
        matrix = []
        for series, row in zip(source.spec["series"], source.rows, strict=True):
            points = []
            for label, (pt, cell) in zip(source.spec["labels"], row, strict=True):
                key = cell.getparent().get("r")
                shown, value = float(pt.text), float(cell.text)
                previous = old.get((key, series["name"], label))
                if shown != value and previous not in (shown, value):
                    raise ValueError(f"{oid}!{key}: conflicting changes to chart and embedded workbook")
                points.append(value if shown == previous else shown)
            matrix.append(points)
        try:
            source.write(matrix, changes)
        except ChartValues:
            raise ValueError(f"{oid}: the new values do not fit the chart axis limits") from None
        expected[oid] = matrix
    return _save(after, changes, expected)
