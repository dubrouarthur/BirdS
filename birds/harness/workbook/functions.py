"""The functions Bird's formula engine evaluates (about ninety), with Excel's own rules: blanks, text and booleans in
ranges skipped by SUM / AVERAGE, criteria strings (« >=10 », « <>Nord », wildcards) for SUMIFS and friends, exact
and approximate lookups, Excel serial dates. Any other function raises ``Unsupported`` (never guessed)."""

from __future__ import annotations

import calendar
import datetime as dt
import math
import re
import statistics

from birds.harness.workbook import values as V
from birds.harness.workbook.numfmt import from_serial, render, to_serial

FUNCS: dict = {}
LAZY = {"IF", "IFERROR", "IFNA", "IFS", "SWITCH", "CHOOSE", "ROW", "COLUMN", "ROWS", "COLUMNS", "ISBLANK", "AND",
        "OR"}  # fmt: skip


def fn(*names):
    def deco(f):
        for n in names:
            FUNCS[n] = f
        return f

    return deco


def call(engine, name: str, nodes: list, ctx):
    f = FUNCS.get(name)
    if f is None:
        raise V.Unsupported(name)
    if name in LAZY:
        return f(engine, nodes, ctx)
    args = [engine.eval(n, ctx) for n in nodes]
    return f(engine, args, ctx)


def _err(args):
    for a in args:
        if isinstance(a, V.XLError):
            return a
    return None


def _need(args, lo: int, hi: int | None = None):
    hi = lo if hi is None else hi
    if not lo <= len(args) <= hi:
        return V.VALUE
    return None


def numbers(args, *, count_text: bool = False):
    """The numbers of SUM-like arguments: from ranges, numbers only; typed directly, coerced. (list, error)."""
    out: list[float] = []
    for a in args:
        if isinstance(a, V.Range) or isinstance(a, list):
            for v in V.flat(a):
                if isinstance(v, V.XLError):
                    return out, v
                if V.is_num(v):
                    out.append(float(v))
                elif hasattr(v, "year"):
                    out.append(to_serial(v))
        else:
            if a is None:
                continue
            if isinstance(a, V.XLError):
                return out, a
            x = V.num(a)
            if isinstance(x, V.XLError):
                return out, x
            out.append(x)
    return out, None


def _num_arg(a, default=None):
    if a is None and default is not None:
        return default
    return V.num(a)


# ---------------------------------------------------------------- aggregates


@fn("SUM")
def _sum(e, args, ctx):
    xs, err = numbers(args)
    return err or math.fsum(xs)


@fn("AVERAGE")
def _avg(e, args, ctx):
    xs, err = numbers(args)
    return err or (math.fsum(xs) / len(xs) if xs else V.DIV0)


@fn("MIN")
def _min(e, args, ctx):
    xs, err = numbers(args)
    return err or (min(xs) if xs else 0.0)


@fn("MAX")
def _max(e, args, ctx):
    xs, err = numbers(args)
    return err or (max(xs) if xs else 0.0)


@fn("COUNT")
def _count(e, args, ctx):
    n = 0
    for a in args:
        if isinstance(a, V.Range | list):
            n += sum(1 for v in V.flat(a) if V.is_num(v) or hasattr(v, "year"))
        elif not isinstance(V.num(a), V.XLError) and a is not None:
            n += 1
    return float(n)


@fn("COUNTA")
def _counta(e, args, ctx):
    n = 0
    for a in args:
        if isinstance(a, V.Range | list):
            n += sum(1 for v in V.flat(a) if v is not None and v != "")
        elif a is not None:
            n += 1
    return float(n)


@fn("COUNTBLANK")
def _countblank(e, args, ctx):
    return float(sum(1 for v in V.flat(args[0]) if v is None or v == "")) if args else V.VALUE


@fn("PRODUCT")
def _product(e, args, ctx):
    xs, err = numbers(args)
    return err or (math.prod(xs) if xs else 0.0)


@fn("SUMPRODUCT")
def _sumproduct(e, args, ctx):
    grids = [V.grid(a) for a in args]
    if not grids:
        return V.VALUE
    h, w = len(grids[0]), len(grids[0][0])
    if any(len(g) != h or len(g[0]) != w for g in grids):
        return V.VALUE
    total = 0.0
    for i in range(h):
        for j in range(w):
            p = 1.0
            for g in grids:
                v = g[i][j]
                if isinstance(v, V.XLError):
                    return v
                p *= float(v) if V.is_num(v) else (1.0 if v is True else 0.0) if isinstance(v, bool) else 0.0
            total += p
    return total


@fn("MEDIAN")
def _median(e, args, ctx):
    xs, err = numbers(args)
    return err or (statistics.median(xs) if xs else V.NUM)


@fn("STDEV")
def _stdev(e, args, ctx):
    xs, err = numbers(args)
    return err or (statistics.stdev(xs) if len(xs) > 1 else V.DIV0)


