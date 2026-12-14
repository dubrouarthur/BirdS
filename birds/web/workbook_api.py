"""Workbook routes (the « Classeur » module, birds/harness/workbook): open the user's workbook, read a window of a
sheet (virtual scroll), apply a patch (or preview it), export the new version. No model is called.

Stateless like the data card's routes: the browser sends the file it keeps (IndexedDB, this device only) and the
patch log of the conversation; the server replays it in a temporary directory, answers and deletes everything.
Nothing is stored server-side, and Bird local works the same way.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import os
import shutil
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, Field

MAX_TEXT = 8_000_000  # characters of a CSV
# base64 characters of an .xlsx / .xlsm: about 2 MB online (the attachment limit), 20 MB with Bird local
MAX_B64 = int(os.environ.get("BIRD_WORKBOOK_MAX_B64", "2800000"))
MAX_ROWS_WINDOW = 500
MAX_COLS_WINDOW = 120
SNAPSHOT_ROWS = 120


class WbBody(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=max(MAX_TEXT, MAX_B64))
    encoding: Literal["text", "base64"] = "text"
    lang: Literal["fr", "en"] = "fr"
    patches: list[dict] = Field(default_factory=list, max_length=200)
    sheet: str | None = Field(default=None, max_length=64)
    r0: int = Field(default=1, ge=1, le=1_048_576)
    r1: int = Field(default=SNAPSHOT_ROWS, ge=1, le=1_048_576)
    patch: dict | None = None
    dry_run: bool = False
    quick: bool = False
    confirmed: bool = False
    fmt: Literal["xlsx", "csv"] = "xlsx"


def _workspace(body: WbBody, api_error) -> tuple[Path, Path]:
    from .backends import sanitize_filename

    name = sanitize_filename(body.name)
    low = name.lower()
    if body.encoding == "base64":
        from birds.harness.workbook import WORKBOOK_EXT

        if not low.endswith(WORKBOOK_EXT):
            raise api_error(415, "workbook_type", "only .xls, .xlsx or .xlsm workbooks are sent as binary")
        if len(body.content) > MAX_B64:
            raise api_error(413, "workbook_too_large", "this workbook is too large for Bird online")
        try:
            raw = base64.b64decode(body.content, validate=True)
        except (binascii.Error, ValueError):
            raise api_error(422, "attachment_invalid", "the file is not valid base64") from None
    else:
        if not low.endswith((".csv", ".tsv", ".tab", ".txt")):
            raise api_error(415, "workbook_type", "this file is not a table")
        if len(body.content) > MAX_TEXT:
            raise api_error(413, "workbook_too_large", "this table is too large")
        raw = body.content.encode("utf-8")
        if low.endswith(".txt"):
            name = name[:-4] + ".csv"
    tmp = Path(tempfile.mkdtemp(prefix="bird-wb-"))
    path = tmp / name
    path.write_bytes(raw)
    return tmp, path


def _state(body: WbBody, api_error, *, recovery=False, grid=False):
    from birds.harness.workbook import hooks as H
    from birds.harness.workbook.model import WorkbookError

    tmp, path = _workspace(body, api_error)
    try:
        if grid and not body.patches:
            from . import workbook_window

            view = workbook_window.read(path, body.r0, min(body.r1, body.r0 + MAX_ROWS_WINDOW - 1))
            if view is not None:
                return tmp, view, ""
        st, err = H.load(path, path.name, body.patches, body.lang)
    except WorkbookError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise api_error(422, "workbook_unreadable", str(e)) from None
    except Exception as e:  # noqa: BLE001 - a damaged file (zip check, parser)
        shutil.rmtree(tmp, ignore_errors=True)
        raise api_error(422, "workbook_unreadable", f"this workbook cannot be read ({type(e).__name__})") from None
    if err and not recovery:
        shutil.rmtree(tmp, ignore_errors=True)
        raise api_error(409, "workbook_history", H.HISTORY_ERROR[body.lang])
    return tmp, st, H.HISTORY_ERROR[body.lang] if err else ""


def _flags(book, sheet: str, r: int, c: int, v, raw) -> str:
    from birds.harness.workbook import values as V

    f = ""
    if isinstance(raw, str) and raw.startswith("=") and len(raw) > 1:
        f += "f"
        if (book.sheet_name(sheet), r, c) in book.engine.unchecked:
            f += "u"
    if isinstance(v, V.XLError):
        f += "e"
    elif isinstance(v, int | float) and not isinstance(v, bool) or hasattr(v, "year"):
        f += "n"
    if (r, c) in book.sheet(sheet).bold:
        f += "b"
    return f


def window(st, sheet: str, r0: int, r1: int, lang: str) -> dict:
    """The cells of rows r0..r1 of ``sheet``: [c, display text, flags, edit text] per filled cell."""
    from birds.harness.workbook.formula import to_display
    from birds.harness.workbook.numfmt import render

    book = st.book
    s = book.sheet(sheet)
    r1 = min(r1, max(s.max_row, 1) + 20, r0 + MAX_ROWS_WINDOW - 1)
    by_row: dict[int, list] = {}
    for (r, c), raw in s.cells.items():
        if r0 <= r <= r1 and c <= MAX_COLS_WINDOW:
            v = book.value(s.name, r, c)
            text = render(v, s.fmts.get((r, c), "General"), lang)
            if isinstance(raw, str) and raw.startswith("="):
                edit = to_display(raw, lang)
            elif hasattr(raw, "year"):
                edit = raw.strftime("%d/%m/%Y") if lang != "en" else raw.strftime("%Y-%m-%d")
            elif isinstance(raw, float | int) and not isinstance(raw, bool):
                edit = render(raw, "General", lang)
            else:
                edit = text
            cell = [c, text, _flags(book, s.name, r, c, v, raw)]
            if edit != text:
                cell.append(edit)
            by_row.setdefault(r, []).append(cell)
    rows = [{"r": r, "cells": sorted(by_row[r])} for r in sorted(by_row)]
    return {"sheet": s.name, "r0": r0, "r1": r1, "rows": rows, "styles": styles(st, s.name, r0, r1)}


def _rgb(color) -> str | None:
    """« #1F4E79 » for a colour stored as RGB in the file; a theme or indexed colour is not guessed (None)."""
    v = getattr(color, "rgb", None) if getattr(color, "type", None) == "rgb" else None
    if isinstance(v, str) and len(v) in (6, 8) and all(ch in "0123456789abcdefABCDEF" for ch in v):
        return "#" + v[-6:].upper()
    return None


