"""A workbook Bird MADE (make_excel, native code on the Bird Runner; make_sheet, one table): checked, then opened in
the Classeur (workbook.js), the one spreadsheet of Bird.

Owner's report, 12/12/2026 (production): « crée un tableau des ventes d'une boutique par mois » gave a sheet whose
« Variation » column was empty in its 12 rows (the model wrote "" in every cell, docs/audit/2026-12-12/
tableur-diagnostic.md § 1), the answer said « Le tableur est prêt : … avec ventes et variation », and the table
opened in the canvas's old mini-sheet while the newer grid only opened for a table already there. Decision: one
spreadsheet — every table Bird makes is a real Excel workbook, shown in the Classeur, and the harness verifies it
before it is delivered.

- ``check``: what the file holds, read back with Bird's own formula engine (birds/harness/workbook/formula.py:
  bounded, no eval, no LibreOffice): a named column with no value nor formula in any data row, a column of figures
  all at 0, a formula that gives an error, a table of one row under a total. Structural facts, never words.
- ``model_text``: those defects as the tool error the model reads once, to fix and call again (« column C
  "Variation" is empty in its 12 data rows: write its formula »).
- ``sample``: whether the figures are the model's own (``tools/chart.py`` ``chart_source``: none of them in the
  request, the conversation, a file or a page read) — the card then says « Valeurs d'exemple ».
- ``card``: the Classeur card of the delivered file (``type: workbook``, ``made``), its defects said plainly, and its
  next steps built from its own columns (``turn.sheet_chips``).
"""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path

log = logging.getLogger("bird.workbook")

MIN_ROWS = 3  # a column is judged empty or all-zero over at least this many data rows
MAX_DEFECTS = 8
CHECK_SECONDS = 2.0
CHART_CHIPS = ("Fais-en un graphique", "Make it a chart")  # turn.sheet_chips' chart step

WORDS = {
    "fr": {"empty": "Colonne {col} « {head} » vide ({n} lignes)",
           "zeros": "Colonne {col} « {head} » toute à 0 ({n} lignes)",
           "error": "{ref} : la formule {f} donne {v}",
           "single": "Tableau {where} : une seule ligne avant le total",
           "fill": "Remplis la colonne {head}",
           "fill_ask": "Remplis la colonne « {head} » du classeur (une formule ou des valeurs pour chaque ligne)."},
    "en": {"empty": "Column {col} “{head}” is empty ({n} rows)",
           "zeros": "Column {col} “{head}” is all 0 ({n} rows)",
           "error": "{ref}: the formula {f} gives {v}",
           "single": "Table {where}: a single row above the total",
           "fill": "Fill the {head} column",
           "fill_ask": "Fill the “{head}” column of the workbook (a formula or values for each row)."},
}  # fmt: skip


def _blank(v) -> bool:
    """No value: nothing, an empty text, or a placeholder (« à compléter », « TBD »)."""
    if v is None:
        return True
    if isinstance(v, str):
        if not v.strip():
            return True
        from birds.harness.persist import _HOLDER_CELL

        return bool(_HOLDER_CELL.match(v))
    return False


