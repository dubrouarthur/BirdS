"""Reading before acting: the planner may ask to FIND cells by their text and to READ ranges (values and formulas),
and plans again with what the harness read.

The idea comes from Spreadsheet-RL (Chi et al., 2026, arXiv:2605.22642; code and data CC-BY-SA-4.0): a spreadsheet
agent works better with spreadsheet-native read tools — sheet discovery, a cell search that survives case, accents
and near spellings, a range reader that gives values AND formulas and says what it left out — and by checking after
it wrote. No code of theirs is used here: their licence is share-alike, this is our own implementation of the ideas,
on our engine (``model.Book``), with our limits. The sheets and used ranges are already in the planner's map
(``model.map_text``); this module adds the search and the reader, and the text shown back to the model.

Nothing here writes. Everything is bounded: ranges are clipped to the used range, a read shows at most
``MAX_READ_CELLS`` cells and says where it stopped, a search scans at most ``MAX_SCAN`` cells.
"""

from __future__ import annotations

import difflib
import re
import unicodedata

from birds.harness.workbook import calc as C
from birds.harness.workbook.refs import Area, quote_sheet

MAX_FIND = 3  # texts searched per look
MAX_READ = 3  # ranges read per look
MAX_HITS = 8  # cells shown per text
MAX_READ_CELLS = 120
MAX_SCAN = 60_000
MAX_REPORT = 3200  # characters shown back to the model
_ERR = re.compile(r"^#(?:REF!|DIV/0!|N/A|NAME\?|VALUE!|NUM!|NULL!|SPILL!|CALC!)")


def fold(text: object) -> str:
    """Lower case, no accent, single spaces: « Chiffre  d'Affaires » and « chiffre d'affaires » are the same."""
    t = unicodedata.normalize("NFKD", str(text if text is not None else ""))
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).casefold().replace("’", "'")
    return " ".join(t.split())


def _col(c: int) -> str:
    out = ""
    while c:
        c, k = divmod(c - 1, 26)
        out = chr(65 + k) + out
    return out


def _ref(sheet: str, r: int, c: int) -> str:
    return f"{quote_sheet(sheet)}!{_col(c)}{r}"


def find(state, text: str, sheet: str | None = None, limit: int = MAX_HITS) -> list[dict]:
    """Cells whose text is ``text`` ({"ref", "text", "match"}): the same text first (case and accents apart), then
    cells that contain it, then near spellings (« Invoice No » for « Invoice No. », a typo). Text cells and
    numbers shown as text; formulas are matched on what they show."""
    want = fold(text)
    if not want or len(want) > 120:
        return []
    exact, part, texts = [], [], []
    scanned = 0
    for s in state.book.sheets:
        if sheet and fold(s.name) != fold(sheet):
            continue
        rows, cols = max(s.max_row, 1), max(s.max_col, 1)
        for r in range(1, rows + 1):
            for c in range(1, cols + 1):
                scanned += 1
                if scanned > MAX_SCAN:
                    break
                v = state.book.value(s.name, r, c)
                if v is None or v == "":
                    continue
                shown = v if isinstance(v, str) else state.book.display(s.name, r, c)
                f = fold(shown)
                if f == want:
                    exact.append((s.name, r, c, shown))
                elif want in f:
                    part.append((s.name, r, c, shown))
                elif isinstance(v, str) and len(f) <= 80:
                    texts.append((f, (s.name, r, c, shown)))
    out = [{"ref": _ref(n, r, c), "text": str(t)[:80], "match": "exact"} for n, r, c, t in exact[:limit]]
    out += [{"ref": _ref(n, r, c), "text": str(t)[:80], "match": "contains"} for n, r, c, t in part[: limit - len(out)]]
    if not out and texts:
        near = difflib.get_close_matches(want, list(dict.fromkeys(f for f, _ in texts)), n=3, cutoff=0.8)
        for f, (n, r, c, t) in texts:
            if f in near and len(out) < limit:
                out.append({"ref": _ref(n, r, c), "text": str(t)[:80], "match": "close"})
    return out


