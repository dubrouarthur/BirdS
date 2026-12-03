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
    confirmed: bool = False
    fmt: Literal["xlsx", "csv"] = "xlsx"


def _workspace(body: WbBody, api_error) -> tuple[Path, Path]:
    from .backends import sanitize_filename

    name = sanitize_filename(body.name)
    low = name.lower()
    if body.encoding == "base64":
        if not low.endswith((".xlsx", ".xlsm")):
            raise api_error(415, "workbook_type", "only an .xlsx or .xlsm workbook is sent as binary")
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


def _state(body: WbBody, api_error):
    from birds.harness.workbook import hooks as H
    from birds.harness.workbook.model import WorkbookError

    tmp, path = _workspace(body, api_error)
    try:
        st, err = H.load(path, path.name, body.patches, body.lang)
    except WorkbookError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise api_error(422, "workbook_unreadable", str(e)) from None
    except Exception as e:  # noqa: BLE001 - a damaged file (zip check, parser)
        shutil.rmtree(tmp, ignore_errors=True)
        raise api_error(422, "workbook_unreadable", f"this workbook cannot be read ({type(e).__name__})") from None
    return tmp, st, err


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
    return {"sheet": s.name, "r0": r0, "r1": r1, "rows": rows}


def _sheets(st) -> list[dict]:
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
                    "headers": _headers(st, s.name), "region": _region(st, s.name)})  # fmt: skip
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
    return {"ok": True, "name": st.name, "kind": st.kind, "version": st.version, "sheets": _sheets(st),
            "active": sheet, "window": window(st, sheet, body.r0, body.r1, body.lang), "audit": card["audit"],
            "preservation": card["preservation"], "versions": card["versions"], "stats": card["stats"],
            "names": st.book.names, "tables": list(st.book.tables), "unchecked": card["unchecked"],
            **({"replay_error": err} if err else {})}  # fmt: skip


def register(app, guard_request, check_access, api_error) -> None:
    """Adds POST /api/workbook/{open,rows,apply,export} to ``app`` (birds.web.server.create_app)."""

    @app.post("/api/workbook/open")
    def workbook_open(body: WbBody, request: Request) -> dict:
        guard_request(request)
        check_access(request)
        tmp, st, err = _state(body, api_error)
        try:
            return _open_payload(st, body, err)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @app.post("/api/workbook/rows")
    def workbook_rows(body: WbBody, request: Request) -> dict:
        guard_request(request)
        check_access(request)
        tmp, st, _err = _state(body, api_error)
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
        from birds.harness.workbook import summary as S
        from birds.harness.workbook.ops import PatchError, apply, needs_confirm, validate

        if not isinstance(body.patch, dict):
            raise api_error(422, "workbook_patch", "a patch is needed")
        tmp, st, err = _state(body, api_error)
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
                    "next": S.next_steps(st, res["facts"], left, body.lang), "audit": card["audit"],
                    "versions": card["versions"], "sheets": _sheets(st), "active": sheet,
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

        tmp, st, err = _state(body, api_error)
        try:
            data, mime, name, report = E.save(st, body.fmt, body.sheet, body.lang)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        rep = base64.b64encode(json.dumps({**report, **({"replay_error": err} if err else {})}).encode()).decode()
        return Response(data, media_type=mime, headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
            "X-Bird-Report": rep, "X-Bird-Name": quote(name), "Cache-Control": "no-store"})  # fmt: skip


__all__ = ["MAX_B64", "WbBody", "register", "window"]
