"""The audit of a workbook: deterministic findings (the facts), each with its fix computed by the harness.

The model chooses which findings to fix and how to word the answer; it never finds them itself. Codes:

ERR            a cell's value is an error (#DIV/0!, #N/A, #REF!…) that does not come from another cell
INCONS         a formula that differs from its column's pattern (« =D9*E8 » among « =D4*E4 »)
HARDCODE       a number typed in a column of formulas
LOOKUP_IDX     VLOOKUP / HLOOKUP column index beyond the table's width
LOOKUP_APPROX  VLOOKUP / HLOOKUP / MATCH in approximate mode on an unsorted key
ABS            a reference that should be absolute drifts down a filled column (a rate, a lookup table)
TEXTNUM        numbers or dates stored as text, stray spaces
DUP            duplicate rows in a table
SHORT          a total that does not cover all the rows of its table
"""

from __future__ import annotations

import re
from collections import Counter

from birds.harness.workbook import formula as F
from birds.harness.workbook import values as V
from birds.harness.workbook.model import Book, Region, WorkbookMap, build_map
from birds.harness.workbook.refs import Area, cell_name, col_letter, compress, quote_sheet

PRIORITY = ("LOOKUP_IDX", "LOOKUP_APPROX", "ERR", "INCONS", "HARDCODE")
MAX_FINDINGS = 60
_LOOKUP = re.compile(r"\b(?:_xlfn\.)?(VLOOKUP|HLOOKUP|MATCH)\(", re.I)
_AGG = re.compile(r"^=\s*(SUM|AVERAGE|COUNT|COUNTA|MIN|MAX|SUBTOTAL)\(\s*(?:\d+\s*,\s*)?(\$?[A-Z]{1,3}\$?\d+):(\$?[A-Z]{1,3}"
                  r"\$?\d+)\s*\)\s*$", re.I)  # fmt: skip

TEXTS = {
    "ERR": {"fr": "{err} en {range}", "en": "{err} in {range}"},
    "ERR_DIV0": {"fr": "Division par zéro (#DIV/0!) en {range}", "en": "Division by zero (#DIV/0!) in {range}"},
    "ERR_NA": {"fr": "#N/A en {range} : « {key} » introuvable dans {table}",
               "en": "#N/A in {range}: '{key}' not found in {table}"},
    "ERR_REF": {"fr": "Référence cassée (#REF!) en {range}", "en": "Broken reference (#REF!) in {range}"},
    "INCONS": {"fr": "Formule incohérente en {range} ({got} au lieu de {want})",
               "en": "Inconsistent formula in {range} ({got} instead of {want})"},
    "HARDCODE": {"fr": "Nombre saisi à la main en {range} dans une colonne de formules",
                 "en": "Number typed by hand in {range}, in a column of formulas"},
    "LOOKUP_IDX": {"fr": "{fn} hors plage en {range} : colonne {idx} demandée, la plage en a {width}",
                   "en": "{fn} out of range in {range}: column {idx} asked, the range has {width}"},
    "LOOKUP_APPROX": {"fr": "{fn} en correspondance approximative sur une clé non triée en {range}",
                      "en": "{fn} in approximate match on an unsorted key in {range}"},
    "ABS": {"fr": "Référence relative qui glisse ({ref}) dans {range} : elle devrait être absolue",
            "en": "Relative reference that drifts ({ref}) in {range}: it should be absolute"},
    "TEXTNUM": {"fr": "{n} {what} stockés comme texte en {range}", "en": "{n} {what} stored as text in {range}"},
    "TEXTNUM1": {"fr": "1 {what} stocké comme texte en {range}", "en": "1 {what} stored as text in {range}"},
    "SPACES": {"fr": "{n} valeurs avec des espaces en trop en {range}", "en": "{n} values with stray spaces in {range}"},
    "SPACES1": {"fr": "1 valeur avec des espaces en trop en {range}", "en": "1 value with stray spaces in {range}"},
    "DUP1": {"fr": "1 ligne en double dans {region} (ligne {rows})", "en": "1 duplicate row in {region} (row {rows})"},
    "DUP": {"fr": "{n} lignes en double dans {region} (lignes {rows})",
            "en": "{n} duplicate row(s) in {region} (rows {rows})"},
    "SHORT": {"fr": "Le total {range} ne couvre pas toutes les lignes ({got} au lieu de {want})",
              "en": "The total {range} does not cover every row ({got} instead of {want})"},
}  # fmt: skip
WHAT = {"number": {"fr": "nombres", "en": "numbers"}, "date": {"fr": "dates", "en": "dates"}}
WHAT1 = {"number": {"fr": "nombre", "en": "number"}, "date": {"fr": "date", "en": "date"}}
LABELS = {
    "ERR": {"fr": "erreur", "en": "error"}, "INCONS": {"fr": "formule incohérente", "en": "inconsistent formula"},
    "HARDCODE": {"fr": "valeur saisie dans une colonne de formules", "en": "typed value in a formula column"},
    "LOOKUP_IDX": {"fr": "RECHERCHEV hors plage", "en": "VLOOKUP out of range"},
    "LOOKUP_APPROX": {"fr": "recherche approximative", "en": "approximate lookup"},
    "ABS": {"fr": "référence qui glisse", "en": "drifting reference"},
    "TEXTNUM": {"fr": "nombres ou dates en texte", "en": "numbers or dates as text"},
    "SPACES": {"fr": "espaces en trop", "en": "stray spaces"},
    "DUP": {"fr": "doublons", "en": "duplicates"}, "SHORT": {"fr": "total incomplet", "en": "incomplete total"},
}  # fmt: skip


