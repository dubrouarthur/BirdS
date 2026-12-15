"""Patches: the only way a workbook changes. A patch is a short list of typed operations (cells, ranges, formulas,
formats, sheets), validated against the workbook before anything is applied, then applied with openpyxl; it becomes
version N+1. The browser keeps the original file and the patch log; the server replays the log on each request
(``replay``), deterministically, and keeps nothing.

Every formula written passes the formula gate (``gate``): it parses, names only known sheets and names, evaluates
without an error on every target cell (unless it handles errors itself), and — when it replaces formulas to fix
them — gives the same values on the cells that were not faulty. Values typed into cells can never start a formula
(« = », « + », « - », « @ »): formula injection is refused.

Each op returns facts (``{"kind": "formulas_fixed", "n": 12, "range": …}``) from which ``summary.py`` writes the
change summary: never from the model's prose.
"""

from __future__ import annotations

import copy
import datetime as dt
import re
from collections import Counter

from birds.harness.workbook import audit as A
from birds.harness.workbook import chartcache
from birds.harness.workbook import formula as F
from birds.harness.workbook import values as V
from birds.harness.workbook.model import Book, Region, WorkbookError, book_from_openpyxl, build_map
from birds.harness.workbook.numfmt import PRESETS, to_serial
from birds.harness.workbook.refs import (
    MAX_COL,
    MAX_ROW,
    STRUCTURED_FIELD,
    Area,
    RefError,
    cell_name,
    col_index,
    col_letter,
    compact_range,
    parse_area,
    parse_cell,
    quote_sheet,
    split_sheet,
)

MAX_OPS = 20
MAX_CHANGED = 50_000
CONFIRM_OVERWRITE = 200
MAX_DIFF = 400
OPS = ("set_values", "set_formula", "fix", "replace_lookup", "number_format", "style", "col_width", "freeze",
       "to_table", "cond_format", "validation_list", "insert_rows", "delete_rows", "insert_cols", "delete_cols",
       "add_column", "clean", "dedupe", "sort_range", "split_column", "merge_columns", "fill_blanks", "add_sheet",
       "rename_sheet", "delete_sheet", "write_query", "add_chart", "move_chart", "named_range", "clear")  # fmt: skip
DESTRUCTIVE = ("delete_rows", "delete_cols", "dedupe", "delete_sheet")
FILLS = {"header": ("DCE6F2", None), "accent": ("FFF2CC", None), "none": (None, None)}
CF_FILLS = {"bad": ("FFC7CE", "9C0006"), "good": ("C6EFCE", "006100"), "neutral": ("FFEB9C", "9C5700")}
ALIGNS = ("left", "center", "right", "general")
BORDERS = ("bottom", "all", "none")
_HEX = re.compile(r"#?([0-9A-Fa-f]{6})")
_INJECTION = re.compile(r"^\s*[=+\-@]")
_TABLE_NAME = re.compile(r"^[A-Za-z_\\À-ÿ][\w.À-ÿ]{0,250}$")
_KEYS = {
    "set_values": {"range", "values"}, "set_formula": {"range", "formula", "fill"}, "fix": {"finding"},
    "replace_lookup": {"range", "to"}, "number_format": {"range", "format", "custom"},
    "style": {"range", "bold", "italic", "underline", "color", "fill", "align", "wrap", "border", "clear"},
    "col_width": {"sheet", "cols", "width"},
    "freeze": {"sheet", "cell"}, "to_table": {"range", "name", "style"},
    "cond_format": {"range", "rule", "value", "value2", "fill"}, "validation_list": {"range", "items", "from"},
    "insert_rows": {"sheet", "at", "count"}, "delete_rows": {"sheet", "at", "count"},
    "insert_cols": {"sheet", "at", "count"}, "delete_cols": {"sheet", "at", "count"},
    "add_column": {"region", "header", "formula", "values"}, "clean": {"range", "do"},
    "dedupe": {"region", "keys", "keep"}, "sort_range": {"region", "by"},
    "split_column": {"col", "sep", "into"}, "merge_columns": {"region", "cols", "sep", "header"},
    "fill_blanks": {"range", "with", "value"}, "add_sheet": {"name"}, "rename_sheet": {"name", "new_name"},
    "delete_sheet": {"name"}, "write_query": {"query", "to", "as"}, "add_chart": {"sheet", "data", "type", "title", "at"},
    "move_chart": {"sheet", "index", "from", "at"}, "named_range": {"name", "ref"}, "clear": {"range"},
}  # fmt: skip


class PatchError(ValueError):
    """A patch refused before anything is applied (the reason is shown to the user)."""

    def __init__(self, msg: str, fr: str = "", **detail):
        super().__init__(msg)
        self.fr = fr or msg
        self.detail = detail


# ---------------------------------------------------------------- the state replayed per request


class State:
    """An openpyxl workbook and its ``Book`` view, the original file's name and kind."""

    def __init__(self, book: Book):
        self.name = book.name
        self.kind = book.kind
        self.source_format = book.meta.get("source_format")
        self.cache = book.cache
        self.inventory = book.meta.get("inventory") or {}
        self.csv_meta = book.meta.get("csv")
        self.wb = book.wb if book.wb is not None else to_openpyxl(book)
        self.book = book if book.wb is not None else self._view()
        self.book.wb = self.wb
        self.version = 1
        self.history: list[dict] = []  # applied patches: {id, title, facts, origin}

    def _view(self) -> Book:
        b = book_from_openpyxl(self.wb, self.name, self.kind)
        b.cache = self.cache
        b.meta["inventory"] = self.inventory
        if self.csv_meta:
            b.meta["csv"] = self.csv_meta
        return b

    def refresh(self) -> None:
        self.book = self._view()

    @property
    def map(self):
        if getattr(self, "_map_for", None) is not self.book:
            self._map = build_map(self.book)
            self._map_for = self.book
        return self._map


def to_openpyxl(book: Book):
    """A Book read from a CSV as an openpyxl workbook (header bold, frozen, formats kept)."""
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()
    ws = wb.active
    first = True
    for s in book.sheets:
        if not first:
            ws = wb.create_sheet(s.name)
        ws.title = s.name
        first = False
        for (r, c), v in s.cells.items():
            cell = V.put(ws.cell(r, c), v)
            fmt = s.fmts.get((r, c))
            if fmt:
                cell.number_format = fmt
            if (r, c) in s.bold:
                cell.font = Font(bold=True)
        ws.freeze_panes = s.freeze
    return wb


# ---------------------------------------------------------------- references


def _sheet(state: State, name: str | None, default: str | None = None) -> str:
    name = name or default
    if not name:
        raise PatchError("a sheet is needed", "il faut une feuille")
    for ws in state.wb.worksheets:
        if ws.title.lower() == str(name).lower():
            return ws.title
    raise PatchError(f"no sheet named {name!r}", f"aucune feuille « {name} »")


def _main_sheet(state: State) -> str:
    reg = state.map.main_region()
    return reg.sheet if reg else state.wb.worksheets[0].title


def resolve(state: State, text: str, *, default_sheet: str | None = None, data: bool = True) -> Area:
    """« Ventes!E4:E15 », « C:C », « Ventes!CA » (a column header of a region) → a bounded Area of a real sheet."""
    if not isinstance(text, str) or not text.strip():
        raise PatchError("empty range", "plage vide")
    sh, ref = split_sheet(text)
    sheet = _sheet(state, sh, default_sheet or _main_sheet(state))
    try:
        a = parse_area(ref, sheet)
        a = Area(sheet, a.r0, a.c0, a.r1, a.c1)
    except RefError:
        a = _header_area(state, sheet, ref, data)
        if a is None:
            raise PatchError(f"unknown range {text!r}", f"plage inconnue « {text} »") from None
    ws = state.wb[sheet]
    if a.r1 == MAX_ROW:  # a whole column: its used part (the data region's rows when it has one)
        a = Area(sheet, 1, a.c0, max(ws.max_row, 1), a.c1)
    if a.c1 == MAX_COL:
        a = Area(sheet, a.r0, 1, a.r1, max(ws.max_column, 1))
    return a


def _header_area(state: State, sheet: str, name: str, data: bool) -> Area | None:
    for g in state.map.regions.get(sheet, []):
        ci = g.col(name.strip().strip("[]"))
        if ci is not None:
            return Area(sheet, g.r0 if data else g.header, ci.c, g.r1, ci.c)
    return None


def region_of(state: State, text: str) -> Region:
    g = state.map.region(text)
    if g is None:
        a = resolve(state, text)
        g = state.map.region(a.text())
    if g is None:
        raise PatchError(f"no table at {text!r}", f"aucun tableau en « {text} »")
    return g


def _col_of(state: State, g: Region, key) -> int:
    ci = g.col(str(key))
    if ci is None:
        raise PatchError(f"no column {key!r} in {g.id}", f"aucune colonne « {key} » dans {g.id}")
    return ci.c


# ---------------------------------------------------------------- the formula gate


def gate(state: State, formula: str, cells: list[tuple[str, int, int]], *, fill_from: tuple[int, int] | None = None,
         allow_errors: bool = False) -> tuple[str, list, list]:  # fmt: skip
    """(stored formula, values per cell, unchecked cells) or PatchError. ``fill_from``: the formula is written for
    that cell and translated to the others (fill-down)."""
    try:
        stored = F.to_store(formula)
        tree = F.parse(stored)
    except F.FormulaError as e:
        raise PatchError(f"formula rejected: {e}", f"formule refusée : {e}") from None
    if F.dynamic_in(stored):
        raise PatchError("dynamic-array functions are not written (FILTER, UNIQUE, SORT)",
                         "les fonctions matricielles dynamiques ne sont pas écrites (FILTRE, UNIQUE, TRIER)")  # fmt: skip
    _known(state, tree, cells[0][0] if cells else None)
    handles = bool({"IFERROR", "IFNA", "ISERROR", "ISNA", "ISERR"} & F.functions_in(tree)) or allow_errors
    unsupported = F.unsupported_in(stored)
    book = state.book
    eng = F.Engine(book)
    vals, unchecked = [], []
    for sheet, r, c in cells[:2000]:
        f = stored if fill_from is None else F.translate(stored, cell_name(*fill_from), cell_name(r, c))
        if unsupported:
            vals.append(None)
            unchecked.append((sheet, r, c))
            continue
        v = eng.formula(f, sheet, r, c)
        if isinstance(v, V.XLError) and not handles:
            raise PatchError(f"formula rejected: {v.code} in {cell_name(r, c)}",
                             f"formule refusée : {v.display('fr')} en {cell_name(r, c)}", cell=cell_name(r, c))  # fmt: skip
        vals.append(v)
    return stored, vals, unchecked