def styles(st, sheet: str, r0: int, r1: int) -> list[list]:
    """The look of the cells of rows r0..r1, read in the file itself: [r, c, {b, i, u, fg, bg, al, w, nf}] for each
    cell that is not plain (bold, italic, underline, text colour, fill, horizontal alignment, wrap, number format).
    An empty cell with a fill is listed too: the grid draws what Excel would."""
    ws = st.wb[sheet]
    out: list[list] = []
    for (r, c), cell in ws._cells.items():
        if not (r0 <= r <= r1 and c <= MAX_COLS_WINDOW and cell.has_style):
            continue
        d: dict = {}
        font, fill, al = cell.font, cell.fill, cell.alignment
        if font is not None:
            if font.bold:
                d["b"] = 1
            if font.italic:
                d["i"] = 1
            if font.underline:
                d["u"] = 1
            fg = _rgb(font.color) if font.color is not None else None
            if fg and fg != "#000000":
                d["fg"] = fg
        if fill is not None and fill.fill_type == "solid":
            bg = _rgb(fill.fgColor)
            if bg:
                d["bg"] = bg
        if al is not None:
            if al.horizontal in ("left", "center", "right"):
                d["al"] = al.horizontal[0]
            if al.wrap_text:
                d["w"] = 1
        if cell.number_format and cell.number_format != "General":
            d["nf"] = cell.number_format
        if d:
            out.append([r, c, d])
    out.sort(key=lambda x: (x[0], x[1]))
    return out


MAX_CHARTS = 8
MAX_CHART_POINTS = 200