def read(state, rng: str, default_sheet: str | None = None, limit: int = MAX_READ_CELLS) -> dict:
    """{"range", "cells": [{"ref", "text", "formula"?, "error"?}], "filled", "formulas", "errors", "omitted_from"?}:
    the filled cells of the range, row by row, with the formula a cell holds and the error it shows. Raises
    ``calc.CalcError`` for a range that is not one."""
    areas = C.areas_of(state, rng, default_sheet)[:1]
    a: Area = areas[0]
    cells, filled, formulas, errors, omitted = [], 0, 0, 0, None
    for r, c in a.cells():
        v = state.book.value(a.sheet, r, c)
        is_f = state.book.is_formula(a.sheet, r, c)
        if (v is None or v == "") and not is_f:
            continue
        filled += 1
        shown = state.book.display(a.sheet, r, c)
        err = bool(_ERR.match(str(shown)))
        formulas += is_f
        errors += err
        if len(cells) >= limit:
            omitted = omitted or f"{_col(c)}{r}"
            continue
        cell = {"ref": f"{_col(c)}{r}", "text": str(shown)[:60]}
        if is_f:
            cell["formula"] = str(state.book.raw(a.sheet, r, c))[:160]
        if err:
            cell["error"] = True
        cells.append(cell)
    out = {"range": a.text(), "cells": cells, "filled": filled, "formulas": formulas, "errors": errors}
    if omitted:
        out["omitted_from"] = omitted
    return out


def valid(look) -> dict | None:
    """The look request as the harness runs it ({"find": [...], "read": [...]}), or None when it asks nothing."""
    if not isinstance(look, dict):
        return None
    finds = [str(x).strip()[:120] for x in look.get("find") or [] if isinstance(x, str) and str(x).strip()][:MAX_FIND]
    reads = [str(x).strip()[:80] for x in look.get("read") or [] if isinstance(x, str) and str(x).strip()][:MAX_READ]
    return {"find": finds, "read": reads} if finds or reads else None


def run(state, look: dict, default_sheet: str | None = None) -> dict:
    """What the harness read for a valid look request: {"find": {text: hits}, "read": [range reports or errors]}."""
    out: dict = {"find": {}, "read": []}
    for t in look.get("find") or []:
        out["find"][t] = find(state, t)
    for rng in look.get("read") or []:
        try:
            out["read"].append(read(state, rng, default_sheet))
        except C.CalcError as e:
            out["read"].append({"range": rng, "refused": str(e)})
    return out


def report(res: dict, lang: str = "fr") -> str:
    """The reading as the model sees it (one line per search, one block per range), at most ``MAX_REPORT`` chars."""
    en = lang == "en"
    lines: list[str] = []
    for text, hits in (res.get("find") or {}).items():
        if hits:
            shown = " ; ".join(f"{h['ref']} « {h['text']} »" + ("" if h["match"] == "exact" else f" ({h['match']})") for h in hits)
            lines.append((f'Found "{text}": ' if en else f"Trouvé « {text} » : ") + shown)
        else:
            lines.append(f'Nothing found for "{text}".' if en else f"Rien trouvé pour « {text} ».")
    for rd in res.get("read") or []:
        if rd.get("refused"):
            lines.append((f"Range {rd['range']} refused: " if en else f"Plage {rd['range']} refusée : ") + rd["refused"])
            continue
        head = (f"{rd['range']}: {rd['filled']} filled cells, {rd['formulas']} formulas, {rd['errors']} errors" if en else
                f"{rd['range']} : {rd['filled']} cellules remplies, {rd['formulas']} formules, {rd['errors']} erreurs")
        if rd.get("omitted_from"):
            head += (f" (shown up to {rd['omitted_from']}, read a smaller range for the rest)" if en else
                     f" (montré jusqu'à {rd['omitted_from']}, lire une plage plus petite pour la suite)")
        lines.append(head)
        row, cur = [], None
        for c in rd["cells"]:
            r = re.sub(r"^[A-Z]+", "", c["ref"])
            if cur is not None and r != cur:
                lines.append("  " + " | ".join(row))
                row = []
            cur = r
            row.append(f"{c['ref']}={c['text']}" + (f" [{c['formula']}]" if c.get("formula") else ""))
        if row:
            lines.append("  " + " | ".join(row))
    return "\n".join(lines)[:MAX_REPORT]


__all__ = ["MAX_FIND", "MAX_READ", "find", "fold", "read", "report", "run", "valid"]
