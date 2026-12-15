"""Bird's formula engine: Excel formulas parsed (openpyxl's MIT tokenizer, then a Pratt parser to a small AST) and
evaluated without ``eval``, over the cells of a workbook.

The ``formulas`` (EUPL) and ``pycel`` (GPL-3) libraries were refused for their licences: this engine is our own and
bounded (cycle detection, ``MAX_CELLS`` evaluated cells, ``MAX_SECONDS`` per request). About ninety functions are
evaluated (``functions.py``); any other one raises ``Unsupported`` and the cell is labelled « non vérifiable par
Bird »: the formula is kept and written as is, Excel computes it on opening, its value is never guessed.

Also here: the formula as a French reader sees it (``to_display``: SOMME.SI.ENS, « ; ») and as the file stores it
(``to_store``: SUMIFS, « , », ``_xlfn.`` prefixes), the R1C1 pattern of a formula (« =RC[-2]*RC[-1] », to compare
the formulas down a column), translation for fill-down, and the precedents of a formula.
"""

from __future__ import annotations

import re
import sys
import time
from functools import lru_cache

from openpyxl.formula.tokenizer import Token, Tokenizer, TokenizerError

from birds.harness.workbook import values as V
from birds.harness.workbook.funcs_fr import DYNAMIC, FR_EN, XLFN, en_name, fr_name
from birds.harness.workbook.refs import (
    MAX_COL,
    MAX_ROW,
    STRUCTURED_FIELD,
    RefError,
    col_index,
    col_letter,
    compact_range,
    parse_area,
    split_sheet,
)

MAX_CELLS = 200_000
MAX_SECONDS = 2.0
MAX_FORMULA = 8192
_NAME_RE = re.compile(r"^[A-Za-z_\\À-ÿ][\w.À-ÿ]*$")


class FormulaError(ValueError):
    """A formula that cannot be parsed."""


# ---------------------------------------------------------------- parsing


def _tokens(formula: str) -> list[Token]:
    if not formula.startswith("="):
        formula = "=" + formula
    if len(formula) > MAX_FORMULA:
        raise FormulaError("formula too long")
    try:
        items = Tokenizer(formula).items
    except (TokenizerError, ValueError, IndexError) as e:
        raise FormulaError(str(e)) from None
    return [t for t in items if t.type != Token.WSPACE]


class _Parser:
    BP = {"=": 10, "<>": 10, "<": 10, ">": 10, "<=": 10, ">=": 10, "&": 20, "+": 30, "-": 30, "*": 40, "/": 40,
          "^": 50, ":": 80}  # fmt: skip

    def __init__(self, toks: list[Token]):
        self.t = toks
        self.i = 0

    def peek(self) -> Token | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def next(self) -> Token:
        tok = self.peek()
        if tok is None:
            raise FormulaError("unexpected end of formula")
        self.i += 1
        return tok

    def expr(self, rbp: int = 0):
        left = self.prefix()
        while True:
            tok = self.peek()
            if tok is None:
                break
            if tok.type == Token.OP_POST:
                self.next()
                left = ("pct", left)
                continue
            if tok.type != Token.OP_IN:
                break
            bp = self.BP.get(tok.value, 0)
            if bp <= rbp:
                break
            self.next()
            right = self.expr(bp if tok.value != "^" else bp)  # left-associative, like Excel (2^3^2 = 64)
            left = ("bin", tok.value, left, right)
        return left

    def prefix(self):
        tok = self.next()
        if tok.type == Token.OP_PRE:
            operand = self.expr(60)
            return ("un", tok.value, operand)
        if tok.type == Token.OPERAND:
            return _operand(tok)
        if tok.type == Token.FUNC and tok.subtype == Token.OPEN:
            name = en_name(tok.value[:-1])
            args = []
            if self.peek() is not None and self.peek().type == Token.FUNC and self.peek().subtype == Token.CLOSE:
                self.next()
                return ("f", name, args)
            while True:
                nxt = self.peek()
                if nxt is not None and nxt.type == Token.SEP and nxt.subtype == Token.ARG:
                    args.append(("missing",))
                else:
                    if nxt is not None and nxt.type == Token.FUNC and nxt.subtype == Token.CLOSE:
                        args.append(("missing",))
                    else:
                        args.append(self.expr(0))
                sep = self.next()
                if sep.type == Token.FUNC and sep.subtype == Token.CLOSE:
                    break
                if not (sep.type == Token.SEP and sep.subtype == Token.ARG):
                    raise FormulaError(f"unexpected {sep.value!r} in {name}")
            return ("f", name, args)
        if tok.type == Token.PAREN and tok.subtype == Token.OPEN:
            inner = self.expr(0)
            close = self.next()
            if not (close.type == Token.PAREN and close.subtype == Token.CLOSE):
                raise FormulaError("missing )")
            return inner
        if tok.type == Token.ARRAY and tok.subtype == Token.OPEN:
            rows, row = [], []
            while True:
                row.append(self.expr(0))
                sep = self.next()
                if sep.type == Token.ARRAY and sep.subtype == Token.CLOSE:
                    rows.append(row)
                    break
                if sep.type == Token.SEP and sep.subtype == Token.ROW:
                    rows.append(row)
                    row = []
                elif not (sep.type == Token.SEP and sep.subtype == Token.ARG):
                    raise FormulaError("bad array")
            return ("arr", rows)
        raise FormulaError(f"unexpected {tok.value!r}")