def _ref(sheet: str, r: int, c: int) -> str:
    return f"{quote_sheet(sheet)}!{cell_name(r, c)}"


def _region_of(m: WorkbookMap, sheet: str, r: int, c: int) -> Region | None:
    for g in m.regions.get(sheet, []):
        if g.r0 <= r <= (g.total_row or g.r1) and g.c0 <= c <= g.c1:
            return g
    return None


def _precedent_error(book: Book, f: str, sheet: str) -> bool:
    for s, r0, c0, r1, c1 in F.references(f, sheet):
        if not book.has_sheet(s):
            continue
        mr, mc = book.bounds(s)
        a = Area(s, r0, c0, min(r1, mr), min(c1, mc))
        if a.size > 5000:
            continue
        for r, c in a.cells():
            if book.is_formula(s, r, c) and isinstance(book.value(s, r, c), V.XLError):
                return True
    return False


def _lookup_parts(f: str):
    """(function, args as texts) of the first VLOOKUP / HLOOKUP / MATCH of ``f``, or None."""
    m = _LOOKUP.search(f)
    if not m:
        return None
    i = m.end()
    depth, cur, args, quote = 0, "", [], False
    while i < len(f):
        ch = f[i]
        if ch == '"':
            quote = not quote
        if not quote:
            if ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    args.append(cur)
                    return m.group(1).upper(), args, m.start(), i
                depth -= 1
            elif ch == "," and depth == 0:
                args.append(cur)
                cur = ""
                i += 1
                continue
        cur += ch
        i += 1
    return None


def _sorted_key(book: Book, sheet: str, text: str, horizontal: bool = False) -> bool:
    from birds.harness.workbook.refs import parse_area

    try:
        a = parse_area(text.strip(), sheet)
    except Exception:  # noqa: BLE001
        return True
    s = a.sheet or sheet
    if not book.has_sheet(s):
        return True
    mr, mc = book.bounds(s)
    a = a.clip(mr, mc)
    keys = [book.value(s, a.r0, c) for c in range(a.c0, a.c1 + 1)] if horizontal else \
        [book.value(s, r, a.c0) for r in range(a.r0, a.r1 + 1)]  # fmt: skip
    keys = [k for k in keys if k is not None]
    return all(V.compare(x, y) <= 0 for x, y in zip(keys, keys[1:], strict=False))


def _width(book: Book, sheet: str, text: str, horizontal: bool = False) -> int | None:
    from birds.harness.workbook.refs import parse_area

    try:
        a = parse_area(text.strip(), sheet)
    except Exception:  # noqa: BLE001
        return None
    return a.rows if horizontal else a.cols