def _chart_title(ch, st=None, lang="fr") -> str:
    t = getattr(ch, "title", None)
    if isinstance(t, str):
        return t[:120]
    if st is not None:
        ref = _chart_ref(st, getattr(getattr(getattr(t, "tx", None), "strRef", None), "f", None))
        if ref and ref.size == 1:
            return str(st.book.display(ref.sheet, ref.r0, ref.c0, lang) or "")[:120]
    try:
        return "".join(r.t or "" for p in t.tx.rich.p for r in (p.r or []))[:120]
    except AttributeError:
        return ""


def _chart_ref(st, f: str | None):
    """« 'Ventes'!$D$4:$D$15 » → an Area of a real sheet, or None."""
    from birds.harness.workbook.refs import RefError, parse_area

    if not f:
        return None
    try:
        # parse_area accepts absolute A1 references. Removing every '$' would change a sheet name.
        a = parse_area(f)
    except (RefError, ValueError):
        return None
    if not a.sheet or not st.book.has_sheet(a.sheet) or a.size > MAX_CHART_POINTS * 2:
        return None
    return a


def _chart_array(st, data, refs):
    ref = _chart_ref(st, getattr(getattr(data, "numRef", None), "f", None))
    if ref is None or min(ref.rows, ref.cols) != 1 or ref.size > MAX_CHART_POINTS:
        raise ValueError("unresolved or oversized chart range")
    refs.append(ref.text())
    values = [st.book.value(ref.sheet, r, c) for r, c in ref.cells()]
    return [float(v) if type(v) in (float, int) and math.isfinite(v) else None for v in values]


def _chart_name(st, sr, lang, n):
    tx = sr.tx
    ref = _chart_ref(st, getattr(getattr(tx, "strRef", None), "f", None))
    name = st.book.display(ref.sheet, ref.r0, ref.c0, lang) if ref else getattr(tx, "v", None)
    return str(name or f"{'Série' if lang != 'en' else 'Series'} {n}")[:60]


def _points_spec(st, ch, lang, kind, refs):
    """XY coordinates are cell values, never a sequence of category numbers."""
    from birds.harness.analysis.charts import normalize_spec

    points, groups, names = [], [], []
    for group, sr in enumerate(ch.series):
        name = _chart_name(st, sr, lang, group + 1)
        names.append({"name": name, "values": []})
        xs = _chart_array(st, sr.xVal, refs)
        ys = _chart_array(st, sr.yVal, refs)
        sizes = _chart_array(st, sr.bubbleSize, refs) if kind == "bubble" else [None] * len(xs)
        for i, (x, y, size) in enumerate(zip(xs, ys, sizes, strict=True), 1):
            if x is None or y is None or (kind == "bubble" and (size is None or size <= 0)):
                continue
            points.append([f"{name} · {i}", x, y, size])
            groups.append(group)
    if not points:
        raise ValueError("no numeric coordinates")
    axes = [_chart_title(axis, st, lang) for axis in (ch.x_axis, ch.y_axis)]
    spec = normalize_spec({"title": _chart_title(ch, st, lang), "type": kind, "points": points,
                           "axes": axes if any(axes) else []}, lang)
    spec.update(pointSeries=groups, series=names, alts=[kind])
    spec["columns"][1:3] = [axes[0] or "x", axes[1] or "y"]
    if kind == "bubble":
        spec["columns"].append("Taille" if lang == "fr" else "Size")
    spec["rows"] = [p if kind == "bubble" else p[:3] for p in spec["points"]]
    return spec