def _operand(tok: Token):
    v = tok.value
    if tok.subtype == Token.NUMBER:
        return ("n", float(v))
    if tok.subtype == Token.TEXT:
        return ("s", v[1:-1].replace('""', '"'))
    if tok.subtype == Token.LOGICAL:
        return ("b", v.upper() in ("TRUE", "VRAI"))
    if tok.subtype == Token.ERROR:
        return ("e", v.upper())
    # a reference, a defined name or a structured reference
    if "[" in v:
        m = re.match(r"^([^\[]*)\[(.*)\]$", v)
        if not m:
            return ("e", "#REF!")
        return ("sref", m.group(1), m.group(2))
    sheet, ref = split_sheet(v)
    if ref.upper().endswith("#REF!"):
        return ("e", "#REF!")
    if ":" in ref and "!" in ref.split(":")[1]:  # « A1:Sheet2!B2 »
        return ("e", "#REF!")
    if sheet is not None and ":" in sheet and not sheet.startswith("'"):
        return ("unsupported", "3D")
    # In a formula, CA is a defined name. Only CA:CA denotes the whole column.
    if re.fullmatch(r"[a-zA-Z]{1,3}", ref):
        return ("name", ref, sheet)
    try:
        a = parse_area(ref)
        return ("ref", sheet, a.r0, a.c0, a.r1, a.c1)
    except RefError:
        pass
    if _NAME_RE.match(ref):
        return ("name", ref, sheet)
    return ("e", "#NAME?")


@lru_cache(maxsize=20_000)
def parse(formula: str):
    """The AST of a formula (« =C4*D4 » or « C4*D4 »). Raises FormulaError."""
    p = _Parser(_tokens(formula))
    if not p.t:
        raise FormulaError("empty formula")
    tree = p.expr(0)
    if p.peek() is not None:
        raise FormulaError(f"unexpected {p.peek().value!r}")
    return tree


def functions_in(tree) -> set[str]:
    out: set[str] = set()

    def walk(n):
        if not isinstance(n, tuple):
            return
        if n[0] == "f":
            out.add(n[1])
            for a in n[2]:
                walk(a)
        elif n[0] in ("bin",):
            walk(n[2])
            walk(n[3])
        elif n[0] in ("un", "pct"):
            walk(n[-1])
        elif n[0] == "arr":
            for row in n[1]:
                for x in row:
                    walk(x)

    walk(tree)
    return out