def _fn_name(fn: str, lang: str) -> str:
    from birds.harness.workbook.funcs_fr import fr_name

    return fn if lang == "en" else fr_name(fn)


class _Column:
    """The formula pattern of one region column, corrected for a drifting reference when there is one."""

    def __init__(self, book: Book, reg: Region, c: int):
        self.book, self.reg, self.c = book, reg, c
        s = book.sheet(reg.sheet)
        self.cells = {r: s.cells.get((r, c)) for r in range(reg.r0, reg.r1 + 1)}
        self.formulas = {r: v for r, v in self.cells.items() if isinstance(v, str) and v.startswith("=")}
        pats = Counter(F.r1c1(f, r, c) for r, f in self.formulas.items())
        self.pattern, k = pats.most_common(1)[0] if pats else ("", 0)
        filled = sum(v is not None for v in self.cells.values())
        self.majority = bool(self.formulas) and len(self.formulas) >= 3 and k >= 0.6 * len(self.formulas) \
            and len(self.formulas) >= 0.6 * filled  # fmt: skip
        self.example = next((r for r, f in sorted(self.formulas.items()) if F.r1c1(f, r, c) == self.pattern), None)
        self.drift: list[str] = []
        self.fixed_example: str | None = None
        if self.majority and self.example is not None:
            f0 = self.formulas[self.example]
            drift = _drifting(f0, reg.sheet)
            if drift and len(self.formulas) >= 2:
                self.drift = drift
                self.fixed_example = F.absolute(f0, lambda sh, ref: (sh, ref) in set(drift_keys(drift)))

    def good(self, r: int) -> str | None:
        if not self.majority or self.example is None:
            return None
        src = self.fixed_example or self.formulas[self.example]
        return F.translate(src, cell_name(self.example, self.c), cell_name(r, self.c))

    def consistent(self, r: int) -> bool:
        f = self.formulas.get(r)
        if f is None:
            return False
        p = F.r1c1(f, r, self.c)
        return p == self.pattern or unwrap(p) == self.pattern


_GUARDS = (re.compile(r'^=IFERROR\((.*),""\)$', re.S), re.compile(r'^=IFNA\((.*),""\)$', re.S),
           re.compile(r'^=IF\([^,()]+=0,"",(.*)\)$', re.S))


def unwrap(pattern: str) -> str:
    """A formula guarded by Bird's own fix (« =IFERROR(…,"") », « =IF(D10=0,"",…) ») compared without its guard."""
    for rx in _GUARDS:
        m = rx.match(pattern)
        if m:
            return "=" + m.group(1)
    return pattern


def drift_keys(drift: list[str]):
    from birds.harness.workbook.refs import split_sheet

    return [split_sheet(d) for d in drift]


def _drifting(f: str, sheet: str) -> list[str]:
    """The relative references of a filled formula that point at a fixed place: a cell or range of ANOTHER sheet
    (a rate, a parameter) and the table argument of a lookup. « Prix!E2 », « A2:B4 »."""
    from openpyxl.formula.tokenizer import Token, Tokenizer

    out = []
    try:
        items = [t for t in Tokenizer(f).items if t.type != Token.WSPACE]
    except Exception:  # noqa: BLE001
        return []
    stack: list[list] = []  # [function, arg index]
    for t in items:
        if t.type == Token.FUNC and t.subtype == Token.OPEN:
            stack.append([t.value[:-1].upper().replace("_XLFN.", ""), 0])
        elif t.type == Token.FUNC and t.subtype == Token.CLOSE:
            stack and stack.pop()
        elif t.type == Token.SEP and t.subtype == Token.ARG and stack:
            stack[-1][1] += 1
        elif t.type == Token.OPERAND and t.subtype == Token.RANGE and "[" not in t.value:
            v = t.value
            if "!" not in v and not re.search(r"\d", v):
                continue
            ref = v.rpartition("!")[2]
            parts = re.findall(r"(\$?)([A-Za-z]{1,3})(\$?)(\d+)", ref)
            if not parts or all(p[2] for p in parts):  # no cell, or every row absolute: it does not drift
                continue
            in_lookup_table = bool(stack) and stack[-1][0] in ("VLOOKUP", "HLOOKUP", "MATCH", "XLOOKUP") and (
                stack[-1][1] == 1 or (stack[-1][0] == "XLOOKUP" and stack[-1][1] == 2))  # fmt: skip
            other_sheet = "!" in v and v.rpartition("!")[0].strip("'").lower() != sheet.lower()
            if in_lookup_table or other_sheet:
                out.append(v)
    return out