@fn("VAR")
def _var(e, args, ctx):
    xs, err = numbers(args)
    return err or (statistics.variance(xs) if len(xs) > 1 else V.DIV0)


def _round(x: float, n: int, mode: str) -> float:
    m = 10.0**n
    if mode == "half":
        y = abs(x) * m
        r = math.floor(y + 0.5 + 1e-9)
        return math.copysign(r / m, x)
    if mode == "up":
        return math.copysign(math.ceil(abs(x) * m - 1e-9) / m, x)
    return math.copysign(math.floor(abs(x) * m + 1e-9) / m, x)


@fn("ROUND", "ROUNDUP", "ROUNDDOWN")
def _rounds(e, args, ctx, mode="half"):
    if _need(args, 1, 2):
        return V.VALUE
    x, n = V.num(args[0]), V.num(args[1] if len(args) > 1 else 0)
    if err := _err([x, n]):
        return err
    return _round(x, int(n), mode)


FUNCS["ROUNDUP"] = lambda e, a, c: _rounds(e, a, c, "up")
FUNCS["ROUNDDOWN"] = lambda e, a, c: _rounds(e, a, c, "down")


@fn("INT")
def _int(e, args, ctx):
    x = V.num(args[0]) if args else V.VALUE
    return x if isinstance(x, V.XLError) else float(math.floor(x))


@fn("TRUNC")
def _trunc(e, args, ctx):
    x = V.num(args[0]) if args else V.VALUE
    n = int(V.num(args[1])) if len(args) > 1 and V.is_num(V.num(args[1])) else 0
    return x if isinstance(x, V.XLError) else _round(x, n, "down")


@fn("MOD")
def _mod(e, args, ctx):
    if _need(args, 2):
        return V.VALUE
    x, y = V.num(args[0]), V.num(args[1])
    if err := _err([x, y]):
        return err
    return V.DIV0 if y == 0 else x - y * math.floor(x / y)


@fn("ABS")
def _abs(e, args, ctx):
    x = V.num(args[0]) if args else V.VALUE
    return x if isinstance(x, V.XLError) else abs(x)


@fn("SIGN")
def _sign(e, args, ctx):
    x = V.num(args[0]) if args else V.VALUE
    return x if isinstance(x, V.XLError) else float((x > 0) - (x < 0))


@fn("POWER")
def _power(e, args, ctx):
    from birds.harness.workbook.formula import _arith

    return V.VALUE if _need(args, 2) else _arith("^", args[0], args[1])


@fn("SQRT")
def _sqrt(e, args, ctx):
    x = V.num(args[0]) if args else V.VALUE
    if isinstance(x, V.XLError):
        return x
    return V.NUM if x < 0 else math.sqrt(x)


@fn("CEILING", "FLOOR")
def _ceil(e, args, ctx, up=True):
    x = V.num(args[0]) if args else V.VALUE
    s = V.num(args[1]) if len(args) > 1 else 1.0
    if err := _err([x, s]):
        return err
    if s == 0:
        return 0.0
    return (math.ceil if up else math.floor)(x / s - (1e-12 if up else -1e-12)) * s


FUNCS["FLOOR"] = lambda e, a, c: _ceil(e, a, c, False)


@fn("RANK.EQ", "RANK")
def _rank(e, args, ctx):
    if _need(args, 2, 3):
        return V.VALUE
    x = V.num(args[0])
    xs, err = numbers([args[1]])
    if err or isinstance(x, V.XLError):
        return err or x
    asc = len(args) > 2 and bool(V.num(args[2]))
    if x not in xs:
        return V.NA
    return float(1 + sum(1 for v in xs if (v < x if asc else v > x)))


@fn("LARGE", "SMALL")
def _large(e, args, ctx, large=True):
    if _need(args, 2):
        return V.VALUE
    xs, err = numbers([args[0]])
    k = V.num(args[1])
    if err or isinstance(k, V.XLError):
        return err or k
    k = int(k)
    if not 1 <= k <= len(xs):
        return V.NUM
    return sorted(xs, reverse=large)[k - 1]


FUNCS["SMALL"] = lambda e, a, c: _large(e, a, c, False)


@fn("SUBTOTAL")
def _subtotal(e, args, ctx):
    code = V.num(args[0]) if args else V.VALUE
    if isinstance(code, V.XLError):
        return code
    table = {1: "AVERAGE", 2: "COUNT", 3: "COUNTA", 4: "MAX", 5: "MIN", 6: "PRODUCT", 9: "SUM"}
    name = table.get(int(code) % 100)
    if name is None:
        raise V.Unsupported("SUBTOTAL")
    return FUNCS[name](e, args[1:], ctx)


# ---------------------------------------------------------------- criteria (SUMIF, COUNTIFS…)