def _workbook_chart(st, ch, lang, refs):
    """Resolve the actual chart, including the second plot of a mixed chart.

    Reject data we cannot represent faithfully instead of showing the first
    plot only, or an arbitrary column chart in place of a different type.
    """
    from birds.harness.analysis.charts import normalize_spec

    plots = ch._charts
    tags = [p.tagname for p in plots]
    if not 1 <= sum(len(p.series) for p in plots) <= 6:
        raise ValueError("unsupported series count")
    grouping = getattr(ch, "grouping", "")
    stacked = grouping in ("stacked", "percentStacked")
    if len(plots) > 1:
        if tags != ["barChart", "lineChart"] or ch.type != "col" or stacked:
            raise ValueError("unsupported chart combination")
        kind = "combo"
    elif ch.tagname in ("scatterChart", "bubbleChart"):
        return _points_spec(st, ch, lang, "bubble" if ch.tagname == "bubbleChart" else "scatter", refs)
    elif ch.tagname == "barChart":
        kind = ("stacked_hbar" if stacked else "hbar") if ch.type == "bar" else ("stacked" if stacked else "bar")
    elif ch.tagname == "areaChart":
        kind = "stacked_area" if stacked else "area"
    elif ch.tagname == "radarChart":
        kind = "radar_filled" if ch.radarStyle == "filled" else "radar"
    else:
        kind = {"lineChart": "line", "pieChart": "pie", "doughnutChart": "donut"}[ch.tagname]
    labels, series = [], []
    for plot in plots:
        for sr in plot.series:
            vals = _chart_array(st, sr.val, refs)
            cat = None
            if sr.cat is not None:
                cat = _chart_ref(st, getattr(sr.cat.numRef or sr.cat.strRef, "f", None))
                if cat is None or min(cat.cols, cat.rows) != 1:
                    raise ValueError("missing category source")
            if kind.startswith("radar") and (cat is None or not 3 <= len(vals) <= 16 or None in vals):
                raise ValueError("incomplete radar")
            if cat:
                row_labels = [st.book.display(cat.sheet, r, c, lang) for r, c in cat.cells()]
                if len(row_labels) != len(vals) or (labels and row_labels != labels):
                    raise ValueError("inconsistent chart categories")
                labels = row_labels
            if not labels:
                labels = [str(i + 1) for i in range(len(vals))]
            name = _chart_name(st, sr, lang, len(series) + 1)
            series.append({"name": name, "values": vals, "mark": "line" if plot.tagname == "lineChart" else "bar"})
    # The normalized table and exported CSV retain the cell values. Only
    # the plot is scaled to show shares for a 100% stacked chart.
    base = {"stacked_hbar": "stacked", "radar": "line", "radar_filled": "line"}.get(kind, kind)
    if kind in ("pie", "donut"):
        # The general-purpose normalizer groups small slices and drops zeroes. Here the workbook
        # is the source of truth: the table must still contain each original label and amount.
        if len(series) != 1 or any(v < 0 for v in series[0]["values"] if v is not None):
            raise ValueError("unsupported rings or negative slices")
        base = "bar"
    spec = normalize_spec({"title": _chart_title(ch, st, lang), "type": base, "labels": labels, "series": series}, lang)
    if spec["type"] != base:
        raise ValueError("chart normalization would change the type")
    if kind != base:
        spec.update(type=kind, alts=[kind])
    if kind == "combo":
        second = plots[0].y_axis.axId != plots[1].y_axis.axId
        for sr in spec["series"]:
            sr["axis"] = "y2" if second and sr["mark"] == "line" else "y"
    if grouping == "percentStacked" and kind in ("stacked_hbar", "stacked", "stacked_area"):
        if any(v < 0 for s in series for v in s["values"] if v is not None):
            raise ValueError("unsupported mixed sign proportions")
        totals = [sum(v or 0 for v in row) for row in zip(*(s["values"] for s in series), strict=True)]
        for sr in spec["series"]:
            sr["values"] = [100 * value / t if t and value is not None else None
                            for value, t in zip(sr["values"], totals, strict=True)]
        spec.update(unit="%", alts=[kind], percentStacked=True)
    return spec