def run(book: Book, m: WorkbookMap | None = None, lang: str = "fr") -> list[dict]:
    """The findings of ``book``, ids F1…Fn, each with its proposed ops (``fix``) or None (ask the user)."""
    m = m or build_map(book)
    lg = "en" if lang == "en" else "fr"
    per_cell: dict[tuple[str, int, int], dict] = {}
    others: list[dict] = []
    columns: dict[tuple[str, int], _Column] = {}
    for g in m.all_regions():
        for c in range(g.c0, g.c1 + 1):
            columns[(g.sheet, c)] = _Column(book, g, c)

    def column_of(sheet, r, c):
        g = _region_of(m, sheet, r, c)
        if g is None or not g.r0 <= r <= g.r1:
            return None
        return columns.get((sheet, c))

    def put(code, sheet, r, c, fix, text, **detail):
        if code == "ERR":
            detail.setdefault("err", V.scalar(book.value(sheet, r, c)).code if isinstance(book.value(sheet, r, c),
                                                                                         V.XLError) else "")  # fmt: skip
        key = (sheet, r, c)
        old = per_cell.get(key)
        if old is None or PRIORITY.index(code) < PRIORITY.index(old["code"]):
            per_cell[key] = {"code": code, "sheet": sheet, "cells": [(r, c)], "range": _ref(sheet, r, c),
                             "fix": fix, "text": text, "detail": detail}  # fmt: skip

    # ---- formula cells: errors, lookups, consistency
    for s in book.sheets:
        for (r, c), raw in sorted(s.cells.items()):
            if not (isinstance(raw, str) and raw.startswith("=")):
                continue
            col = column_of(s.name, r, c)
            good = col.good(r) if col else None
            inconsistent = col is not None and col.majority and not col.consistent(r)
            v = book.value(s.name, r, c)
            lk = _lookup_parts(raw)
            if lk and lk[0] in ("VLOOKUP", "HLOOKUP") and len(lk[1]) >= 3:
                fn, args = lk[0], lk[1]
                idx = V.num(args[2].strip()) if re.fullmatch(r"\s*\d+\s*", args[2]) else None
                width = _width(book, s.name, args[1], fn == "HLOOKUP")
                if V.is_num(idx) and width and idx > width:
                    fix = good if inconsistent and good else _set_arg(raw, lk, 2, str(width))
                    put("LOOKUP_IDX", s.name, r, c, _formula_fix(s.name, r, c, fix),
                        _t("LOOKUP_IDX", lg, fn=_fn_name(fn, lg), range=_ref(s.name, r, c), idx=int(idx), width=width))
                approx = len(args) < 4 or args[3].strip().upper() in ("TRUE", "1", "VRAI")
                if approx and not _sorted_key(book, s.name, args[1], fn == "HLOOKUP"):
                    fix = good if inconsistent and good else _set_arg(raw, lk, 3, "FALSE")
                    put("LOOKUP_APPROX", s.name, r, c, _formula_fix(s.name, r, c, fix),
                        _t("LOOKUP_APPROX", lg, fn=_fn_name(fn, lg), range=_ref(s.name, r, c)))
            if isinstance(v, V.XLError) and v != V.CYCLE and not _precedent_error(book, raw, s.name):
                if (s.name, r, c) in book.engine.unchecked:
                    pass
                elif inconsistent and good and not isinstance(_try(book, good, s.name, r, c), V.XLError):
                    put("ERR", s.name, r, c, _formula_fix(s.name, r, c, good), _err_text(v, s.name, r, c, raw, lg))
                elif v == V.DIV0:
                    put("ERR", s.name, r, c, _formula_fix(s.name, r, c, _guard_div(raw)),
                        _err_text(v, s.name, r, c, raw, lg))
                elif v == V.NA and lk:
                    key = book.value(s.name, *_cell_of(lk[1][0], r, c)) if _cell_of(lk[1][0], r, c) else ""
                    put("ERR", s.name, r, c, _formula_fix(s.name, r, c, f'=IFERROR({raw[1:]},"")'),
                        _t("ERR_NA", lg, range=_ref(s.name, r, c), key=V.text(key) if key is not None else "",
                           table=lk[1][1].strip()))
                elif v == V.REF and good and not isinstance(_try(book, good, s.name, r, c), V.XLError):
                    put("ERR", s.name, r, c, _formula_fix(s.name, r, c, good), _err_text(v, s.name, r, c, raw, lg))
                else:
                    put("ERR", s.name, r, c, None, _err_text(v, s.name, r, c, raw, lg))
            elif inconsistent and good:
                put("INCONS", s.name, r, c, _formula_fix(s.name, r, c, good),
                    _t("INCONS", lg, range=_ref(s.name, r, c), got=F.to_display(raw, lg), want=F.to_display(good, lg)))
    # ---- constants typed in a column of formulas
    for (sheet, c), col in columns.items():
        if not col.majority:
            continue
        for r, v in col.cells.items():
            if r in col.formulas or v is None or not V.is_num(v if not isinstance(v, str) else V.num(v)):
                continue
            good = col.good(r)
            if good:
                put("HARDCODE", sheet, r, c, _formula_fix(sheet, r, c, good),
                    _t("HARDCODE", lg, range=_ref(sheet, r, c)))
    # ---- drifting references (one finding per column)
    for (sheet, c), col in columns.items():
        if not col.drift:
            continue
        rows = [r for r in sorted(col.formulas) if col.consistent(r) and (sheet, r, c) not in per_cell]
        if len(rows) < 2:
            continue
        ops = [{"op": "set_formula", "range": _ref(sheet, r, c), "formula": col.good(r), "fill": "none"} for r in rows]
        others.append({"code": "ABS", "sheet": sheet, "cells": [(r, c) for r in rows],
                       "range": compress([(r, c) for r in rows], sheet), "fix": ops,
                       "text": _t("ABS", lg, ref=", ".join(col.drift[:2]), range=compress([(r, c) for r in rows], sheet)),
                       "detail": {"refs": col.drift}})  # fmt: skip
    # ---- text that should be numbers or dates, stray spaces
    for g in m.all_regions():
        s = book.sheet(g.sheet)
        for ci in g.columns:
            cells = [(r, ci.c) for r in range(g.r0, g.r1 + 1)]
            if ci.type in ("number", "date"):
                bad = [(r, c) for r, c in cells if isinstance(s.cells.get((r, c)), str)
                       and not str(s.cells.get((r, c))).startswith("=") and V.is_num(V.num(s.cells.get((r, c))))]  # fmt: skip
                if bad:
                    rng = compress(bad, g.sheet)
                    others.append({"code": "TEXTNUM", "sheet": g.sheet, "cells": bad, "range": rng,
                                   "fix": [{"op": "clean", "range": _ref(g.sheet, r, c),
                                            "do": ["text_to_date" if ci.type == "date" else "text_to_number"]}
                                           for r, c in bad],
                                   "text": _t("TEXTNUM" if len(bad) > 1 else "TEXTNUM1", lg, n=len(bad),
                                           what=(WHAT if len(bad) > 1 else WHAT1)[ci.type][lg], range=rng),
                                   "detail": {"type": ci.type}})  # fmt: skip
            elif ci.type in ("category", "text", "id"):
                bad = [(r, c) for r, c in cells if isinstance(s.cells.get((r, c)), str)
                       and not s.cells[(r, c)].startswith("=") and s.cells[(r, c)] != s.cells[(r, c)].strip()]  # fmt: skip
                if bad:
                    rng = compress(bad, g.sheet)
                    others.append({"code": "TEXTNUM", "sheet": g.sheet, "cells": bad, "range": rng,
                                   "fix": [{"op": "clean", "range": _ref(g.sheet, r, c), "do": ["trim"]} for r, c in bad],
                                   "text": _t("SPACES" if len(bad) > 1 else "SPACES1", lg, n=len(bad), range=rng), "detail": {"type": "spaces"}})  # fmt: skip
    # ---- duplicate rows
    for g in m.all_regions():
        s = book.sheet(g.sheet)
        const_cols = [ci.c for ci in g.columns if not ci.formulas]
        if len(const_cols) < 2 or g.n < 3:
            continue
        seen: dict = {}
        dups = []
        for r in range(g.r0, g.r1 + 1):
            key = tuple(_norm(s.cells.get((r, c))) for c in const_cols)
            if all(k is None for k in key):
                continue
            if key in seen:
                dups.append(r)
            else:
                seen[key] = r
        if dups:
            region = Area(g.sheet, g.header, g.c0, g.r1, g.c1).text()
            others.append({"code": "DUP", "sheet": g.sheet, "cells": [(r, g.c0) for r in dups],
                           "range": compress([(r, g.c0) for r in dups], g.sheet),
                           "fix": [{"op": "dedupe", "region": region, "keep": "first"}],
                           "text": _t("DUP" if len(dups) > 1 else "DUP1", lg, n=len(dups), region=region, rows=", ".join(map(str, dups[:8]))),
                           "detail": {"rows": dups}})  # fmt: skip
    # ---- totals that stop short
    for g in m.all_regions():
        if not g.total_row:
            continue
        s = book.sheet(g.sheet)
        for c in range(g.c0, g.c1 + 1):
            raw = s.cells.get((g.total_row, c))
            mm = _AGG.match(raw) if isinstance(raw, str) else None
            if not mm:
                continue
            from birds.harness.workbook.refs import parse_cell

            (ra, ca), (rb, cb) = parse_cell(mm.group(2)), parse_cell(mm.group(3))
            if ca != c or cb != c or (ra <= g.r0 and rb >= g.r1):
                continue
            want = f"{col_letter(c)}{g.r0}:{col_letter(c)}{g.r1}"
            fixed = raw.replace(f"{mm.group(2)}:{mm.group(3)}", want)
            others.append({"code": "SHORT", "sheet": g.sheet, "cells": [(g.total_row, c)],
                           "range": _ref(g.sheet, g.total_row, c), "fix": _formula_fix(g.sheet, g.total_row, c, fixed),
                           "text": _t("SHORT", lg, range=_ref(g.sheet, g.total_row, c),
                                      got=f"{mm.group(2)}:{mm.group(3)}", want=want),
                           "detail": {}})  # fmt: skip
    out = sorted(per_cell.values(), key=lambda f: (book.sheets.index(book.sheet(f["sheet"])), f["cells"][0][1],
                                                   f["cells"][0][0])) + others  # fmt: skip
    out = out[:MAX_FINDINGS]
    for i, f in enumerate(out, 1):
        f["id"] = f"F{i}"
        f["fixable"] = bool(f["fix"])
        f["cells"] = [list(x) for x in f["cells"]]
    return out