def references(formula: str, sheet: str) -> list[tuple[str, int, int, int, int]]:
    """The cell areas a formula reads directly: (sheet, r0, c0, r1, c1) (names and tables not resolved)."""
    try:
        tree = parse(formula)
    except FormulaError:
        return []
    out = []

    def walk(n):
        if not isinstance(n, tuple):
            return
        if n[0] == "ref":
            out.append((n[1] or sheet, n[2], n[3], n[4], n[5]))
        elif n[0] == "f":
            for a in n[2]:
                walk(a)
        elif n[0] == "bin":
            walk(n[2])
            walk(n[3])
        elif n[0] in ("un", "pct"):
            walk(n[-1])

    walk(tree)
    return out


# ---------------------------------------------------------------- text forms: display (FR), store (EN), R1C1


def _contexts(items: list[Token]) -> dict[int, list[int]]:
    """Group tokens by their enclosing call. Excel array literals keep their own column/row syntax."""
    stack = [-1]
    contexts = {-1: []}
    for i, t in enumerate(items):
        if t.type in (Token.FUNC, Token.ARRAY):
            if t.subtype == Token.OPEN:
                stack.append(i)
                if t.type == Token.FUNC:
                    contexts[i] = []
            elif len(stack) > 1:
                stack.pop()
        elif stack[-1] in contexts:
            contexts[stack[-1]].append(i)
    return contexts


def to_display(formula: str, lang: str = "fr") -> str:
    """The formula as a reader of ``lang`` sees it in Excel: French names and « ; » in French; English otherwise.
    Stored ``_xlfn.`` prefixes are never shown."""
    if not isinstance(formula, str) or not formula.startswith("="):
        return formula
    try:
        items = Tokenizer(formula).items
    except (TokenizerError, ValueError, IndexError):
        return formula
    fr = lang != "en"
    out = [t.value for t in items]
    logical = []
    localized = False
    for start, group in _contexts(items).items():
        decimal = True
        if start >= 0:
            name = en_name(out[start][:-1])
            shown = fr_name(name) if fr else name
            out[start] = shown + "("
            localized |= shown != name
            if fr and not any(items[i].type == Token.SEP for i in group):
                # MAX(1,25) also means the larger of 1 and 25. Keep the dot if accepting this
                # field again would turn a decimal into another argument.
                decimal = shown != name and sum(
                    items[i].subtype == Token.NUMBER and "." in out[i] for i in group
                ) == 1
        if not fr:
            continue
        for i in group:
            t = items[i]
            if t.type == Token.SEP and t.subtype == Token.ARG:
                out[i] = ";"
                localized = True
            elif decimal and t.subtype == Token.NUMBER:
                out[i] = t.value.replace(".", ",")
            elif t.subtype == Token.LOGICAL:
                logical.append(i)
            elif t.subtype == Token.ERROR:
                out[i] = V.XLError(t.value).display("fr")
    # With no French marker the reader cannot distinguish VRAI or FAUX from a named range.
    if localized:
        for i in logical:
            out[i] = "VRAI" if out[i].upper() == "TRUE" else "FAUX"
    return "=" + "".join(out)


# No single argument is valid for these localized functions. In ARRONDI(A1*2,1) a lone
# comma must separate the expression and the precision, even though both sides end in digits.
_MULTI = frozenset({
    "ROUND", "ROUNDUP", "ROUNDDOWN", "POWER", "SUMIF", "SUMIFS", "COUNTIF", "AVERAGEIF", "AVERAGEIFS",
    "COUNTIFS", "CEILING", "FLOOR", "FILTER",
    "MAXIFS", "MINIFS", "IF", "IFS", "IFERROR", "IFNA", "SWITCH", "VLOOKUP", "HLOOKUP", "XLOOKUP", "MATCH",
    "XMATCH", "CHOOSE", "MID", "TEXTJOIN", "SUBSTITUTE", "REPLACE", "FIND", "SEARCH", "TEXT", "EDATE",
    "EOMONTH", "NETWORKDAYS", "WORKDAY", "RANK", "RANK.EQ", "LARGE", "SMALL", "SUBTOTAL", "REPT", "DAYS", "OFFSET",
})