def _known(state: State, tree, sheet: str | None) -> None:
    def walk(n):
        if not isinstance(n, tuple):
            return
        if n[0] in ("ref", "name"):
            target = n[1] if n[0] == "ref" else n[2]
            if target and not state.book.has_sheet(target):
                raise PatchError(f"unknown sheet {target!r}", f"feuille inconnue « {target} »")
        if n[0] == "name" and state.book.name_ref(n[1], n[2] or sheet) is None and state.book.table(n[1]) is None:
            raise PatchError(f"unknown name {n[1]!r}", f"nom inconnu « {n[1]} »")
        if n[0] == "sref" and n[1] and state.book.table(n[1]) is None:
            raise PatchError(f"unknown table {n[1]!r}", f"tableau inconnu « {n[1]} »")
        if n[0] == "f":
            for a in n[2]:
                walk(a)
        elif n[0] == "bin":
            walk(n[2])
            walk(n[3])
        elif n[0] in ("un", "pct"):
            walk(n[-1])

    walk(tree)


# ---------------------------------------------------------------- validation


def validate(patch, state: State) -> dict:
    """The patch, checked and normalised (ranges inside sheets, known columns, no formula injection), or
    PatchError. Nothing is applied here."""
    if not isinstance(patch, dict):
        raise PatchError("a patch is an object", "un patch est un objet")
    unknown = set(patch) - {"title", "ops", "origin", "id", "confirmed"}
    if unknown:
        raise PatchError(f"unknown keys: {sorted(unknown)}", f"clés inconnues : {sorted(unknown)}")
    ops = patch.get("ops")
    expanded = isinstance(ops, list) and any(isinstance(o, dict) and o.get("fix") for o in ops)  # a stored fix patch
    if not isinstance(ops, list) or not 1 <= len(ops) <= (400 if expanded else MAX_OPS):
        raise PatchError(f"1 to {MAX_OPS} ops", f"de 1 à {MAX_OPS} opérations")
    title = str(patch.get("title") or "").strip()[:80]
    out: list[dict] = []
    findings = None
    for op in ops:
        if not isinstance(op, dict) or op.get("op") not in OPS:
            raise PatchError(f"unknown op {op.get('op') if isinstance(op, dict) else op!r}",
                             "opération inconnue")  # fmt: skip
        extra = set(op) - _KEYS[op["op"]] - {"op", "origin", "fix"}
        if extra:
            raise PatchError(f"unknown keys in {op['op']}: {sorted(extra)}",
                             f"clés inconnues dans {op['op']} : {sorted(extra)}")  # fmt: skip
        if op["op"] == "set_values":
            vals = op.get("values")
            if not isinstance(vals, list) or not all(isinstance(row, list) for row in vals):
                raise PatchError("values is a list of rows", "values est une liste de lignes")
            for row in vals:
                for v in row:
                    if isinstance(v, str) and _INJECTION.match(v) and not re.fullmatch(r"\s*[-+]?\d[\d\s.,]*\s*", v):
                        raise PatchError("a value cannot start a formula (use set_formula)",
                                         "une valeur ne peut pas commencer une formule (utilisez set_formula)")  # fmt: skip
                    if not (v is None or isinstance(v, str | int | float | bool)):
                        raise PatchError("values are text, numbers or booleans", "valeurs : texte, nombres, booléens")
        if op["op"] == "style":
            op = _check_style(op)
        if op["op"] == "move_chart":
            op = _check_chart_move(op)
        for key in ("range", "region", "to", "data"):
            if key in op and op["op"] not in ("write_query",) and not isinstance(op[key], str):
                raise PatchError(f"{key} must be a reference", f"{key} doit être une référence")
        if "fix" in op and op["op"] != "fix" and op["fix"] not in A.LABELS:
            raise PatchError("unknown fix code", "code de correction inconnu")
        if "range" in op:
            a = resolve(state, op["range"])
            if a.size > MAX_CHANGED:
                raise PatchError("too many cells in one op", "trop de cellules en une opération")
        if op["op"] == "fix":  # a finding of the audit: its concrete ops, from ONE audit of the current state
            findings = findings if findings is not None else A.run(state.book, state.map)
            fid = str(op.get("finding") or "").strip().lower()
            f = next((x for x in findings if x["id"].lower() == fid), None)
            if f is None:
                raise PatchError(f"no finding {op.get('finding')!r}", f"aucun point « {op.get('finding')} »")
            if not f["fix"]:
                raise PatchError(f"finding {f['id']} has no automatic fix",
                                 f"le point {f['id']} n'a pas de correction automatique : dites-moi la formule voulue")
            out += [{**sub, "fix": f["code"]} for sub in f["fix"]]
            continue
        out.append(dict(op))
    if len(out) > 400:
        raise PatchError("too many changes in one patch", "trop de changements en un seul patch")
    return {"title": title, "ops": out, "origin": "user" if patch.get("origin") == "user" else "bird",
            **({"id": str(patch["id"])[:40]} if patch.get("id") else {}),
            **({"confirmed": True} if patch.get("confirmed") else {})}  # fmt: skip


def _check_style(op: dict) -> dict:
    """A ``style`` op with its values checked and normalised (colours as « RRGGBB »), or PatchError: booleans for
    bold / italic / underline / wrap / clear, a named fill or a hex colour, a hex text colour or « auto », a known
    alignment and border. Nothing that is not one of these ever reaches openpyxl."""
    out = dict(op)
    for key in ("bold", "italic", "underline", "wrap", "clear"):
        if key in out and not isinstance(out[key], bool):
            raise PatchError(f"style: {key} is true or false", f"mise en forme : {key} vaut vrai ou faux")
    if out.get("clear") is False:
        del out["clear"]
    for key, named in (("fill", tuple(FILLS)), ("color", ("auto",))):
        if key not in out or out[key] is None:
            out.pop(key, None)
            continue
        v = out[key]
        if isinstance(v, str) and v.strip().lower() in named:
            out[key] = v.strip().lower()
            continue
        m = _HEX.fullmatch(v.strip()) if isinstance(v, str) else None
        if m is None:
            raise PatchError(f"style: {key} is a colour like #1F4E79", f"mise en forme : {key} est une couleur du type #1F4E79")
        out[key] = m.group(1).upper()
    for key, allowed in (("align", ALIGNS), ("border", BORDERS)):
        if key not in out or out[key] in (None, ""):
            out.pop(key, None)
        elif out[key] not in allowed:
            raise PatchError(f"style: {key} is one of {', '.join(allowed)}",
                             f"mise en forme : {key} vaut {', '.join(allowed)}")  # fmt: skip
    if not set(out) - {"op", "range", "origin", "fix"}:
        raise PatchError("style: nothing to change", "mise en forme : rien à changer")
    return out


def needs_confirm(patch: dict, state: State) -> str | None:
    """Why the user must confirm this patch first (deletes, overwrites more than 200 filled cells, formulas turned
    into values), or None."""
    for op in patch["ops"]:
        if op["op"] in DESTRUCTIVE:
            return "delete"
        if op["op"] in ("set_values", "clear"):
            a = resolve(state, op["range"])
            ws = state.wb[a.sheet]
            filled = sum(1 for (r, c) in a.cells() if ws._cells.get((r, c)) is not None
                         and ws._cells[(r, c)].value is not None) if a.size < 100_000 else a.size  # fmt: skip
            formulas = sum(1 for (r, c) in a.cells() if state.book.is_formula(a.sheet, r, c)) if a.size < 100_000 else 0
            if filled > CONFIRM_OVERWRITE:
                return "overwrite"
            if formulas:
                return "formulas_to_values"
    return None


# ---------------------------------------------------------------- applying


def apply(state: State, patch: dict, *, lang: str = "fr", with_diff: bool = True) -> dict:
    """Apply a validated patch: {facts, diff, unchecked, version}. Raises PatchError (the state is then unusable:
    the caller replays from the file)."""
    # History restoration consumes the resulting state, never the transient cell diff.
    # Still warm formula dependencies in the same order as for a live edit.
    state.book.compute_all()
    before = _snapshot(state) if with_diff else None
    facts: list[dict] = []
    unchecked: list = []
    touched: set = set()
    for op in patch["ops"]:
        fn = _APPLY[op["op"]]
        got = fn(state, op, touched) or {}
        if got.get("unchecked"):
            unchecked += got.pop("unchecked")
        state.refresh()
        if got:
            # where it acted, for the step the page replays (« voir Bird agir »: steps.py), read once the op is done
            from birds.harness.workbook.steps import target_of

            fact = {"op": op["op"], **got}
            fact["target"] = target_of(state, fact)
            facts.append(fact)
    state.book.compute_all()
    diff = _diff(state, before, _snapshot(state), touched, lang) if before is not None else None
    state.version += 1
    entry = {"title": patch.get("title") or "", "facts": facts, "origin": patch.get("origin", "bird"),
             "version": state.version}  # fmt: skip
    state.history.append(entry)
    return {"facts": facts, "diff": diff, "unchecked": [f"{quote_sheet(s)}!{cell_name(r, c)}" for s, r, c in unchecked],
            "version": state.version}  # fmt: skip


def replay(state: State, patches: list, lang: str = "fr") -> list[dict]:
    """Every patch of the log applied in order (the version is the number applied + 1). A patch that no longer
    applies stops the replay: (results so far, the error) is reported by the caller."""
    out = []
    for p in patches or []:
        clean = validate(p, state)
        out.append(apply(state, clean, lang=lang))
    return out


# ---------------------------------------------------------------- snapshot and diff


def _snapshot(state: State) -> dict:
    book = state.book
    snap = {}
    for s in book.sheets:
        for (r, c), raw in s.cells.items():
            snap[(s.name, r, c)] = (raw, book.value(s.name, r, c) if isinstance(raw, str) and raw.startswith("=")
                                    else raw, s.fmts.get((r, c), "General"))  # fmt: skip
        for (r, c), f in s.fmts.items():
            if (s.name, r, c) not in snap:
                snap[(s.name, r, c)] = (None, None, f)
    return snap