def _norm(v):
    if isinstance(v, str):
        x = V.num(v)
        return x if V.is_num(x) else v.strip().lower()
    if hasattr(v, "year"):
        return V.num(v)
    return v


def _try(book: Book, formula: str, sheet: str, r: int, c: int):
    v, unsupported = F.evaluate_text(book, formula, sheet, r, c, book.engine)
    return v if not unsupported else None


def _cell_of(text: str, r: int, c: int):
    from birds.harness.workbook.refs import parse_cell, split_sheet

    sh, ref = split_sheet(text.strip())
    if sh is not None:
        return None
    try:
        return parse_cell(ref)
    except Exception:  # noqa: BLE001
        return None


def _set_arg(raw: str, lk, i: int, value: str) -> str:
    fn, args, start, end = lk
    args = list(args)
    while len(args) <= i:
        args.append("")
    args[i] = value
    head = raw[:start]
    name = raw[start : raw.index("(", start)]
    return head + name + "(" + ",".join(a for a in args) + ")" + raw[end + 1 :]


def _guard_div(raw: str) -> str:
    """« =C10/D10 » → « =IF(D10=0,"",C10/D10) » when the formula divides by one reference; IFERROR otherwise."""
    m = re.fullmatch(r"=\s*(.+?)\s*/\s*(\$?[A-Z]{1,3}\$?\d+)\s*", raw, re.I)
    if m:
        return f'=IF({m.group(2)}=0,"",{raw[1:]})'
    return f'=IFERROR({raw[1:]},"")'