def localized_edits(items: list[Token]) -> dict[int, str]:
    """OOXML spellings for the native editor and edit_office_file. Work per call: a French SI can
    contain an English DATE(2026,12,31). Never rewrite quoted text, sheet names or table references."""
    edits = {}
    decimal = []
    for i, t in enumerate(items):
        if t.subtype == Token.RANGE and re.fullmatch(r"\d{1,3}(?:[\u00a0\u202f]\d{3})+", t.value):
            edits[i] = "".join(t.value.split())
        elif (t.type == Token.WSPACE and 0 < i < len(items) - 1
              and items[i - 1].value.isdecimal() and re.fullmatch(r"\d{3}", items[i + 1].value)):
            edits[i] = ""  # grouped digits, never the intersection of two cell ranges

    french = False
    for start, group in _contexts(items).items():
        decimal.extend(i for i in group if items[i].type == Token.OP_IN and items[i].value == ",")
        if start < 0:
            continue
        indices = [i for i in group if items[i].type == Token.SEP]
        name = items[start].value[:-1].upper()
        translated = name in FR_EN and FR_EN[name] != name
        if translated:
            stored = FR_EN[name]
            edits[start] = ("_xlfn." if stored in XLFN else "") + stored + "("
        semis = [i for i in indices if items[i].value == ";"]
        french |= translated or bool(semis)
        for i in semis:
            edits[i] = ","
        if semis or (translated and len(indices) == 1 and FR_EN[name] not in _MULTI):
            decimal.extend(i for i in indices if items[i].value == ",")
    if french:
        for i, t in enumerate(items):
            if t.subtype == Token.RANGE and t.value.upper() in ("VRAI", "FAUX"):
                edits[i] = FR_EN[t.value.upper()]
    for i in decimal:
        if not 0 < i < len(items) - 1 or not edits.get(i - 1, items[i - 1].value).isdecimal():
            continue
        fraction = items[i + 1].value
        # openpyxl splits 9,12E+3 into 9 / , / 12E / + / 3, but keeps 9,1E+3's exponent together.
        if i + 3 < len(items) and re.fullmatch(r"\d+[Ee]", fraction) and items[i + 2].value in ("+", "-"):
            fraction += items[i + 2].value + items[i + 3].value
        if re.fullmatch(r"\d+(?:[Ee][+-]?\d+)?", fraction):
            edits[i] = "."
    return edits


def to_store(text: str) -> str:
    """A formula typed by the user or written by the model (French or English names, « ; » or « , ») in the form
    Excel stores it: English names, « , » separators, ``_xlfn.`` prefixes for the newer functions."""
    s = (text or "").strip()
    if not s.startswith("="):
        s = "=" + s
    try:
        items = Tokenizer(s).items
    except (TokenizerError, ValueError, IndexError) as e:
        raise FormulaError(str(e)) from None
    out = ["="]
    edits = localized_edits(items)
    for i, t in enumerate(items):
        v = edits.get(i, t.value)
        if t.type == Token.FUNC and t.subtype == Token.OPEN:
            name = en_name(v[:-1])
            v = ("_xlfn." if name in XLFN else "") + name + "("
        elif t.type == Token.WSPACE:
            v = ""  # spaces between tokens dropped (the intersection operator is not written by Bird)
        out.append(v)
    return "".join(out)


def _outside_strings(s: str) -> str:
    return re.sub(r'"(?:[^"]|"")*"|\'(?:[^\']|\'\')*\'', "", s)


_REF_PART = re.compile(r"(\$?)([A-Za-z]{1,3})(\$?)(\d{1,7})")


