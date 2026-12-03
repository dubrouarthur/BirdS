"""Bird's spreadsheet module (« Classeur »): the user's own workbook, read, queried, audited, fixed and improved by
typed patches, then given back as a new .xlsx version (docs/SPREADSHEET.md).

    model.py    the workbook (sheets, formulas, formats, tables, names) and its map (regions, typed columns)
    formula.py  the formula engine (parser, evaluator, FR/EN names, R1C1 patterns) — functions.py, funcs_fr.py
    audit.py    the deterministic findings, each with its fix
    ops.py      patches: validation, the formula gate, apply, replay
    query.py    queries on the workbook's tables, with provenance
    summary.py  the change summary and next steps, from the applied patches
    export.py   the file given back (cached values, preservation report, name)
    planner.py  one structured call: what the turn asks of the workbook
    hooks.py    prepare / finish around a model turn
"""

from birds.harness.workbook.model import TABULAR_EXT, WORKBOOK_EXT, WorkbookError, open_book

__all__ = ["TABULAR_EXT", "WORKBOOK_EXT", "WorkbookError", "open_book"]