def criterion(c):
    """A predicate from an Excel criterion: 10, « >=10 », « <>Nord », « No* », « » (blank)."""
    c = V.scalar(c)
    if isinstance(c, V.XLError):
        return lambda v: isinstance(v, V.XLError) and v == c
    if V.is_num(c) or isinstance(c, bool):
        target = c

        def eq(v):
            if isinstance(v, str):
                x = V.num(v)
                return V.is_num(x) and not isinstance(target, bool) and x == target
            return v is not None and not isinstance(v, V.XLError) and V.compare(v, target) == 0 and \
                isinstance(v, bool) == isinstance(target, bool)  # fmt: skip

        return eq
    s = "" if c is None else str(c)
    m = re.match(r"^(<=|>=|<>|<|>|=)?(.*)$", s, re.S)
    op, rest = m.group(1) or "=", m.group(2)
    x = V.num(rest) if rest.strip() else None
    numeric = V.is_num(x)
    if not numeric and rest.upper() in ("TRUE", "FALSE", "VRAI", "FAUX"):
        x, numeric = rest.upper() in ("TRUE", "VRAI"), False
        boolean = True
    else:
        boolean = False
    if op in ("=", "<>") and not numeric and not boolean:
        if rest == "":
            pred = lambda v: v is None or v == ""  # noqa: E731
        elif any(ch in rest for ch in "*?"):
            rx = re.compile("^" + re.escape(rest).replace(r"\*", ".*").replace(r"\?", ".").replace("~.*", r"\*")
                            + "$", re.I | re.S)  # fmt: skip
            pred = lambda v: isinstance(v, str) and bool(rx.match(v))  # noqa: E731
        else:
            low = rest.lower()
            pred = lambda v: isinstance(v, str) and v.lower() == low  # noqa: E731
        return pred if op == "=" else (lambda v: not pred(v))

    def cmp(v):
        if v is None or isinstance(v, V.XLError):
            return op == "<>"
        if numeric:
            y = v if V.is_num(v) else (to_serial(v) if hasattr(v, "year") else None)
            if y is None:
                return op == "<>"
            k = (y > x) - (y < x)
        elif boolean:
            if not isinstance(v, bool):
                return op == "<>"
            k = (v > x) - (v < x)
        else:
            if not isinstance(v, str):
                return op == "<>"
            k = V.compare(v, rest)
        return {"=": k == 0, "<>": k != 0, "<": k < 0, ">": k > 0, "<=": k <= 0, ">=": k >= 0}[op]

    return cmp


def _ifs_rows(args, start: int):
    """Indexes of the cells meeting every (range, criterion) pair of ``args[start:]``, or an error."""
    pairs = args[start:]
    if len(pairs) % 2 or not pairs:
        return None, V.VALUE
    grids = []
    for i in range(0, len(pairs), 2):
        g = V.flat(pairs[i])
        grids.append((g, criterion(pairs[i + 1])))
    n = len(grids[0][0])
    if any(len(g) != n for g, _ in grids):
        return None, V.VALUE
    return [k for k in range(n) if all(p(g[k]) for g, p in grids)], None


def _agg_over(values: list, rows: list[int], how: str):
    xs = []
    for k in rows:
        v = values[k] if k < len(values) else None
        if isinstance(v, V.XLError):
            return v
        if V.is_num(v):
            xs.append(float(v))
        elif hasattr(v, "year"):
            xs.append(to_serial(v))
    if how == "sum":
        return math.fsum(xs)
    if how == "avg":
        return math.fsum(xs) / len(xs) if xs else V.DIV0
    if how == "max":
        return max(xs) if xs else 0.0
    return min(xs) if xs else 0.0


@fn("SUMIF", "AVERAGEIF")
def _sumif(e, args, ctx, how="sum"):
    if _need(args, 2, 3):
        return V.VALUE
    crit = V.flat(args[0])
    target = V.flat(args[2]) if len(args) > 2 and args[2] is not None else crit
    if isinstance(args[0], V.Range) and len(args) > 2 and isinstance(args[2], V.Range):
        r = args[2]  # the sum range takes the shape of the criteria range (Excel)
        r = V.Range(r.book, r.sheet, r.r0, r.c0, r.r0 + args[0].height - 1, r.c0 + args[0].width - 1)
        target = r.flat()
    p = criterion(args[1])
    rows = [k for k, v in enumerate(crit) if p(v)]
    return _agg_over(target, rows, how)


FUNCS["AVERAGEIF"] = lambda e, a, c: _sumif(e, a, c, "avg")


@fn("SUMIFS", "AVERAGEIFS", "MAXIFS", "MINIFS")
def _sumifs(e, args, ctx, how="sum"):
    if len(args) < 3:
        return V.VALUE
    rows, err = _ifs_rows(args, 1)
    if err:
        return err
    values = V.flat(args[0])
    if len(values) != len(V.flat(args[1])):
        return V.VALUE  # Excel: the ranges of SUMIFS must have the same size
    return _agg_over(values, rows, how)


FUNCS["AVERAGEIFS"] = lambda e, a, c: _sumifs(e, a, c, "avg")
FUNCS["MAXIFS"] = lambda e, a, c: _sumifs(e, a, c, "max")
FUNCS["MINIFS"] = lambda e, a, c: _sumifs(e, a, c, "min")