def r1c1(formula: str, row: int, col: int) -> str:
    """The pattern of a formula, relative to its cell: « =C9*D9 » in E9 → « =RC[-2]*RC[-1] ». Two cells of a column
    hold « the same formula » when their patterns are equal."""
    try:
        items = Tokenizer(formula).items
    except (TokenizerError, ValueError, IndexError):
        return formula
    out = ["="]
    for t in items:
        if t.type == Token.WSPACE:
            continue
        v = t.value
        if t.type == Token.OPERAND and t.subtype == Token.RANGE and "[" not in v:
            sheet, ref = split_sheet(v)

            def sub(m):
                ar, letters, ab, digits = m.group(1), m.group(2), m.group(3), m.group(4)
                try:
                    c = col_index(letters)
                except RefError:
                    return m.group(0)
                r = int(digits)
                rs = f"R{r}" if ab else ("R" if r == row else f"R[{r - row}]")
                cs = f"C{c}" if ar else ("C" if c == col else f"C[{c - col}]")
                return rs + cs

            ref = _REF_PART.sub(sub, ref) if re.fullmatch(r"[$A-Za-z0-9:]+", ref) and re.search(r"\d", ref) else ref
            v = (f"{sheet}!" if sheet is not None else "") + ref
        out.append(v.upper() if t.type == Token.FUNC else v)
    return "".join(out)


_R1C1_REF = re.compile(r"(?<![A-Za-z0-9_.$])R(\[-?\d{1,7}\]|\d{1,7})?C(\[-?\d{1,5}\]|\d{1,5})?(?![A-Za-z0-9_(\[])")


def has_r1c1(formula: str) -> bool:
    """A formula written in R1C1 (« =RC[-2]*RC[-1] »), which no A1 workbook accepts. « RC » alone is a valid column
    name in A1 (RC1), so a reference counts only without a row number after it: RC[-1], R[1]C, R2C3, RC."""
    return isinstance(formula, str) and any(_is_r1c1(m) for m in _R1C1_REF.finditer(_outside_strings(formula)))


def _is_r1c1(m) -> bool:
    rs, cs = m.group(1), m.group(2)
    if rs is None and cs is not None and not cs.startswith("["):
        return False  # « RC12 »: the cell of column RC, row 12, in A1
    return rs is not None or cs is not None or m.group(0) == "RC"


def from_r1c1(formula: str, row: int, col: int) -> str:
    """The A1 formula of an R1C1 one written for the cell (row, col): « =RC[-2]-RC[-1] » in F2 → « =D2-E2 »,
    « R2C1:R4C2 » → « $A$2:$B$4 ». The inverse of ``r1c1``; text inside quotes is kept. Raises ValueError when a
    reference leaves the sheet."""
    def one(m):
        rs, cs = m.group(1), m.group(2)
        if not _is_r1c1(m):
            return m.group(0)
        r_abs, c_abs = bool(rs) and not rs.startswith("["), bool(cs) and not cs.startswith("[")
        r = int(rs) if r_abs else row + (int(rs[1:-1]) if rs else 0)
        c = int(cs) if c_abs else col + (int(cs[1:-1]) if cs else 0)
        if r < 1 or c < 1:
            raise ValueError("reference outside the sheet")
        return ("$" if c_abs else "") + col_letter(c) + ("$" if r_abs else "") + str(r)

    out, quoted = [], False
    for part in re.split(r'("[^"]*")', formula):
        quoted = part.startswith('"') and part.endswith('"') and len(part) >= 2
        out.append(part if quoted else _R1C1_REF.sub(one, part))
    return "".join(out)


def translate(formula: str, origin: str, dest: str) -> str:
    """The formula of ``origin`` (« E4 ») copied to ``dest`` (« E9 »): relative references move (fill-down)."""
    from openpyxl.formula.translate import Translator

    try:
        translator = Translator(formula, origin=origin)
        # Translator treats the last ! as a single sheet prefix and would move only the far endpoint.
        if ":" in formula and formula.count("!") >= 2:
            for token in translator.get_tokens():
                if token.type == Token.OPERAND and token.subtype == Token.RANGE:
                    token.value = compact_range(token.value)
        return translator.translate_formula(dest)
    except Exception:  # noqa: BLE001 - a formula openpyxl cannot translate: kept as is
        return formula