def _number(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    return float(v)


def open_checked(path: Path | str, name: str | None = None):
    """The workbook at ``path`` read by Bird (model.Book), its formulas computed by Bird's engine within a bound."""
    from birds.harness.workbook import formula as F
    from birds.harness.workbook.model import open_book

    book = open_book(path, name)
    book._engine = F.Engine(book, max_seconds=CHECK_SECONDS)
    return book


def _totalled(book, g) -> bool:
    """The region has a total under it: its own total row, or the next row's formulas aggregate its data rows (an
    Excel table's total written below it, birdsheet's ``total``)."""
    from birds.harness.workbook import formula as F

    if g.total_row:
        return True
    s = book.sheet(g.sheet)
    for c in range(g.c0, g.c1 + 1):
        raw = s.cells.get((g.r1 + 1, c))
        if isinstance(raw, str) and raw.startswith("=") and "(" in raw:
            try:
                refs = F.references(raw, g.sheet)
            except Exception:  # noqa: BLE001
                continue
            if any(sh.lower() == g.sheet.lower() and r0 <= g.r0 and r1 >= g.r1 for sh, r0, _c0, r1, _c1 in refs):
                return True
    return False


def check(book) -> list[dict]:
    """The structural defects of a workbook (model.Book): [{code, sheet, col, head, n, ref, f, v, where}]."""
    from birds.harness.workbook import values as V
    from birds.harness.workbook.model import build_map
    from birds.harness.workbook.refs import cell_name

    out: list[dict] = []
    seen: set[tuple] = set()
    try:
        wmap = build_map(book)
    except Exception:  # noqa: BLE001 - a map Bird cannot draw: the formula pass below still runs
        log.debug("workbook map failed", exc_info=True)
        wmap = None
    unchecked = book.engine.unchecked
    for g in wmap.all_regions() if wmap is not None else []:
        n = g.r1 - g.r0 + 1
        for ci in g.columns:
            head = str(ci.header or "").strip()
            if not head or head.startswith("Colonne ") and head[8:] == ci.letter:  # no header: not a named column
                continue
            vals = []
            for r in range(g.r0, g.r1 + 1):
                if (g.sheet, r, ci.c) in unchecked:
                    vals.append("?")  # a function Bird does not evaluate: never called empty
                    continue
                vals.append(book.value(g.sheet, r, ci.c))  # an error is a value (said by the formula pass)
            if n >= MIN_ROWS and all(_blank(v) for v in vals):
                out.append({"code": "empty", "sheet": g.sheet, "col": ci.letter, "head": head, "n": n})
                continue
            nums = [x for x in (_number(v) for v in vals) if x is not None]
            if n >= MIN_ROWS and len(nums) >= MIN_ROWS and len(nums) >= 0.8 * n and all(x == 0 for x in nums):
                out.append({"code": "zeros", "sheet": g.sheet, "col": ci.letter, "head": head, "n": n})
        if n < 2 and len(g.columns) >= 2 and _totalled(book, g):
            out.append({"code": "single", "sheet": g.sheet, "where": f"{g.sheet}!{cell_name(g.header, g.c0)}", "n": n})
    errors = 0
    for s in book.sheets:
        for (r, c), raw in sorted(s.cells.items()):
            if not (isinstance(raw, str) and raw.startswith("=") and len(raw) > 1) or (s.name, r, c) in unchecked:
                continue
            v = book.value(s.name, r, c)
            if isinstance(v, V.XLError) and errors < 4:
                key = (s.name, str(v))
                if key in seen:
                    continue
                seen.add(key)
                errors += 1
                out.append({"code": "error", "sheet": s.name, "ref": f"{s.name}!{cell_name(r, c)}", "f": raw[:80],
                            "v": str(getattr(v, "code", v))})  # fmt: skip
    return out[:MAX_DEFECTS]


def check_file(path: Path | str, name: str | None = None) -> list[dict]:
    """``check`` on a file; [] when Bird cannot read it (the other checks of the tool still run)."""
    try:
        return check(open_checked(path, name))
    except Exception:  # noqa: BLE001 - a verdict needs a readable file
        log.debug("workbook check failed", exc_info=True)
        return []


def model_text(defects: list[dict]) -> list[str]:
    """The defects as the model reads them (English, exact cells and columns, the fix)."""
    out = []
    for d in defects:
        if d["code"] == "empty":
            out.append(f"column {d['col']} \"{d['head']}\" (sheet {d['sheet']}) has no value and no formula in any of "
                       f"its {d['n']} data rows: write its formula (or its values) for every row, or remove the "
                       "column if it is not needed — never a column left empty")  # fmt: skip
        elif d["code"] == "zeros":
            out.append(f"column {d['col']} \"{d['head']}\" (sheet {d['sheet']}) is 0 in all its {d['n']} data rows: "
                       "write realistic values (or the formula that computes them) for every row")  # fmt: skip
        elif d["code"] == "error":
            semi = ";" in re.sub(r'"[^"]*"', "", d["f"])
            out.append(f"{d['ref']} {d['f']} gives {d['v']}: fix that formula ("
                       + ("Excel formulas separate arguments with commas, never ;" if semi else
                          "a reference to the header row or to an empty cell, a wrong range, a function name") + ")")
        elif d["code"] == "single":
            out.append(f"the table at {d['where']} has a single data row above its total: write every row it "
                       "should hold (one per item or period), not one")  # fmt: skip
    return out


def person_text(defects: list[dict], lang: str) -> list[str]:
    w = WORDS["en" if lang == "en" else "fr"]
    out = []
    for d in defects:
        if d["code"] in ("empty", "zeros"):
            out.append(w[d["code"]].format(col=d["col"], head=d["head"][:40], n=d["n"]))
        elif d["code"] == "error":
            out.append(w["error"].format(ref=d["ref"], f=d["f"][:40], v=d["v"]))
        elif d["code"] == "single":
            out.append(w["single"].format(where=d["where"]))
    return out


# ---------------------------------------------------------------- sample figures


def figures(book, limit: int = 400) -> list[float]:
    """The numbers written as constants in the workbook's tables (formulas' results excluded): what was typed in."""
    from birds.harness.workbook.model import build_map

    out: list[float] = []
    try:
        regions = build_map(book).all_regions()
    except Exception:  # noqa: BLE001
        regions = []
    for g in regions:
        s = book.sheet(g.sheet)
        for r in range(g.r0, g.r1 + 1):
            for c in range(g.c0, g.c1 + 1):
                x = _number(s.cells.get((r, c)))
                if x is not None:
                    out.append(x)
                    if len(out) >= limit:
                        return out
    return out


def source(book, ctx) -> str:
    """Where the workbook's typed figures come from (tools/chart.py chart_source: request | file | web | answer |
    example | model), « » when there are none or the context cannot tell."""
    nums = figures(book)
    if not nums or ctx is None:
        return ""
    try:
        from birds.harness.tools.chart import chart_source

        return chart_source({"rows": [["x", v] for v in nums]}, ctx)
    except Exception:  # noqa: BLE001 - a context without what the rule reads: no label rather than a wrong one
        return ""


def sample(book, ctx) -> bool:
    """True when the workbook's figures are the model's own: none came from the request, the conversation, a file
    or a page a tool read (the chart's rule, tools/chart.py chart_source). The harness decides, never the model."""
    return source(book, ctx) == "model"


def sample_of_version(data: bytes | None, ctx, base_manifest: dict | None) -> bool:
    """The « Valeurs d'exemple » verdict of a make_excel file, kept in its manifest. A first version: ``sample``. A
    next version of a sample workbook stays one until the person gives the figures themselves (live 12/12/2026: v2
    « ajoute une ligne Total » lost the label because its figures were read back from v1, Bird's own example)."""
    if base_manifest is None:
        return sample_bytes(data, ctx)
    if not base_manifest.get("sample"):
        return False
    import tempfile

    try:
        with tempfile.TemporaryDirectory(prefix="bird-wb-") as d:
            p = Path(d) / "book.xlsx"
            p.write_bytes(data or b"")
            return source(open_checked(p), ctx) != "request"
    except Exception:  # noqa: BLE001 - the earlier verdict stands
        return True


# ---------------------------------------------------------------- the card and its next steps


def _preview(book) -> tuple[str, list[str], list[list[str]]]:
    """(sheet, headers, rows as shown) of the workbook's main table, for its next steps; its total row included,
    also when it is written under an Excel table (birdsheet's ``total``: live 12/12/2026, « Ajoute une ligne Total »
    offered under a table that had one, and the model then removed it)."""
    from birds.harness.workbook.model import build_map

    g = build_map(book).main_region()
    if g is None:
        return "", [], []
    heads = [str(ci.header) for ci in g.columns]
    last = g.total_row or (g.r1 + 1 if _totalled(book, g) else g.r1)
    rows = []
    for r in range(g.r0, last + 1):
        rows.append([str(book.display(g.sheet, r, c) or "") for c in range(g.c0, g.c1 + 1)])
    if last > (g.total_row or g.r1) and rows and not rows[-1][0].strip():
        rows[-1][0] = "Total"  # an aggregate row with no label of its own is still the table's total
    return g.sheet, heads, rows


def chips(book, title: str, defects: list[dict], lang: str) -> list[dict]:
    """2-3 next steps from the workbook's own columns, rows and charts: fill a column left empty first, then a Total
    row (none yet), a chart (none yet), more rows (``turn.sheet_chips``, the same rules as before for a table)."""
    from birds.canvas import turn

    w = WORDS["en" if lang == "en" else "fr"]
    out = []
    for d in defects:
        if d["code"] in ("empty", "zeros") and len(out) < 1:
            out.append({"label": w["fill"].format(head=d["head"][:28])[:48], "prompt": w["fill_ask"].format(
                head=d["head"][:40]), "fix": True})  # fmt: skip
    try:
        _sheet, heads, rows = _preview(book)
    except Exception:  # noqa: BLE001
        heads, rows = [], []
    charted = any(getattr(s, "charts", None) for s in book.sheets)
    if heads:
        for c in turn.sheet_chips({"title": title, "sheet": {"columns": heads, "rows": rows}}, lang):
            if charted and c["label"] in CHART_CHIPS:
                continue  # the workbook already has its chart
            if all(c["label"] != x["label"] for x in out):
                out.append(c)
    return out[:3]


def card(path: Path, *, lang: str, tool: str, version: int = 1, defects: list[dict] | None = None,
         is_sample: bool = False, title: str = "") -> dict:
    """The Classeur card of a workbook Bird made: what the file holds (read back, formulas computed by Bird), the
    defects still in it, « Valeurs d'exemple » when the harness found the figures are the model's own."""
    return book_card(open_checked(path), lang=lang, tool=tool, version=version, defects=defects,
                     is_sample=is_sample, title=title)


def book_card(book, *, lang: str, tool: str, version: int = 1, defects: list[dict] | None = None,
              is_sample: bool = False, title: str = "") -> dict:
    """The same card for an already checked workbook. Keep the exact published name, including any revision."""
    from birds.harness.workbook import hooks
    from birds.harness.workbook.ops import State

    lg = "en" if lang == "en" else "fr"
    st = State(book)
    out = hooks.base_card(st, [], lg)
    out.pop("audit", None)
    out.pop("versions", None)
    defects = list(defects or [])
    out.update({
        "id": "wbm-" + hashlib.sha256(f"{book.name}|{version}|{tool}".encode()).hexdigest()[:10],
        "version": version,
        "made": {"file": book.name, "version": version, "tool": tool, "title": str(title or "")[:120]},
        "sample": bool(is_sample),
        "missing": person_text(defects, lg),
        "chips": chips(st.book, title or Path(book.name).stem, defects, lg),
    })  # fmt: skip
    return out


def deliver(ctx, path: Path, *, tool: str, version: int = 1, defects: list[dict] | None = None,
            title: str = "", is_sample: bool | None = None) -> dict | None:
    """The card of a delivered workbook, put with the turn's widgets (the card comes from the tool's result); None
    when the file cannot be read back (the file card stays). ``is_sample``: the harness's own verdict when it was
    already taken (make_excel keeps it in the file's manifest across versions); else read from the figures."""
    try:
        book = open_checked(path)
        c = book_card(book, lang=str(getattr(ctx, "lang", "fr") or "fr"), tool=tool, version=version, defects=defects,
                      is_sample=sample(book, ctx) if is_sample is None else bool(is_sample), title=title)  # fmt: skip
    except Exception:  # noqa: BLE001 - never lose the file for its card
        log.debug("made workbook card failed", exc_info=True)
        return None
    widgets = getattr(ctx, "widgets", None)
    if isinstance(widgets, list):
        widgets[:] = [w for w in widgets if not (isinstance(w, dict) and (w.get("made") or {}).get("file") ==
                                                 c["made"]["file"])]  # fmt: skip
        widgets.append(c)
    return c


NOTE = {"fr": "Valeurs d'exemple — à remplacer par les vôtres", "en": "Sample values — replace them with yours"}


def note_sample(path: Path, lang: str) -> None:
    """The « Valeurs d'exemple » label written into the file too (a note on the first cell, read in Excel): only for
    a one-table file of make_sheet (openpyxl rewrites the whole file and would drop a chart of another tool)."""
    try:
        from openpyxl import load_workbook
        from openpyxl.comments import Comment

        wb = load_workbook(str(path))
        ws = wb.worksheets[0]
        if getattr(ws, "_charts", None):
            return
        ws.cell(1, 1).comment = Comment(NOTE["en" if lang == "en" else "fr"], "Bird")
        wb.properties.description = NOTE["en" if lang == "en" else "fr"]
        wb.save(str(path))
    except Exception:  # noqa: BLE001 - the card still says it
        log.debug("sample note not written", exc_info=True)


def sample_bytes(data: bytes | None, ctx) -> bool:
    """``sample`` on a workbook's bytes (make_excel's file before it is delivered: the verdict goes in its manifest)."""
    if not data:
        return False
    import tempfile

    try:
        with tempfile.TemporaryDirectory(prefix="bird-wb-") as d:
            p = Path(d) / "book.xlsx"
            p.write_bytes(data)
            return sample(open_checked(p), ctx)
    except Exception:  # noqa: BLE001 - no label rather than a wrong one
        log.debug("sample verdict failed", exc_info=True)
        return False


def typed_values(data: bytes | None, limit: int = 4000) -> list:
    """The values typed in a workbook's cells (formulas left out), for the checks that look for the person's own
    figures: make_excel's manifest holds the structure, not the rows (live 12/12/2026: « 9999 » given and written,
    then called missing)."""
    if not data:
        return []
    import io

    try:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True)
        out: list = []
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                for v in row:
                    if v is not None and not (isinstance(v, str) and v.startswith("=")):
                        out.append(v if isinstance(v, int | float | str) else str(v))
                        if len(out) >= limit:
                            return out
        return out
    except Exception:  # noqa: BLE001 - nothing found rather than a crash
        return []