@fn("COUNTIF")
def _countif(e, args, ctx):
    if _need(args, 2):
        return V.VALUE
    p = criterion(args[1])
    return float(sum(1 for v in V.flat(args[0]) if p(v)))


@fn("COUNTIFS")
def _countifs(e, args, ctx):
    rows, err = _ifs_rows(args, 0)
    return err or float(len(rows))


# ---------------------------------------------------------------- logic (lazy: only the branch taken is evaluated)


@fn("IF")
def _if(e, nodes, ctx):
    if not 1 <= len(nodes) <= 3:
        return V.VALUE
    c = V.boolean(e.eval(nodes[0], ctx))
    if isinstance(c, V.XLError):
        return c
    if c:
        return e.eval(nodes[1], ctx) if len(nodes) > 1 and nodes[1][0] != "missing" else (True if len(nodes) < 2
                                                                                            else 0.0)  # fmt: skip
    if len(nodes) > 2:
        return e.eval(nodes[2], ctx) if nodes[2][0] != "missing" else 0.0
    return False


@fn("IFERROR", "IFNA")
def _iferror(e, nodes, ctx, only_na=False):
    if len(nodes) != 2:
        return V.VALUE
    v = e.eval(nodes[0], ctx)
    s = V.scalar(v)
    if isinstance(s, V.XLError) and (not only_na or s == V.NA):
        return e.eval(nodes[1], ctx) if nodes[1][0] != "missing" else 0.0
    return v


FUNCS["IFNA"] = lambda e, n, c: _iferror(e, n, c, True)


@fn("IFS")
def _ifs(e, nodes, ctx):
    if len(nodes) % 2 or not nodes:
        return V.VALUE
    for i in range(0, len(nodes), 2):
        c = V.boolean(e.eval(nodes[i], ctx))
        if isinstance(c, V.XLError):
            return c
        if c:
            return e.eval(nodes[i + 1], ctx)
    return V.NA


@fn("SWITCH")
def _switch(e, nodes, ctx):
    if len(nodes) < 3:
        return V.VALUE
    x = V.scalar(e.eval(nodes[0], ctx))
    if isinstance(x, V.XLError):
        return x
    rest = nodes[1:]
    for i in range(0, len(rest) - 1, 2):
        if V.compare(x, V.scalar(e.eval(rest[i], ctx))) == 0:
            return e.eval(rest[i + 1], ctx)
    return e.eval(rest[-1], ctx) if len(rest) % 2 else V.NA


@fn("CHOOSE")
def _choose(e, nodes, ctx):
    if len(nodes) < 2:
        return V.VALUE
    k = V.num(e.eval(nodes[0], ctx))
    if isinstance(k, V.XLError):
        return k
    k = int(k)
    return e.eval(nodes[k], ctx) if 1 <= k < len(nodes) else V.VALUE


def _bools(e, nodes, ctx):
    out = []
    for n in nodes:
        v = e.eval(n, ctx)
        if isinstance(v, V.Range | list):
            for x in V.flat(v):
                if isinstance(x, V.XLError):
                    return None, x
                if isinstance(x, bool) or V.is_num(x):
                    out.append(bool(x))
        else:
            b = V.boolean(v)
            if isinstance(b, V.XLError):
                return None, b
            out.append(b)
    return out, None


@fn("AND")
def _and(e, nodes, ctx):
    bs, err = _bools(e, nodes, ctx)
    return err or (all(bs) if bs else V.VALUE)


@fn("OR")
def _or(e, nodes, ctx):
    bs, err = _bools(e, nodes, ctx)
    return err or (any(bs) if bs else V.VALUE)


@fn("XOR")
def _xor(e, args, ctx):
    bs = [V.boolean(a) for a in args]
    if err := _err(bs):
        return err
    return sum(bs) % 2 == 1


@fn("NOT")
def _not(e, args, ctx):
    b = V.boolean(args[0]) if args else V.VALUE
    return b if isinstance(b, V.XLError) else not b


@fn("TRUE")
def _true(e, args, ctx):
    return True


@fn("FALSE")
def _false(e, args, ctx):
    return False


@fn("NA")
def _na(e, args, ctx):
    return V.NA


@fn("ISBLANK")
def _isblank(e, nodes, ctx):
    v = e.eval(nodes[0], ctx) if nodes else None
    return V.scalar(v) is None if isinstance(v, V.Range) else v is None


@fn("ISERROR")
def _iserror(e, args, ctx):
    return isinstance(V.scalar(args[0]) if args else None, V.XLError)


@fn("ISERR")
def _iserr(e, args, ctx):
    v = V.scalar(args[0]) if args else None
    return isinstance(v, V.XLError) and v != V.NA


@fn("ISNA")
def _isna(e, args, ctx):
    return (V.scalar(args[0]) if args else None) == V.NA