def absolute(formula: str, which=lambda sheet, ref: True) -> str:
    """The formula with the references chosen by ``which(sheet, ref)`` made absolute (« A2:B4 » → « $A$2:$B$4 »)."""
    try:
        items = Tokenizer(formula).items
    except (TokenizerError, ValueError, IndexError):
        return formula
    out = ["="]
    for t in items:
        v = t.value
        if t.type == Token.OPERAND and t.subtype == Token.RANGE and "[" not in v:
            sheet, ref = split_sheet(v)
            if re.fullmatch(r"[$A-Za-z0-9:]+", ref) and re.search(r"\d", ref) and which(sheet, ref):
                prefix = compact_range(v)[:-len(ref)] if sheet is not None else ""
                v = prefix + _REF_PART.sub(lambda m: f"${m.group(2).upper()}${m.group(4)}", ref)
        out.append(v)
    return "".join(out)


# ---------------------------------------------------------------- evaluation


class Engine:
    """Evaluates the formulas of ``book`` (a ``model.Book``) on demand, each cell once (cached)."""

    def __init__(self, book, *, max_cells: int = MAX_CELLS, max_seconds: float = MAX_SECONDS, today=None):
        self.book = book
        self.cache: dict[tuple[str, int, int], object] = {}
        self.unchecked: dict[tuple[str, int, int], str] = {}  # cell → the function Bird does not evaluate
        # A cached Excel result can help us read a file. It cannot certify a new result after an edit.
        # Include dependencies actually evaluated (including named ranges and lazy IF branches).
        self.unverified: set[tuple[str, int, int]] = set()
        self.evaluating: set[tuple[str, int, int]] = set()
        self.max_cells = max_cells
        self.deadline = time.monotonic() + max_seconds
        self.count = 0
        self.today = today
        self.exhausted = False

    # the value of a cell: its constant, or its formula evaluated (datetimes as Excel serial numbers)
    def value(self, sheet: str, r: int, c: int):
        key = (sheet, r, c)
        if key in self.cache:
            if self.evaluating and key in self.unverified:
                self.unverified.update(self.evaluating)
            return self.cache[key]
        raw = self.book.raw(sheet, r, c)
        if not (isinstance(raw, str) and raw.startswith("=") and len(raw) > 1):
            v = V.num(raw) if hasattr(raw, "year") else raw
            if isinstance(v, int) and not isinstance(v, bool):
                v = float(v)
            return v
        if key in self.evaluating:
            return V.CYCLE
        if self.exhausted:
            return self._fallback(key, "budget")
        self.count += 1
        if self.count > self.max_cells or (self.count % 500 == 0 and time.monotonic() > self.deadline):
            self.exhausted = True
            return self._fallback(key, "budget")
        self.evaluating.add(key)
        try:
            v = self.formula(raw, sheet, r, c)
        except V.Unsupported as e:
            v = self._fallback(key, e.name)
        except RecursionError:
            v = self._fallback(key, "depth")
        finally:
            self.evaluating.discard(key)
        self.cache[key] = v
        return v

    def _fallback(self, key, why: str):
        self.unchecked[key] = why
        self.unverified.add(key)
        self.unverified.update(self.evaluating)
        cached = self.book.cached(*key)
        self.cache[key] = cached
        return cached

    def formula(self, formula: str, sheet: str, r: int, c: int):
        """The value of ``formula`` written in ``sheet``!r,c (the cell need not hold it: the formula gate)."""
        try:
            tree = parse(formula)
        except FormulaError:
            return V.NAME
        out = self.eval(tree, (sheet, r, c))
        out = V.scalar(out)
        if out is None:
            return 0.0
        if isinstance(out, int) and not isinstance(out, bool):
            return float(out)
        return out

    def eval(self, n, ctx):
        kind = n[0]
        if kind == "n":
            return n[1]
        if kind == "s":
            return n[1]
        if kind == "b":
            return n[1]
        if kind == "e":
            return V.XLError(n[1])
        if kind == "missing":
            return None
        if kind == "ref":
            sheet = n[1] or ctx[0]
            if not self.book.has_sheet(sheet):
                return V.REF
            r0, c0, r1, c1 = n[2], n[3], n[4], n[5]
            if r1 == MAX_ROW or c1 == MAX_COL:  # whole columns / rows: limited to the used range
                mr, mc = self.book.bounds(sheet)
                r1 = min(r1, max(mr, r0))
                c1 = min(c1, max(mc, c0))
            return V.Range(self, self.book.sheet_name(sheet), r0, c0, r1, c1)
        if kind == "name":
            return self._name(n[1], n[2], ctx)
        if kind == "sref":
            return self._structured(n[1], n[2], ctx)
        if kind == "unsupported":
            raise V.Unsupported(n[1])
        if kind == "arr":
            return [[V.scalar(self.eval(x, ctx)) for x in row] for row in n[1]]
        if kind == "un":
            x = self.eval(n[2], ctx)
            return _map1(x, (lambda a: _neg(a)) if n[1] == "-" else (lambda a: V.num(a)))
        if kind == "pct":
            return _map1(self.eval(n[1], ctx), lambda a: _arith("/", a, 100.0))
        if kind == "bin":
            op = n[1]
            if op == ":":
                return self._union(n, ctx)
            a = self.eval(n[2], ctx)
            b = self.eval(n[3], ctx)
            return _map2(a, b, lambda x, y: _binary(op, x, y))
        if kind == "f":
            from birds.harness.workbook.functions import call

            return call(self, n[1], n[2], ctx)
        raise FormulaError(f"unknown node {kind}")

    def _union(self, n, ctx):
        a, b = self.eval(n[2], ctx), self.eval(n[3], ctx)
        if isinstance(a, V.Range) and isinstance(b, V.Range) and a.sheet == b.sheet:
            return V.Range(self, a.sheet, min(a.r0, b.r0), min(a.c0, b.c0), max(a.r1, b.r1), max(a.c1, b.c1))
        return V.REF

    def _name(self, name: str, sheet: str | None, ctx):
        if sheet is not None:
            if not self.book.has_sheet(sheet):
                return V.REF
            ctx = (self.book.sheet_name(sheet), ctx[1], ctx[2])
        ref = self.book.name_ref(name, ctx[0])
        if ref is None:
            table = self.book.table(name)
            if table is not None:
                return self._structured(name, "#Data", ctx)
            return V.NAME
        if isinstance(ref, (int, float)):
            return float(ref)
        try:
            tree = parse("=" + ref)
        except FormulaError:
            return V.REF
        return self.eval(tree, ctx)

    def _structured(self, table: str, spec: str, ctx):
        """``TPrix[Tarif]``, ``TPrix[[#Data],[Tarif]]``, ``[@Tarif]`` (this row), ``TPrix[#All]``."""
        t = self.book.table(table) if table else self.book.table_at(ctx[0], ctx[1], ctx[2])
        if t is None:
            return V.REF
        sheet, (r0, c0, r1, c1), cols, header, totals = t["sheet"], t["area"], t["columns"], t["header"], t["totals"]
        # The outer pair has already been stripped. A simple field may itself contain escaped brackets.
        parts = [spec]
        if spec.startswith(("[", "@[")):
            parts = [m[1] + m[2] for m in STRUCTURED_FIELD.finditer(spec)] or parts
        dr0 = r0 + (1 if header else 0)
        dr1 = r1 - (1 if totals else 0)
        rr0, rr1 = dr0, dr1
        cc0, cc1 = c0, c1
        this_row = spec.startswith("@[")
        col_parts = []
        for p in parts:
            p = p.strip()
            low = p.lower()
            if low == "#all":
                rr0, rr1 = r0, r1
            elif low == "#data":
                rr0, rr1 = dr0, dr1
            elif low == "#headers":
                rr0 = rr1 = r0
            elif low == "#totals":
                rr0 = rr1 = r1
            elif low in ("#this row", "@") or p.startswith("@"):
                this_row = True
                if p.startswith("@") and len(p) > 1:
                    col_parts.append(p[1:].strip().strip("[]"))
            elif p:
                col_parts.append(p)
        if col_parts:
            idx = []
            names = [c.lower() for c in cols]
            for name in col_parts:
                # MS-XLSX §2.2.2: a tick escapes one special character, including a literal apostrophe.
                name = re.sub(r"'(['#@\[\]])", r"\1", name)
                if name.lower() not in names:
                    return V.REF
                idx.append(names.index(name.lower()))
            cc0, cc1 = c0 + min(idx), c0 + max(idx)
        if this_row:
            rr0 = rr1 = ctx[1]
        return V.Range(self, sheet, rr0, cc0, rr1, cc1)