def _charts(st, sheet: str, lang: str) -> list[dict]:
    """The charts of a sheet, drawn by the grid as overlays: their type, title, anchor and DATA, read by the engine
    from the cells their series point at (the values Excel will show; nothing is computed in the browser)."""
    from birds.harness.workbook.refs import cell_name, parse_cell

    out = []
    ws = st.wb[sheet] if sheet in st.wb.sheetnames else None
    # Keep the native index even when an unsupported chart is omitted from the preview.
    for index, ch in enumerate((getattr(ws, "_charts", None) or [])[:MAX_CHARTS]):
        try:
            refs = []
            spec = _workbook_chart(st, ch, lang, refs)
            a = ch.anchor
            if isinstance(a, str):
                r, c = parse_cell(a)
            else:
                r, c = a._from.row + 1, a._from.col + 1
            # On load openpyxl defaults every chart to 15 × 7.5 cm, keeping its saved size only in the anchor.
            ext = getattr(a, "ext", None)
            width = (getattr(ext, "cx", 0) or 0) / 360000 or float(ch.width or 15)
            height = (getattr(ext, "cy", 0) or 0) / 360000 or float(ch.height or 7.5)
            spec["source"] = "file"
            spec["source_label"] = st.name[:80]
            out.append({"index": index, "at": cell_name(r, c), "r": r, "c": c, "w": round(width, 1),
                        "h": round(height, 1), "data": ", ".join(dict.fromkeys(refs)), "spec": spec})  # fmt: skip
        except Exception:  # noqa: BLE001 - a chart the reader cannot follow (external ref, pivot chart): not drawn
            continue
    return out


def _sheets(st, lang: str = "fr") -> list[dict]:
    from birds.harness.workbook.refs import parse_cell

    out = []
    for s in st.book.sheets:
        freeze = None
        if s.freeze:
            try:
                fr, fc = parse_cell(s.freeze)
                freeze = {"r": fr - 1, "c": fc - 1}
            except ValueError:
                freeze = None
        # the grid shows a margin beyond the used range (a cell can be typed next to the data), like a spreadsheet
        out.append({"name": s.name, "used": max(s.max_row, 1), "rows": max(s.max_row, 1) + 20,
                    "cols": min(max(s.max_col + 4, 12), MAX_COLS_WINDOW),
                    "freeze": freeze, "hidden": s.hidden,
                    "widths": {k: round(float(v), 1) for k, v in s.widths.items() if v},
                    "merged": [[m.r0, m.c0, m.r1, m.c1] for m in s.merged[:200]],
                    "headers": {} if st.book.meta.get("grid_only") else _headers(st, s.name),
                    "region": None if st.book.meta.get("grid_only") else _region(st, s.name),
                    "charts": _charts(st, s.name, lang)})  # fmt: skip
    return out


def _headers(st, sheet: str) -> dict:
    """Column letter → (header, type) of the sheet's main region, for the grid's column heads."""
    regs = st.map.regions.get(sheet) or []
    if not regs:
        return {}
    g = max(regs, key=lambda x: x.n * len(x.columns))
    return {ci.letter: [ci.header, ci.type] for ci in g.columns}


def _region(st, sheet: str) -> str | None:
    regs = st.map.regions.get(sheet) or []
    return max(regs, key=lambda x: x.n * len(x.columns)).id if regs else None


def _open_payload(st, body: WbBody, err: str) -> dict:
    from birds.harness.workbook import audit as A
    from birds.harness.workbook import hooks as H

    findings = A.run(st.book, st.map, body.lang)
    card = H.base_card(st, findings, body.lang)
    names = [s.name for s in st.book.sheets]
    sheet = body.sheet if body.sheet in names else (st.map.main_region().sheet if st.map.main_region() else names[0])
    return {"ok": True, "name": st.name, "kind": st.kind, "version": st.version, "sheets": _sheets(st, body.lang),
            "active": sheet, "window": window(st, sheet, body.r0, body.r1, body.lang), "audit": card["audit"],
            **H.import_info(st, body.lang),
            "preservation": card["preservation"], "versions": card["versions"], "stats": card["stats"],
            "names": st.book.names, "tables": list(st.book.tables), "unchecked": card["unchecked"],
            **({"replay_error": err} if err else {})}  # fmt: skip