@fn("ISNUMBER")
def _isnumber(e, args, ctx):
    v = V.scalar(args[0]) if args else None
    return V.is_num(v) or hasattr(v, "year")


@fn("ISTEXT")
def _istext(e, args, ctx):
    return isinstance(V.scalar(args[0]) if args else None, str)


@fn("ISLOGICAL")
def _islogical(e, args, ctx):
    return isinstance(V.scalar(args[0]) if args else None, bool)


@fn("N")
def _n(e, args, ctx):
    v = V.scalar(args[0]) if args else None
    return float(v) if V.is_num(v) else (1.0 if v is True else 0.0) if not isinstance(v, V.XLError) else v


# ---------------------------------------------------------------- lookups


def _eq(a, b) -> bool:
    if a is None or b is None:
        return False
    if isinstance(a, str) and isinstance(b, str):
        return a.lower() == b.lower()
    if V.is_num(a) and V.is_num(b):
        return float(a) == float(b)
    if isinstance(a, bool) and isinstance(b, bool):
        return a == b
    return False


def _wild(key, v) -> bool:
    if isinstance(key, str) and isinstance(v, str) and any(ch in key for ch in "*?"):
        rx = "^" + re.escape(key).replace(r"\*", ".*").replace(r"\?", ".") + "$"
        return bool(re.match(rx, v, re.I | re.S))
    return _eq(key, v)


def _approx(key, vals: list) -> int | None:
    """Index of the largest value ≤ key in a list sorted ascending (Excel's binary search, approximated linearly)."""
    best = None
    for i, v in enumerate(vals):
        if v is None or isinstance(v, V.XLError):
            continue
        if (isinstance(v, str)) != (isinstance(key, str)):
            continue
        if V.compare(v, key) <= 0:
            best = i
        else:
            break
    return best


@fn("VLOOKUP", "HLOOKUP")
def _vlookup(e, args, ctx, vertical=True):
    if _need(args, 3, 4):
        return V.VALUE
    key = V.scalar(args[0])
    if isinstance(key, V.XLError):
        return key
    table = args[1]
    idx = V.num(args[2])
    if isinstance(idx, V.XLError):
        return idx
    idx = int(idx)
    approx = True if len(args) < 4 or args[3] is None else V.boolean(args[3])
    if isinstance(approx, V.XLError):
        return approx
    g = V.grid(table)
    if not vertical:
        g = [list(col) for col in zip(*g, strict=False)] if g else g
    width = len(g[0]) if g else 0
    if idx < 1:
        return V.VALUE
    if idx > width:
        return V.REF
    keys = [row[0] for row in g]
    if approx:
        i = _approx(key, keys)
    else:
        i = next((k for k, v in enumerate(keys) if _wild(key, v)), None)
    if i is None:
        return V.NA
    v = g[i][idx - 1]
    return 0.0 if v is None else v


FUNCS["HLOOKUP"] = lambda e, a, c: _vlookup(e, a, c, False)


@fn("MATCH")
def _match(e, args, ctx):
    if _need(args, 2, 3):
        return V.VALUE
    key = V.scalar(args[0])
    if isinstance(key, V.XLError):
        return key
    vals = V.flat(args[1])
    mode = int(V.num(args[2])) if len(args) > 2 and args[2] is not None else 1
    if mode == 0:
        i = next((k for k, v in enumerate(vals) if _wild(key, v)), None)
    elif mode == 1:
        i = _approx(key, vals)
    else:
        i = None
        for k, v in enumerate(vals):
            if v is None:
                continue
            if V.compare(v, key) >= 0:
                i = k
            else:
                break
    return V.NA if i is None else float(i + 1)


@fn("XMATCH")
def _xmatch(e, args, ctx):
    if _need(args, 2, 4):
        return V.VALUE
    key = V.scalar(args[0])
    vals = V.flat(args[1])
    mode = int(V.num(args[2])) if len(args) > 2 and args[2] is not None else 0
    i = _xfind(key, vals, mode, int(V.num(args[3])) if len(args) > 3 and args[3] is not None else 1)
    return V.NA if i is None else float(i + 1)


def _xfind(key, vals: list, mode: int, search: int) -> int | None:
    order = range(len(vals)) if search >= 0 else range(len(vals) - 1, -1, -1)
    if mode in (0, 2):
        return next((k for k in order if (_wild(key, vals[k]) if mode == 2 else _eq(key, vals[k]))), None)
    best = None
    for k in order:
        v = vals[k]
        if _eq(key, v):
            return k
        if v is None or isinstance(v, V.XLError) or isinstance(v, str) != isinstance(key, str):
            continue
        if mode == -1 and V.compare(v, key) < 0 and (best is None or V.compare(v, vals[best]) > 0):
            best = k
        if mode == 1 and V.compare(v, key) > 0 and (best is None or V.compare(v, vals[best]) < 0):
            best = k
    return best