def _map1(x, fn):
    if isinstance(x, V.Range) and x.height * x.width > 1:
        x = x.rows()
    if isinstance(x, list):
        return [[fn(v) for v in row] for row in V.grid(x)]
    return fn(V.scalar(x))


def _map2(a, b, fn):
    multi = lambda v: (isinstance(v, V.Range) and v.height * v.width > 1) or isinstance(v, list)  # noqa: E731
    if not multi(a) and not multi(b):
        return fn(V.scalar(a), V.scalar(b))
    ga, gb = V.grid(a), V.grid(b)
    h = max(len(ga), len(gb))
    w = max(len(ga[0]) if ga else 0, len(gb[0]) if gb else 0)

    def at(g, i, j):
        gh, gw = len(g), len(g[0]) if g else 0
        ii = 0 if gh == 1 else i
        jj = 0 if gw == 1 else j
        if ii >= gh or jj >= gw:
            return V.NA
        return g[ii][jj]

    return [[fn(at(ga, i, j), at(gb, i, j)) for j in range(w)] for i in range(h)]


def _neg(a):
    x = V.num(a)
    return x if isinstance(x, V.XLError) else -x


def _arith(op: str, a, b):
    x, y = V.num(a), V.num(b)
    if isinstance(x, V.XLError):
        return x
    if isinstance(y, V.XLError):
        return y
    if op == "+":
        return V.clean_number(x + y)
    if op == "-":
        return V.clean_number(x - y)
    if op == "*":
        return V.clean_number(x * y)
    if op == "/":
        return V.DIV0 if y == 0 else V.clean_number(x / y)
    if op == "^":
        try:
            r = x**y
        except (OverflowError, ZeroDivisionError):
            return V.NUM if x != 0 else V.DIV0
        return V.NUM if isinstance(r, complex) else V.clean_number(float(r))
    return V.VALUE