def register(app, guard_request, check_access, api_error) -> None:
    """Adds POST /api/workbook/{open,rows,apply,export} to ``app`` (birds.web.server.create_app)."""

    @app.post("/api/workbook/open")
    def workbook_open(body: WbBody, request: Request) -> dict:
        guard_request(request)
        check_access(request)
        tmp, st, err = _state(body, api_error, recovery=True, grid=body.quick)
        try:
            if st.book.meta.get("grid_only"):
                sheet = st.book.sheets[0].name
                title = "Original file" if body.lang == "en" else "Fichier d’origine"
                return {"ok": True, "quick": True, "name": st.name, "kind": st.kind, "version": 1,
                        "versions": [{"n": 1, "title": title}], "sheets": _sheets(st, body.lang), "active": sheet,
                        "window": window(st, sheet, body.r0, body.r1, body.lang)}
            return _open_payload(st, body, err)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @app.post("/api/workbook/rows")
    def workbook_rows(body: WbBody, request: Request) -> dict:
        guard_request(request)
        check_access(request)
        tmp, st, _err = _state(body, api_error, grid=True)
        try:
            if not body.sheet or not st.book.has_sheet(body.sheet):
                raise api_error(422, "workbook_sheet", "unknown sheet")
            return {"ok": True, "version": st.version, "window": window(st, st.book.sheet_name(body.sheet), body.r0,
                                                                       body.r1, body.lang)}  # fmt: skip
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @app.post("/api/workbook/apply")
    def workbook_apply(body: WbBody, request: Request) -> dict:
        guard_request(request)
        check_access(request)
        from birds.harness.workbook import audit as A
        from birds.harness.workbook import hooks as H
        from birds.harness.workbook import steps as STEPS
        from birds.harness.workbook import summary as S
        from birds.harness.workbook.ops import PatchError, apply, needs_confirm, validate

        if not isinstance(body.patch, dict):
            raise api_error(422, "workbook_patch", "a patch is needed")
        if len(body.patches) >= H.MAX_PATCHES:
            raise api_error(409, "workbook_history_full", H.HISTORY_FULL[body.lang])
        tmp, st, _err = _state(body, api_error)
        try:
            try:
                patch = validate({**body.patch, "origin": body.patch.get("origin") or "user"}, st)
            except PatchError as e:
                return {"ok": False, "error": e.fr if body.lang != "en" else str(e)}
            why = needs_confirm(patch, st)
            if why and not (body.confirmed or patch.get("confirmed")):
                return {"ok": False, "confirm": why, "patch": patch,
                        "lines": H._preview_lines(st, patch, body.lang)}  # fmt: skip
            try:
                res = apply(st, patch, lang=body.lang)
            except PatchError as e:
                return {"ok": False, "error": e.fr if body.lang != "en" else str(e)}
            left = A.run(st.book, st.map, body.lang)
            lines = S.lines(res["facts"], body.lang)
            stored = {**patch, "title": S.title_of(res["facts"], body.lang), "confirmed": True if why else None}
            stored = {k: v for k, v in stored.items() if v is not None}
            stored["id"] = H._pid(stored)
            names = [s.name for s in st.book.sheets]
            sheet = body.sheet if body.sheet in names else names[0]
            card = H.base_card(st, left, body.lang)
            return {"ok": True, "dry_run": body.dry_run, "patch": stored, "lines": lines, "version": st.version,
                    "diff": H._slim_diff(res["diff"]), "unchecked": res["unchecked"][:20],
                    "steps": STEPS.of(res["facts"], body.lang),
                    "next": S.next_steps(st, res["facts"], left, body.lang), "audit": card["audit"],
                    "versions": card["versions"], "sheets": _sheets(st, body.lang), "active": sheet,
                    "window": window(st, sheet, body.r0, body.r1, body.lang)}  # fmt: skip
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @app.post("/api/workbook/export")
    def workbook_export(body: WbBody, request: Request):
        guard_request(request)
        check_access(request)
        from urllib.parse import quote

        from fastapi.responses import Response

        from birds.harness.workbook import export as E

        tmp, st, _err = _state(body, api_error)
        try:
            data, mime, name, report = E.save(st, body.fmt, body.sheet, body.lang)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        rep = base64.b64encode(json.dumps(report).encode()).decode()
        return Response(data, media_type=mime, headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
            "X-Bird-Report": rep, "X-Bird-Name": quote(name), "Cache-Control": "no-store"})  # fmt: skip


__all__ = ["MAX_B64", "WbBody", "register", "styles", "window"]