@fn("XLOOKUP")
def _xlookup(e, args, ctx):
    if _need(args, 3, 6):
        return V.VALUE
    key = V.scalar(args[0])
    if isinstance(key, V.XLError):
        return key
    look = V.grid(args[1])
    ret = V.grid(args[2])
    vertical = len(look[0]) == 1
    vals = [row[0] for row in look] if vertical else look[0]
    mode = int(V.num(args[4])) if len(args) > 4 and args[4] is not None else 0
    search = int(V.num(args[5])) if len(args) > 5 and args[5] is not None else 1
    i = _xfind(key, vals, mode, search)
    if i is None:
        return args[3] if len(args) > 3 and args[3] is not None else V.NA
    if vertical:
        if i >= len(ret):
            return V.VALUE
        row = ret[i]
        return (0.0 if row[0] is None else row[0]) if len(row) == 1 else [row]
    col = [r[i] if i < len(r) else None for r in ret]
    return (0.0 if col[0] is None else col[0]) if len(col) == 1 else [[x] for x in col]


@fn("INDEX")
def _index(e, args, ctx):
    if _need(args, 2, 3):
        return V.VALUE
    g = args[0]
    r = V.num(args[1]) if args[1] is not None else 0.0
    c = V.num(args[2]) if len(args) > 2 and args[2] is not None else 0.0
    if err := _err([r, c]):
        return err
    r, c = int(r), int(c)
    grid = V.grid(g)
    h, w = len(grid), len(grid[0]) if grid else 0
    if h == 1 and len(args) == 2:  # a one-row range: the number is a column
        r, c = 1, r
    if r < 0 or c < 0 or r > h or c > w:
        return V.REF
    if isinstance(g, V.Range) and (r == 0 or c == 0):
        if r == 0:
            return V.Range(g.book, g.sheet, g.r0, g.c0 + max(c, 1) - 1, g.r1, g.c0 + max(c, 1) - 1)
        return V.Range(g.book, g.sheet, g.r0 + r - 1, g.c0, g.r0 + r - 1, g.c1)
    v = grid[max(r, 1) - 1][max(c, 1) - 1]
    return 0.0 if v is None else v


@fn("ROWS", "COLUMNS")
def _rows(e, nodes, ctx, cols=False):
    v = e.eval(nodes[0], ctx) if nodes else V.VALUE
    g = V.grid(v)
    return float(len(g[0]) if cols else len(g))


FUNCS["COLUMNS"] = lambda e, n, c: _rows(e, n, c, True)


@fn("ROW", "COLUMN")
def _row(e, nodes, ctx, col=False):
    if not nodes:
        return float(ctx[2] if col else ctx[1])
    v = e.eval(nodes[0], ctx)
    if isinstance(v, V.Range):
        return float(v.c0 if col else v.r0)
    return V.VALUE


FUNCS["COLUMN"] = lambda e, n, c: _row(e, n, c, True)


# ---------------------------------------------------------------- text


def _t(a):
    return V.text(a)


@fn("LEFT", "RIGHT")
def _left(e, args, ctx, right=False):
    if _need(args, 1, 2):
        return V.VALUE
    s = _t(args[0])
    n = V.num(args[1]) if len(args) > 1 else 1.0
    if err := _err([s, n]):
        return err
    n = int(n)
    if n < 0:
        return V.VALUE
    return (s[-n:] if n else "") if right else s[:n]


FUNCS["RIGHT"] = lambda e, a, c: _left(e, a, c, True)


@fn("MID")
def _mid(e, args, ctx):
    if _need(args, 3):
        return V.VALUE
    s, a, n = _t(args[0]), V.num(args[1]), V.num(args[2])
    if err := _err([s, a, n]):
        return err
    if a < 1 or n < 0:
        return V.VALUE
    return s[int(a) - 1 : int(a) - 1 + int(n)]


@fn("LEN")
def _len(e, args, ctx):
    s = _t(args[0]) if args else V.VALUE
    return s if isinstance(s, V.XLError) else float(len(s))


@fn("TRIM")
def _trim(e, args, ctx):
    s = _t(args[0]) if args else V.VALUE
    return s if isinstance(s, V.XLError) else re.sub(r" +", " ", s).strip()


@fn("UPPER", "LOWER", "PROPER")
def _case(e, args, ctx, how="upper"):
    s = _t(args[0]) if args else V.VALUE
    if isinstance(s, V.XLError):
        return s
    return s.upper() if how == "upper" else s.lower() if how == "lower" else re.sub(
        r"[A-Za-zÀ-ÿ]+", lambda m: m.group(0)[0].upper() + m.group(0)[1:].lower(), s)  # fmt: skip


FUNCS["LOWER"] = lambda e, a, c: _case(e, a, c, "lower")
FUNCS["PROPER"] = lambda e, a, c: _case(e, a, c, "proper")


@fn("CONCAT", "CONCATENATE")
def _concat(e, args, ctx):
    out = []
    for a in args:
        for v in V.flat(a) if isinstance(a, V.Range | list) else [a]:
            s = _t(v)
            if isinstance(s, V.XLError):
                return s
            out.append(s)
    return "".join(out)