def check_bytes(data: bytes | None) -> list[dict]:
    """``check`` on a workbook's bytes (the file the runner made, before it is delivered)."""
    if not data:
        return []
    import tempfile

    with tempfile.TemporaryDirectory(prefix="bird-wb-") as d:
        p = Path(d) / "book.xlsx"
        p.write_bytes(data)
        return check_file(p)


def _nextsteps_off() -> bool:
    import os

    return os.environ.get("BIRD_NEXTSTEPS", "on").strip().lower() in ("off", "0", "false")


SAID = {
    "fr": {"made": "Le classeur « {title} » est ouvert dans le Classeur : {sheets}, {rows}.",
           "sheets": ("1 onglet", "{n} onglets"), "rows": ("1 ligne", "{n} lignes"),
           "missing": "À compléter dans le classeur : {items}."},
    "en": {"made": "The workbook “{title}” is open in the Classeur: {sheets}, {rows}.",
           "sheets": ("1 sheet", "{n} sheets"), "rows": ("1 row", "{n} rows"),
           "missing": "Still to complete in the workbook: {items}."},
}  # fmt: skip
_QUOTED = re.compile(r"«\s*([^»]+?)\s*»|“([^”]+)”")


def _key(item: str) -> str:
    """What names a defect in the answer: its column's header (« Variation »), else its cell (Ventes!E4)."""
    m = _QUOTED.search(item)
    return (m.group(1) or m.group(2)) if m else item.split(" ", 1)[0].rstrip(":")