def _formula_fix(sheet: str, r: int, c: int, formula: str | None):
    if not formula:
        return None
    return [{"op": "set_formula", "range": _ref(sheet, r, c), "formula": formula, "fill": "none"}]


def _t(code: str, lang: str, **kw) -> str:
    return TEXTS[code][lang].format(**kw)


def _err_text(v: V.XLError, sheet: str, r: int, c: int, raw: str, lang: str) -> str:
    key = {"#DIV/0!": "ERR_DIV0", "#REF!": "ERR_REF"}.get(v.code)
    if key:
        return _t(key, lang, range=_ref(sheet, r, c))
    return _t("ERR", lang, err=v.display(lang), range=_ref(sheet, r, c))


PLURAL = {
    "INCONS": {"fr": ("formule incohérente", "formules incohérentes"),
               "en": ("inconsistent formula", "inconsistent formulas")},
    "HARDCODE": {"fr": ("valeur saisie dans une colonne de formules", "valeurs saisies dans une colonne de formules"),
                 "en": ("typed value in a formula column", "typed values in a formula column")},
    "LOOKUP_IDX": {"fr": ("RECHERCHEV hors plage", "RECHERCHEV hors plage"),
                   "en": ("VLOOKUP out of range", "VLOOKUPs out of range")},
    "LOOKUP_APPROX": {"fr": ("recherche approximative risquée", "recherches approximatives risquées"),
                      "en": ("risky approximate lookup", "risky approximate lookups")},
    "ABS": {"fr": ("référence qui glisse", "références qui glissent"), "en": ("drifting reference", "drifting references")},
    "TEXTNUM": {"fr": ("valeur stockée comme texte", "valeurs stockées comme texte"),
                "en": ("value stored as text", "values stored as text")},
    "SPACES": {"fr": ("valeur avec des espaces en trop", "valeurs avec des espaces en trop"),
               "en": ("value with stray spaces", "values with stray spaces")},
    "DUP": {"fr": ("ligne en double", "lignes en double"), "en": ("duplicate row", "duplicate rows")},
    "SHORT": {"fr": ("total incomplet", "totaux incomplets"), "en": ("incomplete total", "incomplete totals")},
}  # fmt: skip