@fn("TEXTJOIN")
def _textjoin(e, args, ctx):
    if len(args) < 3:
        return V.VALUE
    sep, skip = _t(args[0]), V.boolean(args[1])
    if err := _err([sep, skip]):
        return err
    parts = []
    for a in args[2:]:
        for v in V.flat(a) if isinstance(a, V.Range | list) else [a]:
            s = _t(v)
            if isinstance(s, V.XLError):
                return s
            if s == "" and skip:
                continue
            parts.append(s)
    return sep.join(parts)


@fn("SUBSTITUTE")
def _substitute(e, args, ctx):
    if _need(args, 3, 4):
        return V.VALUE
    s, old, new = _t(args[0]), _t(args[1]), _t(args[2])
    if err := _err([s, old, new]):
        return err
    if not old:
        return s
    if len(args) == 4:
        k = int(V.num(args[3]))
        idx = -1
        for _ in range(k):
            idx = s.find(old, idx + 1)
            if idx < 0:
                return s
        return s[:idx] + new + s[idx + len(old) :]
    return s.replace(old, new)


@fn("REPLACE")
def _replace(e, args, ctx):
    if _need(args, 4):
        return V.VALUE
    s, a, n, new = _t(args[0]), V.num(args[1]), V.num(args[2]), _t(args[3])
    if err := _err([s, a, n, new]):
        return err
    a, n = int(a), int(n)
    return s[: a - 1] + new + s[a - 1 + n :]


@fn("FIND", "SEARCH")
def _find(e, args, ctx, ci=False):
    if _need(args, 2, 3):
        return V.VALUE
    needle, hay = _t(args[0]), _t(args[1])
    start = V.num(args[2]) if len(args) > 2 else 1.0
    if err := _err([needle, hay, start]):
        return err
    start = int(start)
    if ci:
        rx = re.escape(needle).replace(r"\*", ".*").replace(r"\?", ".")
        m = re.compile(rx, re.I | re.S).search(hay, start - 1)
        return V.VALUE if not m else float(m.start() + 1)
    i = hay.find(needle, start - 1)
    return V.VALUE if i < 0 else float(i + 1)


FUNCS["SEARCH"] = lambda e, a, c: _find(e, a, c, True)


@fn("VALUE")
def _value(e, args, ctx):
    v = V.scalar(args[0]) if args else V.VALUE
    if V.is_num(v):
        return float(v)
    return V.num(v) if isinstance(v, str) and v.strip() else V.VALUE


@fn("TEXT")
def _text(e, args, ctx):
    if _need(args, 2):
        return V.VALUE
    v, f = V.scalar(args[0]), _t(args[1])
    if err := _err([v, f]):
        return err
    x = V.num(v) if not isinstance(v, str) else (V.num(v) if not isinstance(V.num(v), V.XLError) else v)
    lang = "en"
    if "." not in f and '"' not in f and (re.search(r"[#0] [#0]", f) or re.search(r"0,0+(?![#0,])", f)):
        # a format typed in French Excel (« # ##0,00 »): the file keeps it as typed, French Excel reads it so
        f, lang = re.sub(r"(?<=[#0]) (?=[#0])", ",", f.replace(",", ".")), "fr"
    return render(x if not isinstance(x, V.XLError) else v, f, lang)


@fn("EXACT")
def _exact(e, args, ctx):
    a, b = _t(args[0]), _t(args[1])
    return _err([a, b]) or a == b


@fn("REPT")
def _rept(e, args, ctx):
    s, n = _t(args[0]), V.num(args[1])
    if err := _err([s, n]):
        return err
    return s * max(0, int(n)) if len(s) * max(0, int(n)) <= 32767 else V.VALUE


# ---------------------------------------------------------------- dates (Excel serial numbers)


def _d(v):
    x = V.num(v)
    if isinstance(x, V.XLError):
        return x
    if x < 0:
        return V.NUM
    return from_serial(math.floor(x))


@fn("DATE")
def _date(e, args, ctx):
    if _need(args, 3):
        return V.VALUE
    y, m, d = (V.num(a) for a in args)
    if err := _err([y, m, d]):
        return err
    y, m, d = int(y), int(m), int(d)
    if 0 <= y < 1900:
        y += 1900
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    try:
        base = dt.date(y, m, 1)
    except ValueError:
        return V.NUM
    return to_serial(base + dt.timedelta(days=d - 1))


@fn("YEAR", "MONTH", "DAY")
def _ymd(e, args, ctx, part="year"):
    d = _d(args[0]) if args else V.VALUE
    return d if isinstance(d, V.XLError) else float(getattr(d, part))


FUNCS["MONTH"] = lambda e, a, c: _ymd(e, a, c, "month")
FUNCS["DAY"] = lambda e, a, c: _ymd(e, a, c, "day")