def _binary(op: str, a, b):
    if isinstance(a, V.XLError):
        return a
    if isinstance(b, V.XLError):
        return b
    if op in ("+", "-", "*", "/", "^"):
        return _arith(op, a, b)
    if op == "&":
        ta, tb = V.text(a), V.text(b)
        return ta + tb
    k = V.compare(a, b)
    return {"=": k == 0, "<>": k != 0, "<": k < 0, ">": k > 0, "<=": k <= 0, ">=": k >= 0}.get(op, V.VALUE)


def evaluate_text(book, formula: str, sheet: str, r: int, c: int, engine: Engine | None = None):
    """One formula evaluated as if written in ``sheet``!r,c: (value, unsupported function or '')."""
    eng = engine or Engine(book)
    try:
        return eng.formula(formula, sheet, r, c), ""
    except V.Unsupported as e:
        return None, e.name


def unsupported_in(formula: str) -> set[str]:
    """The functions of ``formula`` Bird does not evaluate (empty: every one is checked)."""
    from birds.harness.workbook.functions import FUNCS

    try:
        return {f for f in functions_in(parse(formula)) if f not in FUNCS}
    except FormulaError:
        return set()


def dynamic_in(formula: str) -> set[str]:
    try:
        return functions_in(parse(formula)) & DYNAMIC
    except FormulaError:
        return set()


sys.setrecursionlimit(max(sys.getrecursionlimit(), 6000))

__all__ = ["Engine", "FormulaError", "absolute", "col_letter", "dynamic_in", "evaluate_text", "functions_in",
           "parse", "r1c1", "references", "to_display", "to_store", "translate", "unsupported_in"]  # fmt: skip