def summary_line(findings: list[dict], lang: str = "fr") -> str:
    """« 5 points à revoir : 1 #DIV/0!, 1 formule incohérente… » (counts of cells, not of findings)."""
    if not findings:
        return ""
    lg = "en" if lang == "en" else "fr"
    counts: dict = {}
    for f in findings:
        if f["code"] == "ERR":
            key = (f["detail"].get("err") or "#VALUE!", None)
            n = 1
        else:
            code = "SPACES" if f["detail"].get("type") == "spaces" else f["code"]
            key = (code, code)
            n = len(f["cells"]) if code in ("TEXTNUM", "SPACES", "DUP") else 1
        counts[key] = counts.get(key, 0) + n
    parts = []
    for (label, code), n in counts.items():
        if code is None:
            from birds.harness.workbook.values import XLError

            parts.append(f"{n} {XLError(label).display(lg)}")
        else:
            one, many = PLURAL[code][lg]
            parts.append(f"{n} {one if n == 1 else many}")
    n = len(findings)
    head = (f"{n} point{'s' if n > 1 else ''} à revoir : " if lg == "fr" else
            f"{n} thing{'s' if n > 1 else ''} to check: ")  # fmt: skip
    return head + ", ".join(parts)


__all__ = ["LABELS", "PLURAL", "TEXTS", "run", "summary_line"]