def said(answer: str, card: dict, lang: str) -> str:
    """The answer around a workbook Bird made: the card is the deliverable (no « Fichier : x.xlsx » line, no link to
    nowhere); the answer that was only that line says what the card holds, counted; a defect the check left in the
    file and the answer does not name is said plainly (never a workbook called ready with a column still empty)."""
    from birds.web.canvas_web import _fold, strip_file_lines

    w = SAID["en" if lang == "en" else "fr"]
    out = strip_file_lines(answer, [str((card.get("made") or {}).get("file") or "")])
    if not out.strip():
        st = card.get("stats") or {}
        n, r = int(st.get("sheets") or len(card.get("sheets") or []) or 1), int(st.get("rows") or 0)
        title = (card.get("made") or {}).get("title") or Path(str(card.get("name") or "")).stem
        out = w["made"].format(title=title, sheets=w["sheets"][n > 1].format(n=n), rows=w["rows"][r > 1].format(n=r))
    folded = _fold(out)
    left = [m for m in card.get("missing") or [] if isinstance(m, str) and _fold(_key(m)) not in folded]
    if left:
        out = out.rstrip() + "\n\n" + w["missing"].format(items=" ; ".join(left) if lang != "en" else "; ".join(left))
    return out


def finish(run, ctx, lang: str) -> None:
    """After the turn (canvas_web.adopt_files): the next steps of the workbook Bird made — the fix of a column its
    check found empty first, then the model's own next steps (its answer's, or Bird's next-steps call) — or
    « Réessayer » when no workbook was made: Bird's computer unreachable (said plainly, no other tool), or every
    script refused by its checks."""
    # the turn's widgets are the run's (agent.py: run.widgets is the tools' ctx.widgets); a web context has none
    widgets = list(getattr(run, "widgets", None) or []) or list(getattr(ctx, "widgets", None) or [])
    cards = [w for w in widgets if isinstance(w, dict) and w.get("made")]
    own = [c for c in getattr(run, "chips", None) or [] if isinstance(c, dict)]
    if cards:
        if hasattr(run, "answer"):
            run.answer = said(str(getattr(run, "answer", "") or ""), cards[-1], lang)
        mine = [c for c in cards[-1].get("chips") or [] if isinstance(c, dict)]
        fix = [{k: v for k, v in c.items() if k != "fix"} for c in mine if c.get("fix")]  # a column found empty
        # the rest is the model's (its own, or Bird's next-steps call fills the row after the answer); the card's
        # own steps only when that call is switched off
        rest = own or ([c for c in mine if not c.get("fix")] if _nextsteps_off() else [])
        run.chips = (fix + [c for c in rest if all(c.get("label") != f.get("label") for f in fix)])[:3]
        return
    steps = [s for s in getattr(run, "steps", None) or [] if getattr(s, "tool", "") == "make_excel"]
    if not steps or any(str(f).lower().endswith(".xlsx") for f in getattr(run, "files", None) or []):
        return
    from birds.web.canvas_web import retry_chip

    retry = retry_chip(str(getattr(ctx, "request", "") or ""), lang)
    # Bird's computer did not answer make_excel (doccode.run notes it on the step): no workbook, no other tool
    if any((getattr(s, "info", None) or {}).get("unreachable") for s in steps):
        run.chips = [retry] if not own else own
        return
    # every script failed its checks (live 12/12/2026, budget-asso: three rounds, no file, « Je reprends… » and no
    # way to): « Réessayer » first, the model's own next steps after it
    if all(getattr(s, "error", None) for s in steps):
        run.chips = [retry, *[c for c in own if c.get("prompt") != retry["prompt"]]][:3]