@fn("HOUR", "MINUTE", "SECOND")
def _hms(e, args, ctx, part="hour"):
    x = V.num(args[0]) if args else V.VALUE
    if isinstance(x, V.XLError):
        return x
    d = from_serial(x)
    return float(getattr(d, part))


FUNCS["MINUTE"] = lambda e, a, c: _hms(e, a, c, "minute")
FUNCS["SECOND"] = lambda e, a, c: _hms(e, a, c, "second")


def _today(e):
    return e.today or dt.date.today()


@fn("TODAY")
def _todayf(e, args, ctx):
    return to_serial(_today(e))


@fn("NOW")
def _now(e, args, ctx):
    t = e.today
    return to_serial(dt.datetime(t.year, t.month, t.day, 12)) if t else to_serial(dt.datetime.now())


def _add_months(d: dt.date, n: int) -> dt.date:
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


@fn("EDATE", "EOMONTH")
def _edate(e, args, ctx, end=False):
    if _need(args, 2):
        return V.VALUE
    d, n = _d(args[0]), V.num(args[1])
    if err := _err([d, n]):
        return err
    r = _add_months(d.date(), int(n))
    if end:
        r = r.replace(day=calendar.monthrange(r.year, r.month)[1])
    return to_serial(r)


FUNCS["EOMONTH"] = lambda e, a, c: _edate(e, a, c, True)


@fn("DATEDIF")
def _datedif(e, args, ctx):
    if _need(args, 3):
        return V.VALUE
    a, b, unit = _d(args[0]), _d(args[1]), _t(args[2])
    if err := _err([a, b, unit]):
        return err
    if b < a:
        return V.NUM
    u = unit.upper()
    months = (b.year - a.year) * 12 + b.month - a.month - (1 if b.day < a.day else 0)
    if u == "D":
        return float((b - a).days)
    if u == "M":
        return float(months)
    if u == "Y":
        return float(months // 12)
    if u == "YM":
        return float(months % 12)
    if u == "MD":
        return float((b.date() - _add_months(a.date(), months)).days)
    if u == "YD":
        y = a.replace(year=b.year) if (a.month, a.day) <= (b.month, b.day) else a.replace(year=b.year - 1)
        return float((b - y).days)
    return V.NUM


@fn("DAYS")
def _days(e, args, ctx):
    a, b = _d(args[0]), _d(args[1])
    return _err([a, b]) or float((a - b).days)


@fn("WEEKDAY")
def _weekday(e, args, ctx):
    d = _d(args[0]) if args else V.VALUE
    if isinstance(d, V.XLError):
        return d
    t = int(V.num(args[1])) if len(args) > 1 and args[1] is not None else 1
    w = d.weekday()  # Monday 0
    if t == 1:
        return float((w + 1) % 7 + 1)
    if t == 2:
        return float(w + 1)
    if t == 3:
        return float(w)
    return V.NUM


@fn("WEEKNUM")
def _weeknum(e, args, ctx):
    d = _d(args[0]) if args else V.VALUE
    if isinstance(d, V.XLError):
        return d
    t = int(V.num(args[1])) if len(args) > 1 and args[1] is not None else 1
    if t == 21:
        return float(d.isocalendar()[1])
    start = 6 if t == 1 else 0  # the week starts on Sunday (1) or Monday (2)
    jan1 = dt.date(d.year, 1, 1)
    offset = (jan1.weekday() - start) % 7
    return float((d.date() - jan1).days + offset) // 7 + 1


def _holidays(arg) -> set:
    out = set()
    for v in V.flat(arg) if arg is not None else []:
        x = V.num(v)
        if V.is_num(x):
            out.add(from_serial(math.floor(x)).date())
    return out


@fn("NETWORKDAYS")
def _networkdays(e, args, ctx):
    if _need(args, 2, 3):
        return V.VALUE
    a, b = _d(args[0]), _d(args[1])
    if err := _err([a, b]):
        return err
    hol = _holidays(args[2] if len(args) > 2 else None)
    sign = 1
    a, b = a.date(), b.date()
    if b < a:
        a, b, sign = b, a, -1
    if (b - a).days > 40_000:
        return V.NUM
    n = sum(1 for k in range((b - a).days + 1) if (a + dt.timedelta(k)).weekday() < 5
            and (a + dt.timedelta(k)) not in hol)  # fmt: skip
    return float(sign * n)


@fn("WORKDAY")
def _workday(e, args, ctx):
    if _need(args, 2, 3):
        return V.VALUE
    a, n = _d(args[0]), V.num(args[1])
    if err := _err([a, n]):
        return err
    hol = _holidays(args[2] if len(args) > 2 else None)
    d, n = a.date(), int(n)
    step = 1 if n >= 0 else -1
    if abs(n) > 40_000:
        return V.NUM
    while n:
        d += dt.timedelta(step)
        if d.weekday() < 5 and d not in hol:
            n -= step
    return to_serial(d)


__all__ = ["FUNCS", "call", "criterion", "numbers"]
