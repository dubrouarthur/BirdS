"""Publish real workbooks returned by the console. Only consider files already selected for this answer."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from birds.harness.officetools import family
from birds.harness.workbook import made

log = logging.getLogger("bird.workbook")
_TEMP = re.compile(r"^(?:~\$|\.|_|(?:tmp|temp|scratch|intermediate|recalc)(?:[-_. ]|$))|[.-](?:tmp|part)\.", re.I)


def _output_name(name: str, taken: set[str]) -> tuple[str, int]:
    """An in-place edit must not shadow the attachment or an earlier delivery in the conversation."""
    stem, ext, n = family(name)
    if name.casefold() not in taken:
        return name, n
    versions = [v for base, suffix, v in map(family, taken) if base == stem.casefold() and suffix == ext]
    n = max(versions, default=n) + 1
    while True:
        tail = f"-v{n}{ext}"
        new = stem[:120 - len(tail)] + tail
        if new.casefold() not in taken:
            return new, n
        n += 1


def _preview(book, lang: str) -> dict | None:
    """A bounded fallback for clients without the workbook grid. Never use inferred headings or sample rows."""
    sheet = next((s for s in book.sheets if not s.hidden and s.cells), None)
    if sheet is None:
        return None
    top = min(r for r, _ in sheet.cells)
    left = min(c for _, c in sheet.cells)

    def row(r):
        cells = []
        for c in range(left, min(sheet.max_col + 1, left + 12)):
            value = book.display(sheet.name, r, c, lang)
            if (sheet.name, r, c) in book.engine.unchecked:
                value = book.raw(sheet.name, r, c)
            cells.append(str(value if value is not None else "")[:160])
        return cells

    return {"kind": "sheet", "title": sheet.name, "columns": row(top),
            "rows": [row(r) for r in range(top + 1, min(sheet.max_row + 1, top + 9))],
            "total_rows": sheet.max_row - top}


def publish(run, files: list[dict], candidates: list[tuple[Path, dict]], request, lang: str) -> None:
    """Attach the Classeur card to the exact final bytes, without revisiting the runner's working directory."""
    from .backends import sanitize_filename
    from .workbook_api import MAX_B64

    sources = [*request.attachments, *(getattr(request, "made", None) or [])]
    candidate_ids = {id(entry) for _, entry in candidates}
    other = [f for f in files if id(f) not in candidate_ids]
    seen = {s["content"] for s in sources if s.get("content")} | {f["data"] for f in other if f.get("data")}
    taken = {sanitize_filename(s["name"]).casefold() for s in sources} | {f["name"].casefold() for f in other}
    writers, terminals = {}, []
    for step in run.steps:
        info = getattr(step, "info", None) or {}
        terminal = info.get("widget") or {}
        if terminal.get("type") == "terminal":
            terminals.append(terminal)
        failed = step.error or terminal.get("exit_code") or terminal.get("timed_out")
        for name in (info.get("runner") or {}).get("back") or []:
            writers[name] = None if failed else step.tool

    names: dict[str, str] = {}
    rejected = set()
    for path, entry in candidates:
        tool = writers.get(path.name, "runner")
        if not entry.get("data"):  # Preserve an explicit transfer error, without a card for inaccessible bytes.
            continue
        if not tool or _TEMP.search(path.name) or entry["data"] in seen:
            rejected.add(id(entry))
            continue
        name, version = _output_name(entry["name"], taken)
        try:
            book = made.open_checked(path, name)
            if not any(s.cells or s.charts or s.images for s in book.sheets if not s.hidden):
                rejected.add(id(entry))
                continue
        except Exception:  # noqa: BLE001 - malformed or incomplete Office archive, not a finished spreadsheet
            rejected.add(id(entry))
            continue
        names[path.name] = entry["name"] = name
        taken.add(name.casefold())
        seen.add(entry["data"])
        if len(entry["data"]) > MAX_B64:  # Downloadable, but too large for /api/workbook/open.
            continue
        try:
            card = made.book_card(book, lang=lang, tool=tool, version=version, title=Path(name).stem)
            run.widgets.append(card)
            entry["preview"] = _preview(book, lang)
        except Exception:  # noqa: BLE001 - a display error must never lose a verified workbook
            log.debug("console workbook preview unavailable", exc_info=True)

    files[:] = [f for f in files if id(f) not in rejected]
    # The terminal still shows the files a command wrote. Only the download links refer to published results.
    handled = {path.name for path, _ in candidates}
    for terminal in terminals:
        if terminal.get("downloads"):
            terminal["downloads"] = [names.get(n, n) for n in terminal["downloads"] if n not in handled or n in names]