def _same(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    if hasattr(a, "year") and isinstance(b, float):
        return abs(to_serial(a) - b) < 1e-9
    return a == b


def _diff(state: State, before: dict, after: dict, touched: set, lang: str) -> dict:
    from birds.harness.workbook.numfmt import render

    keys = set(before) | set(after)
    changed = []
    for k in keys:
        b = before.get(k, (None, None, "General"))
        a = after.get(k, (None, None, "General"))
        if b[0] == a[0] and _same(b[1], a[1]) and b[2] == a[2]:
            continue
        changed.append(k)
    sheets = [s.name for s in state.book.sheets]
    order = {n: i for i, n in enumerate(sheets)}

    def kind_of(k):
        b = before.get(k, (None, None, "General"))
        a = after.get(k, (None, None, "General"))
        return 0 if _is_f(a[0]) or _is_f(b[0]) else 2 if b[0] == a[0] else 1

    changed.sort(key=lambda k: (kind_of(k), order.get(k[0], 99), k[2], k[1]))
    rows = []
    for k in changed[:MAX_DIFF]:
        b = before.get(k, (None, None, "General"))
        a = after.get(k, (None, None, "General"))
        kind = "format" if b[0] == a[0] and _same(b[1], a[1]) else "formula" if (
            isinstance(a[0], str) and a[0].startswith("=")) or (isinstance(b[0], str) and b[0].startswith("=")) \
            else "value"  # fmt: skip
        rows.append({
            "sheet": k[0], "ref": cell_name(k[1], k[2]), "kind": kind,
            "before": {"f": F.to_display(b[0], lang) if _is_f(b[0]) else None, "t": render(b[1], b[2], lang)},
            "after": {"f": F.to_display(a[0], lang) if _is_f(a[0]) else None, "t": render(a[1], a[2], lang)},
            "error": isinstance(a[1], V.XLError),
        })  # fmt: skip
        rows[-1]["before"]["k"], rows[-1]["after"]["k"] = _vk(b[1]), _vk(a[1])
    counts = Counter(r["kind"] for r in rows)
    return {"cells": rows, "total": len(changed), "counts": dict(counts),
            "changed": [[k[0], k[1], k[2]] for k in changed[:5000]]}  # fmt: skip


def _vk(v) -> str:
    """The kind of a value for the diff: text, number, date, boolean, error, empty."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "b"
    if isinstance(v, V.XLError):
        return "e"
    if hasattr(v, "year"):
        return "d"
    if isinstance(v, int | float):
        return "n"
    return "s"


def _is_f(v) -> bool:
    return isinstance(v, str) and v.startswith("=") and len(v) > 1


# ---------------------------------------------------------------- the ops


def _ws(state: State, sheet: str):
    return state.wb[_sheet(state, sheet)]


def _write_formula(ws, r: int, c: int, f: str) -> None:
    ws.cell(r, c).value = f


def _rename_table_fields(wb, owner, table, changed):
    """Rewrite only structured references to renamed fields, never strings or other tables."""
    from openpyxl.formula.tokenizer import Token, Tokenizer

    def escaped(label):
        return re.sub(r"[\[\]'#@]", lambda m: "'" + m[0], label)

    names = {escaped(old).casefold(): escaped(new) for old, new in changed.items()}
    bounds = parse_area(table.ref)

    def replace(m):
        name = names.get(m[2].casefold())
        return f"[{m[1]}{name}]" if name is not None else m[0]

    def rewrite(text, local):
        if not text or "[" not in text:
            return text
        prefix = "" if text.startswith("=") else "="
        try:
            tokens = Tokenizer(prefix + text).items
        except Exception:  # noqa: BLE001 - preserve unsupported Excel expressions verbatim
            return text
        modified = False
        for token in tokens:
            if token.type != Token.OPERAND or token.subtype != Token.RANGE or "[" not in token.value:
                continue
            name = token.value.partition("[")[0].rpartition("!")[2]
            if (not name and local) or name.casefold() == table.displayName.casefold():
                updated = STRUCTURED_FIELD.sub(replace, token.value)
                modified |= updated != token.value
                token.value = updated
        return ("=" + "".join(t.value for t in tokens))[len(prefix):] if modified else text

    for sheet in wb.worksheets:
        for cell in sheet._cells.values():
            if cell.data_type == "f" and isinstance(cell.value, str) and "[" in cell.value:
                cell.value = rewrite(cell.value, sheet is owner and bounds.contains(cell.row, cell.column))
        for t in sheet.tables.values():
            for col in t.tableColumns:
                for expr in (col.calculatedColumnFormula, col.totalsRowFormula):
                    if expr is not None:
                        expr.text = rewrite(expr.text, t is table)


def _entered_value(cell, value):
    """The grid sends typing and pasted cells as strings, including identifiers and ordinary amounts."""
    if not isinstance(value, str) or cell.number_format == "@":
        return value
    text = value.strip().replace(",", ".")
    if not re.fullmatch(r"[-+]?[0-9]+(?:\.[0-9]+)?", text):
        return value
    integer, _, fraction = text.lstrip("+-").partition(".")
    # Never strip postal-code padding or let Excel round an identifier to 15 significant digits.
    significant = (integer + fraction.rstrip("0")).lstrip("0")
    if (not fraction and len(integer) > 1 and integer.startswith("0")) or len(significant) > 15:
        return value
    number = float(text)
    return value if number == 0 and significant else number


def op_set_values(state, op, touched):
    a = resolve(state, op["range"])
    ws = _ws(state, a.sheet)
    vals = op["values"]
    n = 0
    for i, row in enumerate(vals):
        for j, v in enumerate(row):
            r, c = a.r0 + i, a.c0 + j
            if r > MAX_ROW or c > MAX_COL:
                raise PatchError("values outside the sheet", "valeurs hors de la feuille")
            cell = ws.cell(r, c)
            V.put(cell, _entered_value(cell, v))
            touched.add((a.sheet, r, c))
            n += 1
    for t in ws.tables.values():
        bounds = parse_area(t.ref)
        i = bounds.r0 - a.r0
        if not t.headerRowCount or not 0 <= i < len(vals):
            continue
        renamed = {}
        for c in range(max(a.c0, bounds.c0), min(a.c0 + len(vals[i]), bounds.c1 + 1)):
            if c - bounds.c0 >= len(t.tableColumns):
                continue  # openpyxl initializes an unsaved table on first export
            col = t.tableColumns[c - bounds.c0]
            cell = ws.cell(bounds.r0, c)
            label = str(cell.value) if cell.value is not None else ""
            if label != col.name:
                renamed[col.name] = label
                col.name = label
                V.put(cell, label)
        if renamed:
            if (any(not label.strip() for label in renamed.values())
                    or len({c.name.casefold() for c in t.tableColumns}) != bounds.cols):
                raise PatchError("a table needs unique, non-empty headers",
                                 "un tableau demande des en-têtes uniques et non vides")
            _rename_table_fields(state.wb, ws, t, renamed)
    return {"n": n, "range": a.text()}


def op_clear(state, op, touched):
    a = resolve(state, op["range"])
    ws = _ws(state, a.sheet)
    n = 0
    for r, c in a.cells():
        cell = ws._cells.get((r, c))
        if cell is not None and cell.value is not None:
            cell.value = None
            n += 1
            touched.add((a.sheet, r, c))
    return {"n": n, "range": a.text()}


def _first_row_check(formula: str, a) -> None:
    """A formula filled down a range is the FIRST cell's: refused when every cell it reads on its own sheet is on
    one other row of that range (« =B4+C4 » for D2:D13: each total would add the figures of two rows further down,
    and the last two would read empty cells). Live 11/12/2026, multi-turn journey MB: « ajoute une colonne total »
    wrote D2 = B4 + C4 (the row of the planner's example) and said so. The reason gives the formula of the first
    row, so the model can correct it."""
    if a.rows < 2:
        return
    rows = set()
    for sh, r0, _c0, r1, _c1 in F.references(formula, a.sheet):
        if (sh or a.sheet).lower() != a.sheet.lower():
            continue
        if r0 != r1:
            return  # a range (=SUM(B2:B13)): not this mistake
        rows.add(r0)
    if len(rows) != 1:
        return
    row = next(iter(rows))
    if row == a.r0 or not a.r0 < row <= a.r1 or "$" in formula:
        return
    fixed = F.translate(formula, cell_name(row, a.c0), cell_name(a.r0, a.c0))
    raise PatchError(
        f"the formula is written for the first cell {cell_name(a.r0, a.c0)} and filled down, but it reads row {row}: "
        f"write {fixed}",
        f"la formule est celle de la première cellule {cell_name(a.r0, a.c0)}, recopiée vers le bas, mais elle lit la "
        f"ligne {row} : écris {fixed}")  # fmt: skip


def op_set_formula(state, op, touched):
    a = resolve(state, op["range"])
    fill = op.get("fill") or ("down" if a.rows > 1 else "right" if a.cols > 1 else "none")
    if fill == "down":
        _first_row_check(op["formula"], a)
    cells = [(a.sheet, r, c) for r, c in a.cells()]
    stored, vals, unchecked = gate(state, op["formula"], cells, fill_from=(a.r0, a.c0))
    ws = _ws(state, a.sheet)
    replaced = 0
    for (sheet, r, c) in cells:
        f = stored if (r, c) == (a.r0, a.c0) else F.translate(stored, cell_name(a.r0, a.c0), cell_name(r, c))
        if fill == "none" and (r, c) != (a.r0, a.c0):
            f = stored
        prev = ws.cell(r, c).value
        replaced += isinstance(prev, str) and prev.startswith("=")
        _write_formula(ws, r, c, f)
        touched.add((sheet, r, c))
    kind = "fixed" if op.get("fix") else "formulas_written"
    return {"kind": kind, "code": op.get("fix"), "n": len(cells), "range": a.text(), "formula": stored,
            "replaced": replaced, "unchecked": unchecked}  # fmt: skip


def _lookup_to(formula: str, to: str) -> str | None:
    lk = A._lookup_parts(formula)
    if not lk or lk[0] != "VLOOKUP" or len(lk[1]) < 3:
        return None
    fn, args, start, end = lk
    key, table, idx = args[0].strip(), args[1].strip(), args[2].strip()
    if not re.fullmatch(r"\d+", idx):
        return None
    exact = len(args) > 3 and args[3].strip().upper() in ("FALSE", "0", "FAUX")
    sh, ref = split_sheet(table)
    try:
        a = parse_area(ref)
    except RefError:
        return None
    i = int(idx)
    if i > a.cols or i < 1:
        return None
    prefix = table[: len(table) - len(ref)]

    def col(k):
        r0abs = "$" if "$" in ref.split(":")[0][1:] or ref.startswith("$") else ""
        c_abs = "$" if ref.startswith("$") else ""
        letter = col_letter(a.c0 + k)
        if a.r1 == MAX_ROW:
            return f"{prefix}{c_abs}{letter}:{c_abs}{letter}"
        return f"{prefix}{c_abs}{letter}{r0abs}{a.r0}:{c_abs}{letter}{r0abs}{a.r1}"

    look, ret = col(0), col(i - 1)
    if to == "xlookup":
        inner = f'_xlfn.XLOOKUP({key},{look},{ret},"",{0 if exact else -1})' if not exact else \
            f"_xlfn.XLOOKUP({key},{look},{ret})"  # fmt: skip
    else:
        inner = f"INDEX({ret},MATCH({key},{look},{0 if exact else 1}))"
    return formula[:start] + inner + formula[end + 1 :]


def op_replace_lookup(state, op, touched):
    a = resolve(state, op["range"])
    to = op.get("to") or "xlookup"
    if to not in ("xlookup", "index_match"):
        raise PatchError("to: xlookup or index_match", "to : xlookup ou index_match")
    ws = _ws(state, a.sheet)
    n, same = 0, 0
    for r, c in a.cells():
        raw = ws.cell(r, c).value
        if not (isinstance(raw, str) and "VLOOKUP(" in raw.upper()):
            continue
        new = _lookup_to(raw, to)
        if new is None:
            continue
        before = state.book.value(a.sheet, r, c)
        stored, vals, _ = gate(state, new, [(a.sheet, r, c)], allow_errors=isinstance(before, V.XLError))
        after = vals[0] if vals else None
        if not isinstance(before, V.XLError) and not _same(before, after):
            raise PatchError(f"the new lookup changes {cell_name(r, c)}",
                             f"la nouvelle recherche change la valeur de {cell_name(r, c)}")  # fmt: skip
        same += not isinstance(before, V.XLError)
        ws.cell(r, c).value = stored
        touched.add((a.sheet, r, c))
        n += 1
    if not n:
        raise PatchError("no VLOOKUP in this range", "aucune RECHERCHEV dans cette plage")
    return {"kind": "lookup_replaced", "n": n, "same": same, "to": to, "range": a.text()}


def op_number_format(state, op, touched):
    a = resolve(state, op["range"])
    key = op.get("format") or "number_2"
    if key == "custom":
        fmt = str(op.get("custom") or "")[:60]
        if not fmt or re.search(r"[<>\[\]]{3,}", fmt):
            raise PatchError("custom format missing", "format personnalisé manquant")
    elif key in PRESETS:
        fmt = PRESETS[key]
    else:
        raise PatchError(f"unknown format {key!r}", f"format inconnu « {key} »")
    ws = _ws(state, a.sheet)
    region = state.map.region(a.text())
    n = 0
    for r, c in a.cells():
        if region is not None and r == region.header:
            continue  # a header keeps its text format
        cell = ws.cell(r, c)
        if cell.value is None and a.size > 2000:
            continue
        cell.number_format = fmt
        touched.add((a.sheet, r, c))
        n += 1
    return {"kind": "number_format", "format": key, "n": n, "range": op["range"] if ":" in op["range"] and
            re.search(r"![A-Z]+:[A-Z]+$", op["range"]) else a.text()}  # fmt: skip


def op_style(state, op, touched):
    """Bold, italic, underline, text colour, fill, alignment, wrap, border on a range; ``clear`` first puts the cells
    back to the default look (font, fill, border, alignment, number format « Standard »), values untouched."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    a = resolve(state, op["range"], data=False)
    ws = _ws(state, a.sheet)
    if a.size > 20_000:
        raise PatchError("style: at most 20 000 cells", "mise en forme : 20 000 cellules au plus")
    fill = op.get("fill")
    color = op.get("color")
    thin = Side(style="thin", color="8EA0B8")
    font_keys = [k for k in ("bold", "italic", "underline", "color") if k in op]
    for r, c in a.cells():
        if op.get("clear"):
            cell = ws._cells.get((r, c))
            if cell is None or not cell.has_style:
                if not (font_keys or fill or op.get("align") or "wrap" in op or op.get("border")):
                    continue  # nothing to clear, nothing to set: no empty cell is created
                cell = ws.cell(r, c)
            else:
                cell.font, cell.fill, cell.border, cell.alignment = Font(), PatternFill(fill_type=None), Border(), Alignment()
                cell.number_format = "General"
        else:
            cell = ws.cell(r, c)
        if font_keys:
            f = copy.copy(cell.font)
            under = ("single" if op["underline"] else None) if "underline" in op else f.underline
            tint = f.color if "color" not in op else None if color == "auto" else "FF" + color
            cell.font = Font(name=f.name, size=f.size, bold=op.get("bold", f.bold), italic=op.get("italic", f.italic),
                             color=tint, underline=under, strike=f.strike, vertAlign=f.vertAlign)  # fmt: skip
        if fill:
            rgb = FILLS[fill][0] if fill in FILLS else fill
            cell.fill = PatternFill("solid", fgColor=rgb) if rgb else PatternFill(fill_type=None)
        if op.get("align") or "wrap" in op:
            al = copy.copy(cell.alignment)
            cell.alignment = Alignment(horizontal=op.get("align") or al.horizontal, vertical=al.vertical or "center",
                                       wrap_text=op.get("wrap", al.wrap_text))  # fmt: skip
        if op.get("border") == "bottom":
            cell.border = Border(bottom=thin)
        elif op.get("border") == "all":
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
        elif op.get("border") == "none":
            cell.border = Border()
        touched.add((a.sheet, r, c))
    return {"kind": "style", "n": a.size, "range": a.text(),
            **{k: op[k] for k in ("bold", "italic", "underline", "color", "align", "wrap", "clear") if k in op},
            "bold": op.get("bold"), "fill": fill}  # fmt: skip


def op_col_width(state, op, touched):
    sheet = _sheet(state, op.get("sheet"), _main_sheet(state))
    ws = state.wb[sheet]
    cols = str(op.get("cols") or "").strip() or f"A:{col_letter(max(ws.max_column, 1))}"
    try:
        a = parse_area(cols if ":" in cols else f"{cols}:{cols}")
    except RefError:
        a = _header_area(state, sheet, cols, True)
        if a is None:
            raise PatchError(f"unknown columns {cols!r}", f"colonnes inconnues « {cols} »") from None
    width = op.get("width", "auto")
    c1 = min(a.c1, max(ws.max_column, a.c0))
    for c in range(a.c0, c1 + 1):
        if width == "auto":
            longest = max((len(state.book.display(sheet, r, c)) for r in range(1, min(ws.max_row, 2000) + 1)
                           if not _merged_at(state.book.sheet(sheet), r, c)), default=8)  # fmt: skip
            w = max(8, min(60, longest * 1.15 + 2))
        else:
            try:
                w = float(width)
            except (TypeError, ValueError):
                raise PatchError("width: auto or 8 to 80", "largeur : auto ou 8 à 80") from None
            if not 4 <= w <= 120:
                raise PatchError("width: auto or 8 to 80", "largeur : auto ou 8 à 80")
        ws.column_dimensions[col_letter(c)].width = round(w, 1)
    return {"kind": "col_width", "cols": f"{col_letter(a.c0)}:{col_letter(c1)}", "sheet": sheet, "width": width}


def _merged_at(sheet_data, r, c) -> bool:
    return any(m.contains(r, c) and m.cols > 1 for m in sheet_data.merged)


def op_freeze(state, op, touched):
    sheet = _sheet(state, op.get("sheet"), _main_sheet(state))
    cell = str(op.get("cell") or "").strip().upper()
    if not cell:
        reg = (state.map.regions.get(sheet) or [None])[0]
        cell = f"A{reg.header + 1}" if reg else "A2"
    try:
        r, c = parse_area(cell).r0, parse_area(cell).c0
    except RefError:
        raise PatchError(f"bad cell {cell!r}", f"cellule invalide « {cell} »") from None
    state.wb[sheet].freeze_panes = cell_name(r, c) if (r, c) != (1, 1) else None
    return {"kind": "freeze", "sheet": sheet, "cell": cell_name(r, c), "row": r - 1}


def op_to_table(state, op, touched):
    from openpyxl.worksheet.filters import AutoFilter
    from openpyxl.worksheet.table import Table, TableColumn, TableStyleInfo

    a = resolve(state, op["range"], data=False)
    g = state.map.region(a.text())
    if g is not None and (a.r0 > g.header or a.size == g.n):  # a region's data or id: the table takes its header
        a = Area(g.sheet, g.header, g.c0, g.r1, g.c1)
    ws = _ws(state, a.sheet)
    heads = [ws.cell(a.r0, c).value for c in range(a.c0, a.c1 + 1)]
    if any(h is None or str(h).strip() == "" for h in heads) or len({str(h).lower() for h in heads}) < len(heads):
        raise PatchError("a table needs unique, non-empty headers", "un tableau demande des en-têtes uniques et "
                         "non vides")  # fmt: skip
    for t in state.book.tables.values():
        r0, c0, r1, c1 = t["area"]
        if t["sheet"] == a.sheet and not (a.r1 < r0 or a.r0 > r1 or a.c1 < c0 or a.c0 > c1):
            raise PatchError(f"overlaps table {t['ref']}", f"chevauche un tableau existant ({t['ref']})")
    for m in state.book.sheet(a.sheet).merged:
        if not (a.r1 < m.r0 or a.r0 > m.r1 or a.c1 < m.c0 or a.c0 > m.c1):
            raise PatchError("merged cells inside the range", "cellules fusionnées dans la plage")
    name = str(op.get("name") or "").strip() or _table_name(state, a.sheet)
    name = re.sub(r"[^\w.]", "_", name)
    if not _TABLE_NAME.match(name) or state.book.table(name) or state.book.name_ref(name) is not None:
        name = _table_name(state, a.sheet)
    for c in range(a.c0, a.c1 + 1):
        if not isinstance(ws.cell(a.r0, c).value, str):
            V.put(ws.cell(a.r0, c), str(ws.cell(a.r0, c).value))
    style = {"medium2": "TableStyleMedium2", "light1": "TableStyleLight1", "none": None}.get(op.get("style") or "medium2",
                                                                                           "TableStyleMedium2")  # fmt: skip
    t = Table(displayName=name, ref=f"{cell_name(a.r0, a.c0)}:{cell_name(a.r1, a.c1)}")
    # Openpyxl only infers headers on save, and only for a completely empty column list.
    # A subsequent add_column or structured formula can arrive before that first save.
    t.tableColumns = [TableColumn(id=i, name=str(h)) for i, h in enumerate(heads, 1)]
    t.autoFilter = AutoFilter(ref=t.ref)
    if style:
        t.tableStyleInfo = TableStyleInfo(name=style, showRowStripes=True)
    ws.add_table(t)
    for r, c in a.cells():
        touched.add((a.sheet, r, c))
    return {"kind": "table", "name": name, "range": a.text()}


def _table_name(state: State, sheet: str) -> str:
    base = "T" + re.sub(r"[^\w]", "", sheet.title() if sheet else "Donnees")[:20] or "TDonnees"
    if not _TABLE_NAME.match(base):
        base = "TDonnees"
    name, k = base, 2
    while state.book.table(name) or state.book.name_ref(name) is not None:
        name, k = f"{base}{k}", k + 1
    return name


def op_cond_format(state, op, touched):
    from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, DataBarRule, Rule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.styles.differential import DifferentialStyle

    a = resolve(state, op["range"])
    ws = _ws(state, a.sheet)
    rule_name = op.get("rule")
    bg, fg = CF_FILLS.get(op.get("fill") or "bad", CF_FILLS["bad"])
    fill, font = PatternFill("solid", fgColor=bg, bgColor=bg), Font(color=fg)
    ref = f"{cell_name(a.r0, a.c0)}:{cell_name(a.r1, a.c1)}"

    def number(key):
        v = op.get(key)
        x = V.num(v) if v is not None else V.VALUE
        if not V.is_num(x):
            raise PatchError(f"{rule_name}: a number is needed", f"{rule_name} : il faut un nombre")
        return x

    if rule_name in ("gt", "lt", "ge", "le", "eq"):
        opname = {"gt": "greaterThan", "lt": "lessThan", "ge": "greaterThanOrEqual", "le": "lessThanOrEqual",
                  "eq": "equal"}[rule_name]  # fmt: skip
        rule = CellIsRule(operator=opname, formula=[_num_text(number("value"))], fill=fill, font=font)
    elif rule_name == "between":
        rule = CellIsRule(operator="between", formula=[_num_text(number("value")), _num_text(number("value2"))],
                          fill=fill, font=font)  # fmt: skip
    elif rule_name in ("top_n", "bottom_n"):
        n = int(number("value")) if op.get("value") is not None else 10
        rule = Rule(type="top10", rank=max(1, min(n, 500)), bottom=rule_name == "bottom_n",
                    dxf=DifferentialStyle(fill=fill, font=font))  # fmt: skip
    elif rule_name == "duplicate":
        rule = Rule(type="duplicateValues", dxf=DifferentialStyle(fill=fill, font=font))
    elif rule_name == "data_bar":
        rule = DataBarRule(start_type="min", end_type="max", color="5B9BD5")
    elif rule_name == "color_scale":
        rule = ColorScaleRule(start_type="min", start_color="F8696B", mid_type="percentile", mid_value=50,
                              mid_color="FFEB84", end_type="max", end_color="63BE7B")  # fmt: skip
    else:
        raise PatchError(f"unknown rule {rule_name!r}", f"règle inconnue « {rule_name} »")
    ws.conditional_formatting.add(ref, rule)
    return {"kind": "cond_format", "rule": rule_name, "value": op.get("value"), "range": a.text()}


def _num_text(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else repr(float(x))


def op_validation_list(state, op, touched):
    from openpyxl.worksheet.datavalidation import DataValidation

    a = resolve(state, op["range"])
    ws = _ws(state, a.sheet)
    if op.get("from"):
        src = resolve(state, op["from"])
        formula = f"={quote_sheet(src.sheet)}!${col_letter(src.c0)}${src.r0}:${col_letter(src.c1)}${src.r1}"
        items_n = src.size
    else:
        items = [str(x).replace('"', "").replace(",", " ").strip()[:60] for x in op.get("items") or [] if str(x).strip()]
        if not items or len(items) > 60 or len('","'.join(items)) > 250:
            raise PatchError("1 to 60 short items", "de 1 à 60 éléments courts")
        formula = '"' + ",".join(items) + '"'
        items_n = len(items)
    dv = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=True)
    ws.add_data_validation(dv)
    dv.add(f"{cell_name(a.r0, a.c0)}:{cell_name(a.r1, a.c1)}")
    return {"kind": "validation", "n": items_n, "range": a.text()}


# -- structure: rows and columns inserted / deleted (every reference to them follows)


_PART = re.compile(r"(\$?)([A-Za-z]{1,3})(\$?)(\d{1,7})|(\$?)([A-Za-z]{1,3})(?=:|$)|(\$?)(\d{1,7})(?=:|$)")


def _shift_ref(ref: str, axis: str, at: int, count: int) -> str | None:
    """A1 text (no sheet) shifted for rows (``axis`` « r ») or columns (« c ») inserted (count > 0) or deleted
    (count < 0) at ``at``. None when the reference is deleted entirely."""
    try:
        if ":" not in ref:
            parse_cell(ref)  # a defined name can look like a bare column label
        a = parse_area(ref)
    except RefError:
        return ref
    lo, hi = (a.r0, a.r1) if axis == "r" else (a.c0, a.c1)
    whole = (axis == "r" and a.r1 == MAX_ROW and a.r0 == 1) or (axis == "c" and a.c1 == MAX_COL and a.c0 == 1)
    if whole:
        return ref
    if count > 0:
        lo2 = lo + count if lo >= at else lo
        hi2 = hi + count if hi >= at else hi
    else:
        d0, d1 = at, at - count - 1
        if lo >= d0 and hi <= d1:
            return None
        lo2 = lo if lo < d0 else (d0 if lo <= d1 else lo + count)
        hi2 = hi if hi < d0 else (d0 - 1 if hi <= d1 else hi + count)
    parts = ref.split(":")

    def fix(part: str, new: int) -> str:
        m = re.fullmatch(r"(\$?)([A-Za-z]{1,3})(\$?)(\d{1,7})", part)
        if m:
            if axis == "r":
                return f"{m.group(1)}{m.group(2)}{m.group(3)}{new}"
            return f"{m.group(1)}{col_letter(new)}{m.group(3)}{m.group(4)}"
        m = re.fullmatch(r"(\$?)([A-Za-z]{1,3})", part)
        if m and axis == "c":
            return f"{m.group(1)}{col_letter(new)}"
        m = re.fullmatch(r"(\$?)(\d{1,7})", part)
        if m and axis == "r":
            return f"{m.group(1)}{new}"
        return part

    if len(parts) == 1:
        return fix(parts[0], lo2)
    first_lo = parse_area(parts[0])
    a_first = first_lo.r0 if axis == "r" else first_lo.c0
    if a_first == lo:
        return fix(parts[0], lo2) + ":" + fix(parts[1], hi2)
    return fix(parts[0], hi2) + ":" + fix(parts[1], lo2)


def _rewrite_refs(formula: str, transform) -> str:
    """Only rewrite reference tokens. OOXML rules and defined names often omit the leading =."""
    from openpyxl.formula.tokenizer import Token, Tokenizer

    prefix = "=" if formula.startswith("=") else ""
    try:
        items = Tokenizer(formula if prefix else "=" + formula).items
    except Exception:  # noqa: BLE001
        return formula
    changed = False
    for token in items:
        if token.type == Token.OPERAND and token.subtype == Token.RANGE:
            new = transform(token.value)
            if new != token.value:
                token.value = new
                changed = True
    return prefix + "".join(t.value for t in items) if changed else formula


def shift_formula(formula: str, home: str, target: str, axis: str, at: int, count: int) -> str:
    def shift(value):
        if "[" in value:  # structured references and external workbooks
            return value
        sh, ref = split_sheet(value)
        if (sh or home).lower() != target.lower() or not re.fullmatch(r"[$A-Za-z0-9:]+", ref):
            return value
        new = _shift_ref(ref, axis, at, count)
        if new is None and not home:  # deleted defined name source
            return "#REF!"
        if new == ref:
            return value
        return compact_range(value)[:-len(ref)] + (new or "#REF!")

    return _rewrite_refs(formula, shift)


def _chart_refs(state, sheet, *, rename=False):
    """Shift direct addresses only. A scoped name follows a rename but its definition already shifts."""
    seen = set()
    for home, _, ref, _ in chartcache.sources(state.wb):
        source, address = split_sheet(ref.f)
        if (source or home).lower() != sheet.lower() or id(ref) in seen:
            continue
        try:
            chartcache.direct_area(ref.f, home)
        except RefError:
            if not rename or not source or chartcache.named_definition(state.book, ref.f) is None:
                continue
        seen.add(id(ref))
        yield ref, source, address


def _shift_table(ws, table, axis: str, at: int, count: int) -> None:
    """Keep the native table schema, filters and sort keys aligned with the worksheet cells."""
    from openpyxl.worksheet.table import TableColumn

    ref = _shift_ref(table.ref, axis, at, count)
    if not ref:
        del ws.tables[table.displayName]
        return
    old, new = parse_area(table.ref), parse_area(ref)
    table.ref = ref
    columns = table.tableColumns
    delta = new.cols - old.cols
    pos = max(0, at - old.c0)
    if delta > 0:
        names = {c.name.casefold() for c in columns}
        last_id = max((c.id for c in columns), default=0)
        added = []
        number = 1
        for i in range(delta):
            while f"column{number}" in names:
                number += 1
            name = f"Column{number}"
            number += 1
            added.append(TableColumn(id=last_id + i + 1, name=name))
            if table.headerRowCount:
                V.put(ws.cell(new.r0, new.c0 + pos + i), name)
        columns[pos:pos] = added
    elif delta < 0:
        del columns[pos:pos - delta]

    # Filter indices are zero-based relative to the table. The filter range normally excludes
    # the totals row. Sorting, by contrast, uses absolute worksheet addresses.
    filters = table.autoFilter
    if filters is not None:
        filters.ref = _shift_ref(filters.ref, axis, at, count) if filters.ref else ref
        if delta:
            kept = []
            for f in filters.filterColumn:
                if delta < 0 and pos <= f.colId < pos - delta:
                    continue
                if f.colId >= pos:
                    f.colId += delta
                kept.append(f)
            filters.filterColumn = kept
    for owner in (table, filters):
        order = getattr(owner, "sortState", None)
        if order is None:
            continue
        area = _shift_ref(order.ref, axis, at, count)
        kept = []
        for rule in order.sortCondition:
            key = _shift_ref(rule.ref, axis, at, count)
            if key:
                rule.ref = key
                kept.append(rule)
        if not area or not kept:
            owner.sortState = None
        else:
            order.ref, order.sortCondition = area, kept


def _rewrite_formulas(wb, rewrite) -> int:
    """Update formula consumers on every sheet, even when their own target cells have not moved."""
    n = 0
    for ws in wb.worksheets:
        for cell in ws._cells.values():
            v = cell.value
            if cell.data_type == "f" and isinstance(v, str) and v.startswith("=") and len(v) > 1:
                new = rewrite(v, ws.title)
                if new != v:
                    cell.value = new
                    n += 1
        # Native calculated columns have a second formula used when Excel inserts more records.
        for table in ws.tables.values():
            for column in table.tableColumns:
                for expression in (column.calculatedColumnFormula, column.totalsRowFormula):
                    if expression is not None and expression.text:
                        expression.text = rewrite(expression.text, ws.title)
        for cf in ws.conditional_formatting:
            for rule in cf.rules:
                rule.formula = [rewrite(v, ws.title) for v in rule.formula]
                visual = rule.colorScale or rule.dataBar or rule.iconSet
                if visual:
                    for threshold in visual.cfvo:
                        if threshold.type == "formula" and isinstance(threshold.val, str):
                            threshold.val = rewrite(threshold.val, ws.title)
        for dv in ws.data_validations.dataValidation:
            if dv.formula1:
                dv.formula1 = rewrite(dv.formula1, ws.title)
            if dv.formula2:
                dv.formula2 = rewrite(dv.formula2, ws.title)
    # Names can contain calculations or several areas. Only move explicitly qualified references.
    for owner in [wb, *wb.worksheets]:
        for dn in owner.defined_names.values():
            if dn.attr_text:
                dn.attr_text = rewrite(dn.attr_text, "")
    return n


def _shift_everything(state: State, sheet: str, axis: str, at: int, count: int) -> int:
    """Formulas of every sheet, defined names, tables, merged cells, conditional formats and validations of
    ``sheet``, charts' references, frozen panes: shifted for the rows / columns inserted or deleted."""
    n = _rewrite_formulas(state.wb, lambda v, home: shift_formula(v, home, sheet, axis, at, count))
    ws = state.wb[sheet]
    for t in list(ws.tables.values()):
        _shift_table(ws, t, axis, at, count)
    merged = [str(m) for m in ws.merged_cells.ranges]
    for m in merged:
        ws.merged_cells.remove(m) if hasattr(ws.merged_cells, "remove") else None
    from openpyxl.worksheet.cell_range import MultiCellRange

    ws.merged_cells = MultiCellRange()
    for m in merged:
        new = _shift_ref(m, axis, at, count)
        if new and ":" in new:
            ws.merged_cells.add(new)
    from openpyxl.formatting.formatting import ConditionalFormattingList

    old_cf = ws.conditional_formatting
    ws.conditional_formatting = ConditionalFormattingList()
    for cf in old_cf:
        rngs = [_shift_ref(str(r), axis, at, count) for r in str(cf.sqref).split()]
        rngs = [r for r in rngs if r]
        for rule in cf.rules:
            if rngs:
                ws.conditional_formatting.add(" ".join(rngs), rule)
    kept = []
    for dv in ws.data_validations.dataValidation:
        rngs = [_shift_ref(str(r), axis, at, count) for r in dv.sqref.ranges]
        if any(rngs):
            dv.sqref = MultiCellRange(" ".join(r for r in rngs if r))
            kept.append(dv)
    ws.data_validations.dataValidation = kept
    for ref, _, address in _chart_refs(state, sheet):
        shifted = _shift_ref(address, axis, at, count)
        if shifted is None:
            # Nothing remains to refresh on export. Don't keep displaying deleted data.
            ref.f = "#REF!"
            chartcache.clear_cache(ref)
        elif shifted != address:
            ref.f = compact_range(ref.f)[: -len(address)] + shifted
    if ws.freeze_panes:
        new = _shift_ref(ws.freeze_panes, axis, at, count) if count > 0 else ws.freeze_panes
        ws.freeze_panes = new
    return n


def op_insert_rows(state, op, touched, axis="r", delete=False):
    sheet = _sheet(state, op.get("sheet"), _main_sheet(state))
    at_raw = op.get("at")
    try:
        at = int(at_raw) if axis == "r" else (col_index(str(at_raw)) if not str(at_raw).isdigit() else int(at_raw))
    except (TypeError, ValueError, RefError):
        raise PatchError("at: a row number or a column letter", "at : un numéro de ligne ou une lettre") from None
    count = int(op.get("count") or 1)
    limit = MAX_ROW if axis == "r" else MAX_COL
    if not (1 <= at <= limit and 1 <= count <= 10_000):
        raise PatchError("position out of the sheet", "position hors de la feuille")
    ws = state.wb[sheet]
    if delete:
        (ws.delete_rows if axis == "r" else ws.delete_cols)(at, count)
        n = _shift_everything(state, sheet, axis, at, -count)
    else:
        (ws.insert_rows if axis == "r" else ws.insert_cols)(at, count)
        n = _shift_everything(state, sheet, axis, at, count)
    label = str(at) if axis == "r" else col_letter(at)
    return {"kind": ("delete_" if delete else "insert_") + ("rows" if axis == "r" else "cols"), "n": count,
            "at": label, "sheet": sheet, "formulas_moved": n}  # fmt: skip


def _rows_rewrite(state: State, g: Region, order: list[int]) -> None:
    """Rows ``order`` (source rows of the region) written into the region's data rows from its first one: values,
    formulas translated to their new row, styles."""
    ws = state.wb[g.sheet]
    snap = {}
    for r in order:
        for c in range(g.c0, g.c1 + 1):
            cell = ws._cells.get((r, c))
            snap[(r, c)] = (cell.value if cell else None, copy.copy(cell._style) if cell is not None else None,
                            cell is not None and cell.data_type == "f")  # fmt: skip
    for i, src in enumerate(order):
        dst = g.r0 + i
        for c in range(g.c0, g.c1 + 1):
            v, style, is_f = snap[(src, c)]
            cell = ws.cell(dst, c)
            if is_f and isinstance(v, str):
                cell.value = F.translate(v, cell_name(src, c), cell_name(dst, c)) if src != dst else v
            else:
                V.put(cell, v)
            if style is not None:
                cell._style = style


def op_dedupe(state, op, touched):
    g = region_of(state, op["region"])
    keys = op.get("keys") or [ci.header for ci in g.columns if not ci.formulas]
    cols = [_col_of(state, g, k) for k in keys]
    s = state.book.sheet(g.sheet)
    seen, keep_rows, dropped = {}, [], []
    rows = list(range(g.r0, g.r1 + 1))
    if (op.get("keep") or "first") == "last":
        rows = rows[::-1]
    for r in rows:
        key = tuple(A._norm(s.cells.get((r, c))) for c in cols)
        if key in seen and any(k is not None for k in key):
            dropped.append(r)
        else:
            seen[key] = r
            keep_rows.append(r)
    if not dropped:
        return {"kind": "dedupe", "n": 0, "keys": keys, "range": g.id}
    keep_rows.sort()
    _rows_rewrite(state, g, keep_rows)
    start = g.r0 + len(keep_rows)
    ws = state.wb[g.sheet]
    ws.delete_rows(start, len(dropped))
    _shift_everything(state, g.sheet, "r", start, -len(dropped))
    for (s_, r_, c_) in [(g.sheet, r, c) for r in sorted(dropped) for c in range(g.c0, g.c1 + 1)]:
        touched.add((s_, r_, c_))
    return {"kind": "dedupe", "n": len(dropped), "keys": keys, "range": g.id, "rows": sorted(dropped)}


def op_sort_range(state, op, touched):
    g = region_of(state, op["region"])
    by = op.get("by") or []
    if not isinstance(by, list) or not 1 <= len(by) <= 3:
        raise PatchError("sort by 1 to 3 columns", "trier sur 1 à 3 colonnes")
    keys = []
    for b in by:
        if not isinstance(b, dict) or set(b) - {"col", "dir"} or b.get("dir", "asc") not in ("asc", "desc"):
            raise PatchError("by: [{col, dir: asc|desc}]", "by : [{col, dir : asc|desc}]")
        keys.append((_col_of(state, g, b.get("col")), b.get("dir") == "desc"))
    rows = list(range(g.r0, g.r1 + 1))
    book = state.book

    def key_for(r):
        out = []
        for c, desc in keys:
            v = book.value(g.sheet, r, c)
            # as Excel: errors after the values, blanks last, in both orders
            out.append((v is None, isinstance(v, V.XLError), _SortKey(v, desc)))
        return out

    order = sorted(rows, key=key_for)
    _rows_rewrite(state, g, order)
    for r in rows:
        for c in range(g.c0, g.c1 + 1):
            touched.add((g.sheet, r, c))
    return {"kind": "sort", "by": [b.get("col") for b in by], "desc": [b.get("dir") == "desc" for b in by],
            "range": g.id, "n": len(rows)}  # fmt: skip


class _SortKey:
    __slots__ = ("v", "desc")

    def __init__(self, v, desc):
        self.v = v.code if isinstance(v, V.XLError) else v
        self.desc = desc

    def __lt__(self, other):
        k = V.compare(self.v, other.v) if self.v is not None and other.v is not None else 0
        return k > 0 if self.desc else k < 0

    def __eq__(self, other):
        return V.compare(self.v, other.v) == 0 if self.v is not None and other.v is not None else True


def op_add_column(state, op, touched):
    g = region_of(state, op["region"])
    header = str(op.get("header") or "").strip()[:60]
    if not header:
        raise PatchError("a header is needed", "il faut un en-tête")
    if g.col(header):
        raise PatchError(f"column {header!r} exists", f"la colonne « {header} » existe déjà")
    c = g.c1 + 1
    ws = state.wb[g.sheet]
    if any(ws._cells.get((r, c)) is not None and ws._cells[(r, c)].value is not None
           for r in range(g.header, (g.total_row or g.r1) + 1)):  # fmt: skip
        raise PatchError(f"column {col_letter(c)} is not empty", f"la colonne {col_letter(c)} n'est pas vide")
    hcell = V.put(ws.cell(g.header, c), header)
    left = ws.cell(g.header, g.c1)
    hcell._style = copy.copy(left._style)
    touched.add((g.sheet, g.header, c))
    out = {"kind": "add_column", "header": header, "col": col_letter(c), "range": Area(g.sheet, g.r0, c, g.r1, c).text()}
    if op.get("formula"):
        sub = {"range": Area(g.sheet, g.r0, c, g.r1, c).text(), "formula": op["formula"], "fill": "down"}
        got = op_set_formula(state, sub, touched)
        out.update({"formula": got["formula"], "n": got["n"], "unchecked": got.get("unchecked")})
    elif op.get("values"):
        vals = op["values"]
        for i, v in enumerate(vals[: g.n]):
            if isinstance(v, str) and _INJECTION.match(v):
                raise PatchError("a value cannot start a formula", "une valeur ne peut pas commencer une formule")
            V.put(ws.cell(g.r0 + i, c), v)
            touched.add((g.sheet, g.r0 + i, c))
        out["n"] = min(len(vals), g.n)
    if g.table:
        t = state.wb[g.sheet].tables[g.table]
        a = parse_area(t.ref)
        if a.c1 == g.c1:
            t.ref = f"{cell_name(a.r0, a.c0)}:{cell_name(a.r1, c)}"
            from openpyxl.worksheet.table import TableColumn

            next_id = max((col.id for col in t.tableColumns), default=0) + 1
            t.tableColumns.append(TableColumn(id=next_id, name=header))
            if t.autoFilter is not None:
                filtered = parse_area(t.autoFilter.ref or t.ref)
                t.autoFilter.ref = f"{cell_name(filtered.r0, filtered.c0)}:{cell_name(filtered.r1, c)}"
    return out


def _parse_date_text(s: str):
    s = s.strip()
    for rx, order in ((r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", "dmy"), (r"(\d{4})-(\d{1,2})-(\d{1,2})", "ymd")):
        m = re.fullmatch(rx, s)
        if m:
            a, b, c = (int(x) for x in m.groups())
            try:
                return dt.datetime(c, b, a) if order == "dmy" else dt.datetime(a, b, c)
            except ValueError:
                return None
    return None


def op_clean(state, op, touched):
    a = resolve(state, op["range"])
    ws = _ws(state, a.sheet)
    todo = op.get("do") or ["trim"]
    allowed = {"trim", "text_to_number", "text_to_date", "proper", "upper", "lower"}
    if not isinstance(todo, list) or not set(todo) <= allowed:
        raise PatchError(f"do: {sorted(allowed)}", f"do : {sorted(allowed)}")
    n = 0
    for r, c in a.cells():
        cell = ws._cells.get((r, c))
        if cell is None or not isinstance(cell.value, str) or cell.data_type == "f":
            continue
        v0 = v = cell.value
        if "trim" in todo:
            v = re.sub(r"\s+", " ", v).strip()
        if "proper" in todo:
            v = re.sub(r"[A-Za-zÀ-ÿ]+", lambda m: m.group(0)[0].upper() + m.group(0)[1:].lower(), v)
        if "upper" in todo:
            v = v.upper()
        if "lower" in todo:
            v = v.lower()
        new = v
        if "text_to_date" in todo:
            d = _parse_date_text(v)
            if d is not None:
                new = d
                if cell.number_format in ("General", "@"):
                    cell.number_format = "dd/mm/yyyy"
        if "text_to_number" in todo and isinstance(new, str):
            x = V.num(v)
            if V.is_num(x):
                new = x if not float(x).is_integer() else int(x)
                if cell.number_format == "@":
                    cell.number_format = "General"
        if new != v0:
            V.put(cell, new)
            touched.add((a.sheet, r, c))
            n += 1
    return {"kind": "clean", "code": op.get("fix"), "do": todo, "n": n, "range": a.text()}


def op_fill_blanks(state, op, touched):
    a = resolve(state, op["range"])
    ws = _ws(state, a.sheet)
    how = op.get("with") or "above"
    n = 0
    for c in range(a.c0, a.c1 + 1):
        last, last_f = None, False
        for r in range(a.r0, a.r1 + 1):
            cell = ws._cells.get((r, c))
            v = cell.value if cell is not None else None
            if v is not None and v != "":
                last, last_f = v, cell.data_type == "f"
                continue
            new = last if how == "above" else 0 if how == "zero" else op.get("value")
            if how == "above" and last_f and isinstance(new, str):
                ws.cell(r, c).value = new = F.translate(new, cell_name(r - 1, c), cell_name(r, c))
                last = new
                touched.add((a.sheet, r, c))
                n += 1
                continue
            if how != "above" and isinstance(new, str) and _INJECTION.match(new):
                raise PatchError("a value cannot start a formula", "une valeur ne peut pas commencer une formule")
            if new is None:
                continue
            V.put(ws.cell(r, c), new)
            touched.add((a.sheet, r, c))
            n += 1
    return {"kind": "fill_blanks", "with": how, "n": n, "range": a.text()}


def op_split_column(state, op, touched):
    a = resolve(state, op["col"])
    g = state.map.region(a.text())
    if g is None:
        raise PatchError("split a column of a table", "scinder une colonne d'un tableau")
    sep = op.get("sep") if op.get("sep") not in (None, "") else " "
    into = [str(x).strip()[:40] for x in op.get("into") or [] if str(x).strip()]
    if not 2 <= len(into) <= 4:
        raise PatchError("into: 2 to 4 headers", "into : 2 à 4 en-têtes")
    ws = state.wb[g.sheet]
    c_new = g.c1 + 1
    for k in range(len(into)):
        c = c_new + k
        if any(ws._cells.get((r, c)) is not None and ws._cells[(r, c)].value is not None
               for r in range(g.header, g.r1 + 1)):  # fmt: skip
            raise PatchError(f"column {col_letter(c)} is not empty", f"la colonne {col_letter(c)} n'est pas vide")
    for k, h in enumerate(into):
        V.put(ws.cell(g.header, c_new + k), h)._style = copy.copy(ws.cell(g.header, g.c1)._style)
    for r in range(g.r0, g.r1 + 1):
        v = ws.cell(r, a.c0).value
        parts = str(v).split(sep, len(into) - 1) if v is not None else []
        for k in range(len(into)):
            if k < len(parts):
                V.put(ws.cell(r, c_new + k), parts[k].strip())  # « =… » stays text
                touched.add((g.sheet, r, c_new + k))
    return {"kind": "split", "col": col_letter(a.c0), "into": into, "n": g.n, "sheet": g.sheet}


def op_merge_columns(state, op, touched):
    g = region_of(state, op.get("region") or _main_region_id(state))
    cols = [_col_of(state, g, k) for k in op.get("cols") or []]
    if not 2 <= len(cols) <= 6:
        raise PatchError("cols: 2 to 6 columns", "cols : 2 à 6 colonnes")
    header = str(op.get("header") or "").strip()[:60] or " ".join(state.book.display(g.sheet, g.header, c) for c in cols)
    sep = op.get("sep") if op.get("sep") is not None else " "
    sub = {"region": g.id, "header": header, "values": [
        sep.join(state.book.display(g.sheet, r, c) for c in cols if state.book.display(g.sheet, r, c))
        for r in range(g.r0, g.r1 + 1)]}  # fmt: skip
    got = op_add_column(state, sub, touched)
    return {**got, "kind": "merge_columns", "cols": [col_letter(c) for c in cols]}


def _main_region_id(state: State) -> str:
    g = state.map.main_region()
    if g is None:
        raise PatchError("no table in this workbook", "aucun tableau dans ce classeur")
    return g.id


def _check_sheet_name(state: State, name: str) -> str:
    name = str(name or "").strip()
    if not name or len(name) > 31 or re.search(r"[\\/*?:\[\]]", name) or name.startswith("'"):
        raise PatchError("a sheet name: 1 to 31 characters, without \\ / * ? : [ ]",
                         "un nom de feuille : 1 à 31 caractères, sans \\ / * ? : [ ]")  # fmt: skip
    return name


def op_add_sheet(state, op, touched):
    name = _check_sheet_name(state, op.get("name"))
    if state.book.has_sheet(name):
        raise PatchError(f"sheet {name!r} exists", f"la feuille « {name} » existe déjà")
    state.wb.create_sheet(name)
    return {"kind": "add_sheet", "name": name}


def op_rename_sheet(state, op, touched):
    old = _sheet(state, op.get("name"))
    new = _check_sheet_name(state, op.get("new_name"))
    if state.book.has_sheet(new) and new.lower() != old.lower():
        raise PatchError(f"sheet {new!r} exists", f"la feuille « {new} » existe déjà")
    escaped = old.replace("'", "''").lower()

    def rename(value):
        sh, ref = split_sheet(value)
        return f"{quote_sheet(new)}!{ref}" if sh and sh.lower() == old.lower() else value

    _rewrite_formulas(state.wb, lambda v, _: _rewrite_refs(v, rename) if escaped in v.lower() else v)
    for link, source, address in _chart_refs(state, old, rename=True):
        if source:
            link.f = f"{quote_sheet(new)}!{address}"
    ws = state.wb[old]
    if old != new and old.lower() == new.lower():
        # Openpyxl otherwise treats the sheet itself as a duplicate and appends "1".
        ws.title = "_rename" if old.lower() != "_rename" else "_rename_"
    ws.title = new
    return {"kind": "rename_sheet", "name": old, "new_name": new}


def op_delete_sheet(state, op, touched):
    name = _sheet(state, op.get("name"))
    if len(state.wb.worksheets) < 2:
        raise PatchError("a workbook keeps one sheet at least", "un classeur garde au moins une feuille")
    refs = 0
    for ws in state.wb.worksheets:
        if ws.title == name:
            continue
        for cell in ws._cells.values():
            v = cell.value
            if cell.data_type == "f" and isinstance(v, str) and v.startswith("=") and any(
                    (sh or "").lower() == name.lower() for sh, *_ in F.references(v, ws.title)):  # fmt: skip
                refs += 1
    del state.wb[name]
    return {"kind": "delete_sheet", "name": name, "broken": refs}


def op_named_range(state, op, touched):
    from openpyxl.workbook.defined_name import DefinedName

    name = str(op.get("name") or "").strip()
    if not _TABLE_NAME.match(name) or re.fullmatch(r"[A-Za-z]{1,3}\d+", name) or state.book.table(name):
        raise PatchError(f"bad name {name!r}", f"nom invalide « {name} »")
    a = resolve(state, op.get("ref") or "")
    ref = f"{quote_sheet(a.sheet)}!${col_letter(a.c0)}${a.r0}" + (
        f":${col_letter(a.c1)}${a.r1}" if a.size > 1 else "")  # fmt: skip
    if name in state.wb.defined_names:
        del state.wb.defined_names[name]
    state.wb.defined_names[name] = DefinedName(name, attr_text=ref)
    return {"kind": "named_range", "name": name, "ref": ref}


def op_add_chart(state, op, touched):
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference

    from birds.canvas import excel_charts
    from birds.canvas.birdsheet import BookError

    a = resolve(state, op.get("data") or "")
    sheet = _sheet(state, op.get("sheet"), a.sheet)
    if a.cols < 2 or a.rows < 2 or a.rows > 2000:
        raise PatchError("chart data: labels and at least one series", "données du graphique : étiquettes et une "
                         "série au moins")  # fmt: skip
    kind = op.get("type") or "bar"
    src = state.wb[a.sheet]
    title = str(op.get("title") or "").strip()[:80]
    if kind in ("bar", "hbar", "line", "pie", "donut"):
        # Replay old patches exactly, including their dimensions and chart anchors.
        from openpyxl.chart import DoughnutChart

        chart = {"bar": BarChart, "hbar": BarChart, "line": LineChart, "pie": PieChart, "donut": DoughnutChart}[kind]()
        if kind == "hbar":
            chart.type = "bar"
        chart.add_data(Reference(src, min_col=a.c0 + 1, min_row=a.r0, max_col=a.c1, max_row=a.r1), titles_from_data=True)
        chart.set_categories(Reference(src, min_col=a.c0, min_row=a.r0 + 1, max_row=a.r1))
        if title:
            chart.title = title
        chart.width, chart.height = 16, 8
    else:
        try:
            chart = excel_charts.build(src, kind, a.r0, a.r1, list(range(a.c0, a.c1 + 1)), title)
        except BookError as exc:
            raise PatchError(str(exc), f"Graphique Excel impossible avec cette plage ({kind}).") from exc
    at = str(op.get("at") or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{1,3}\d{1,7}", at):
        ws = state.wb[sheet]
        r, c = max(1, a.r0), min(MAX_COL, max(ws.max_column, a.c1) + 2)
        # beside the data, below the charts already there (never one chart drawn over another)
        taken = []  # A legacy chart covers about 18 rows. Radar and large horizontal charts need more.
        for ch in getattr(ws, "_charts", []):
            anc = ch.anchor
            if isinstance(anc, str) and re.fullmatch(r"[A-Z]{1,3}\d{1,7}", anc):
                taken.append((*parse_cell(anc), ch.height))
            elif getattr(anc, "_from", None) is not None:
                height = getattr(getattr(anc, "ext", None), "cy", 0) / 360000
                taken.append((anc._from.row + 1, anc._from.col + 1, height))
        while any(-(max(18, chart.height * 2)) < r - tr < max(18, h * 2) and abs(c - tc) < 9
                  for tr, tc, h in taken) and r < 10_000:
            r += 18
        at = cell_name(r, c)
    state.wb[sheet].add_chart(chart, at)
    return {"kind": "chart", "type": kind, "title": title, "data": a.text(), "sheet": sheet, "at": at}


def _check_chart_move(op):
    if not isinstance(op.get("sheet"), str) or not op["sheet"].strip():
        raise PatchError("a sheet is needed", "il faut une feuille")
    if type(op.get("index")) is not int or op["index"] < 0:
        raise PatchError("invalid chart index", "numéro de graphique invalide")
    out = dict(op)
    for key in ("from", "at"):
        try:
            ref = op.get(key)
            out[key] = cell_name(*parse_cell(ref if isinstance(ref, str) else ""))
        except RefError:
            raise PatchError("chart position must be a cell like C18",
                             "la position du graphique doit être une cellule comme C18") from None
    if out["from"] == out["at"]:
        raise PatchError("the chart is already there", "le graphique se trouve déjà ici")
    return out


def op_move_chart(state, op, touched):
    """Translate the existing Excel drawing. Never recreate the chart or its series, style or extents."""
    sheet = _sheet(state, op["sheet"])
    charts = state.wb[sheet]._charts
    index = op["index"]
    if index >= len(charts):
        raise PatchError("chart not found", "graphique introuvable")
    chart = charts[index]
    anchor = chart.anchor
    start = getattr(anchor, "_from", None)
    if isinstance(anchor, str):  # A chart added in this patch log has not been saved to XLSX yet.
        try:
            old = parse_cell(anchor)
        except RefError:
            raise PatchError("invalid chart position", "position de graphique invalide") from None
    elif start is not None:
        old = (start.row + 1, start.col + 1)
    else:
        raise PatchError("the chart is not anchored to a cell", "ce graphique n’est pas ancré à une cellule")
    if old != parse_cell(op["from"]):
        raise PatchError("the chart has moved, refresh the sheet",
                         "le graphique a changé de position, actualisez la feuille")
    row, col = parse_cell(op["at"])
    if start is None:
        chart.anchor = op["at"]
    else:
        end = getattr(anchor, "to", None)
        if end is not None:  # Excel two-cell anchor: keep both offsets and the original span.
            r, c = end.row + row - old[0], end.col + col - old[1]
            if not (0 <= r < MAX_ROW and 0 <= c < MAX_COL):
                raise PatchError("the chart would extend beyond the sheet", "le graphique dépasserait de la feuille")
            end.row, end.col = r, c
        start.row, start.col = row - 1, col - 1
    return {"kind": "move_chart", "sheet": sheet, "index": index, "from": op["from"], "at": op["at"]}


def op_write_query(state, op, touched):
    from birds.harness.workbook.query import QueryError, run_query, write_result

    q = op.get("query")
    if not isinstance(q, dict):
        raise PatchError("query is an object", "query est un objet")
    try:
        res = run_query(state, q, lang="fr")
    except QueryError as e:
        raise PatchError(str(e), getattr(e, "fr", str(e))) from None
    to = str(op.get("to") or "").strip() or "Synthèse!A1"
    sh, ref = split_sheet(to)
    sheet = sh or _main_sheet(state)
    created = False
    if not state.book.has_sheet(sheet):
        _check_sheet_name(state, sheet)
        state.wb.create_sheet(sheet)
        created = True
        state.refresh()
    try:
        a = parse_area(ref or "A1")
    except RefError:
        raise PatchError(f"bad target {to!r}", f"cible invalide « {to} »") from None
    as_ = op.get("as") or "formulas"
    got = write_result(state, res, sheet, a.r0, a.c0, as_formulas=as_ == "formulas", touched=touched)
    return {"kind": "write_query", "sheet": sheet, "created": created, "range": got["range"],
            "formulas": got["formulas"], "title": res.get("title"), "n": got["n"], "fn": got.get("fn"),
            "unchecked": got.get("unchecked")}  # fmt: skip


_APPLY = {
    "set_values": op_set_values, "set_formula": op_set_formula, "replace_lookup": op_replace_lookup,
    "number_format": op_number_format, "style": op_style, "col_width": op_col_width, "freeze": op_freeze,
    "to_table": op_to_table, "cond_format": op_cond_format, "validation_list": op_validation_list,
    "insert_rows": op_insert_rows, "delete_rows": lambda s, o, t: op_insert_rows(s, o, t, "r", True),
    "insert_cols": lambda s, o, t: op_insert_rows(s, o, t, "c", False),
    "delete_cols": lambda s, o, t: op_insert_rows(s, o, t, "c", True),
    "add_column": op_add_column, "clean": op_clean, "dedupe": op_dedupe, "sort_range": op_sort_range,
    "split_column": op_split_column, "merge_columns": op_merge_columns, "fill_blanks": op_fill_blanks,
    "add_sheet": op_add_sheet, "rename_sheet": op_rename_sheet, "delete_sheet": op_delete_sheet,
    "write_query": op_write_query, "add_chart": op_add_chart, "move_chart": op_move_chart,
    "named_range": op_named_range, "clear": op_clear,
}  # fmt: skip


def fix_all(state: State, codes: set | None = None) -> dict | None:
    """The patch « Tout corriger »: every finding with an automatic fix (deletions excepted: they are proposed on
    their own, with a confirmation)."""
    found = [f for f in A.run(state.book, state.map) if f["fixable"] and (codes is None or f["code"] in codes)]
    ops = [{"op": "fix", "finding": f["id"]} for f in found
           if not any(x["op"] in DESTRUCTIVE for x in f["fix"])][:MAX_OPS]  # fmt: skip
    if not ops:
        return None
    return {"title": "Corrections du classeur", "ops": ops}


def fix_patch(state: State, ids: list[str]) -> dict | None:
    """The patch fixing the findings ``ids`` (those with an automatic fix)."""
    ops = [{"op": "fix", "finding": i} for i in ids][:MAX_OPS]
    return {"title": "Corrections du classeur", "ops": ops} if ops else None


__all__ = ["DESTRUCTIVE", "MAX_OPS", "OPS", "PatchError", "State", "WorkbookError", "apply", "fix_all", "gate",
           "fix_patch", "needs_confirm", "replay", "resolve", "shift_formula", "to_openpyxl", "validate"]  # fmt: skip
