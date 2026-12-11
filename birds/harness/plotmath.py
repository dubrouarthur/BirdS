"""The scientific grapher's arithmetic (plot_function, birds/harness/tools/opendata/plot.py): a whitelisted expression
parser, the sampling of a curve and its remarkable points. Never ``eval``: the user's text is tokenised, parsed by a
small recursive-descent grammar into a tree of tuples, and that tree is walked with ``math`` functions only.

Grammar (spaces ignored; implicit products: ``2x``, ``3sin(x)``, ``(x+1)(x-1)``, ``x cos x``)::

    expr   := term (("+" | "-") term)*
    term   := unary (("*" | "/" | implicit) unary)*
    unary  := ("-" | "+") unary | power
    power  := postfix ("^" unary)?          # right-associative, « e^-x² » is e^(-(x²))
    postfix:= atom ("²" | "³" | "!")?        # no factorial: « ! » is refused
    atom   := number | variable | constant | func "(" expr ")" | func arg | "(" expr ")" | "|" expr "|"

Variables: ``x`` (cartesian), ``t`` (parametric), ``θ`` / ``theta`` (polar). Constants: ``pi`` / ``π``, ``e``, ``tau``.
Functions: the ``FUNCS`` table only. Limits: 120 characters, 80 nodes, depth 24, numbers up to 1e9. Pure, no I/O.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

MAX_CHARS = 120
MAX_NODES = 80
MAX_DEPTH = 24
MAX_NUMBER = 1e9


class PlotError(ValueError):
    """An expression Bird does not draw (unknown name, too long, malformed)."""


def _log10(v: float) -> float:
    return math.log10(v)


FUNCS = {
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh,
    "exp": math.exp, "ln": math.log, "log": _log10, "log10": _log10, "log2": math.log2,
    "sqrt": math.sqrt, "cbrt": lambda v: math.copysign(abs(v) ** (1 / 3), v), "abs": abs,
    "floor": math.floor, "ceil": math.ceil, "sign": lambda v: float((v > 0) - (v < 0)),
}  # fmt: skip
ALIASES = {
    "arcsin": "asin", "arccos": "acos", "arctan": "atan", "sh": "sinh", "ch": "cosh", "th": "tanh",
    "racine": "sqrt", "rac": "sqrt", "√": "sqrt", "∛": "cbrt", "lg": "log", "sgn": "sign", "tg": "tan",
}  # fmt: skip
CONSTS = {"pi": math.pi, "π": math.pi, "e": math.e, "tau": math.tau, "τ": math.tau}
VARS = {"x": "x", "t": "t", "θ": "θ", "theta": "θ", "φ": "θ", "phi": "θ"}
_NAMES = sorted({*FUNCS, *ALIASES, *CONSTS, *VARS}, key=len, reverse=True)
_SUP_RUN = re.compile("⁻?[⁰¹²³⁴⁵⁶⁷⁸⁹]+")  # « x⁵ », « x⁻² », « x¹⁰ »: what ``pretty`` writes is read back
_SUP_ASCII = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")


def _sup_run(m: re.Match) -> str:
    run = m.group(0)
    return f"^(-{run[1:].translate(_SUP_ASCII)})" if run[0] == "⁻" else "^" + run.translate(_SUP_ASCII)


def normalise(text: str) -> str:
    """The expression in plain ASCII operators: « x² − 4x » → « x^2 - 4x », « 0,5x » → « 0.5x », « 2×x » → « 2*x »."""
    s = unicodedata.normalize("NFC", str(text or ""))
    for a, b in (("−", "-"), ("–", "-"), ("×", "*"), ("·", "*"), ("÷", "/"), ("**", "^"), ("⋅", "*"), ("∗", "*")):
        s = s.replace(a, b)
    s = _SUP_RUN.sub(_sup_run, s).replace("½", "(1/2)")
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)  # a French decimal comma between two digits
    s = re.sub(r"(?:(?<=\s)|^)[xtθ]\s*(?:↦|->|→)\s*", "", s)  # « x ↦ x² − 1 » is the function x² − 1
    return " ".join(s.split())


# ---------------------------------------------------------------- tokens

_TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d*)?|\.\d+)|(?P<name>log10|log2|[A-Za-zθπτφ√∛]+)|(?P<op>[-+*/^()|!,]))")


def _tokens(s: str) -> list[tuple[str, object]]:
    out: list[tuple[str, object]] = []
    i = 0
    s = s.strip()
    while i < len(s):
        m = _TOKEN.match(s, i)
        if not m or m.end() == i:
            raise PlotError(f"unexpected character {s[i]!r}")
        i = m.end()
        if m.group("num") is not None:
            v = float(m.group("num"))
            if v > MAX_NUMBER:
                raise PlotError("number too large")
            out.append(("num", v))
        elif m.group("name") is not None:
            out.extend(_split_name(m.group("name")))
        else:
            out.append(("op", m.group("op")))
    return out


def _split_name(word: str) -> list[tuple[str, object]]:
    """« sinx » → sin x, « xsin » → x sin, « 2pi » is two tokens already; an unknown name is refused."""
    out: list[tuple[str, object]] = []
    low = word if any(c in word for c in "θπτφ√∛") else word.lower()
    while low:
        for n in _NAMES:
            if low.startswith(n):
                out.append(_kind(n))
                low = low[len(n) :]
                break
        else:
            raise PlotError(f"unknown name {word!r}")
    return out


def _kind(n: str) -> tuple[str, object]:
    if n in FUNCS or n in ALIASES:
        return ("func", ALIASES.get(n, n))
    if n in CONSTS:
        return ("const", n)
    return ("var", VARS[n])


# ---------------------------------------------------------------- parser (a tree of tuples)


class _Parser:
    def __init__(self, toks):
        self.toks, self.i, self.nodes, self.depth = toks, 0, 0, 0

    def peek(self, k: int = 0):
        j = self.i + k
        return self.toks[j] if j < len(self.toks) else ("end", None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def node(self, *n):
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise PlotError("expression too long")
        return n

    def nest(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise PlotError("expression too deep")

    def expr(self):
        self.nest()
        left = self.term()
        while self.peek() in (("op", "+"), ("op", "-")):
            op = self.take()[1]
            left = self.node("bin", op, left, self.term())
        self.depth -= 1
        return left

    def _starts_atom(self, tok) -> bool:
        return tok[0] in ("num", "var", "const", "func") or tok == ("op", "(")

    def term(self):
        left = self.unary()
        while True:
            tok = self.peek()
            if tok in (("op", "*"), ("op", "/")):
                self.take()
                left = self.node("bin", tok[1], left, self.unary())
            elif self._starts_atom(tok):  # implicit product: « 2x », « x(x+1) », « 3 sin x »
                left = self.node("bin", "*", left, self.power())
            else:
                return left

    def unary(self):
        tok = self.peek()
        if tok == ("op", "-"):
            self.take()
            self.nest()
            out = self.node("neg", self.unary())
            self.depth -= 1
            return out
        if tok == ("op", "+"):
            self.take()
            return self.unary()
        return self.power()

    def power(self):
        base = self.postfix()
        if self.peek() == ("op", "^"):
            self.take()
            self.nest()
            out = self.node("bin", "^", base, self.unary())
            self.depth -= 1
            return out
        return base

    def postfix(self):
        a = self.atom()
        if self.peek() == ("op", "!"):
            raise PlotError("factorial is not drawn")
        return a

    def atom(self):
        kind, v = self.take()
        if kind == "num":
            return self.node("num", float(v))
        if kind == "const":
            return self.node("const", v)
        if kind == "var":
            return self.node("var", v)
        if kind == "func":
            if self.peek() == ("op", "("):
                self.take()
                arg = self.expr()
                self._close(")")
            elif self.peek() == ("op", "^") and self.peek(1)[0] == "num" and self.peek(2) == ("op", "("):
                # « sin^2(x) » = (sin x)^2
                self.take()
                k = self.take()[1]
                self.take()
                arg = self.expr()
                self._close(")")
                return self.node("bin", "^", self.node("call", v, arg), self.node("num", float(k)))
            else:  # « cos θ », « sin 2x », « ln x »: the product of atoms up to the next function or operator
                if not self._starts_atom(self.peek()) or self.peek()[0] == "func":
                    raise PlotError(f"{v} needs an argument")
                arg = self.power()
                while self._starts_atom(self.peek()) and self.peek()[0] != "func" and self.peek() != ("op", "("):
                    arg = self.node("bin", "*", arg, self.power())
            return self.node("call", v, arg)
        if (kind, v) == ("op", "("):
            inner = self.expr()
            self._close(")")
            return inner
        if (kind, v) == ("op", "|"):
            inner = self.expr()
            self._close("|")
            return self.node("call", "abs", inner)
        raise PlotError("incomplete expression" if kind == "end" else f"unexpected {v!r}")

    def _close(self, ch: str):
        if self.take() != ("op", ch):
            raise PlotError(f"missing {ch!r}")


def parse(text: str):
    """The tree of one expression (raises PlotError)."""
    s = normalise(text)
    if not s:
        raise PlotError("empty expression")
    if len(s) > MAX_CHARS:
        raise PlotError("expression too long")
    p = _Parser(_tokens(s))
    tree = p.expr()
    if p.peek()[0] != "end":
        raise PlotError(f"unexpected {p.peek()[1]!r}")
    return tree


def variables(tree) -> set[str]:
    kind = tree[0]
    if kind == "var":
        return {tree[1]}
    if kind in ("num", "const"):
        return set()
    if kind == "neg":
        return variables(tree[1])
    if kind == "call":
        return variables(tree[2])
    return variables(tree[2]) | variables(tree[3])


def functions(tree) -> set[str]:
    kind = tree[0]
    if kind == "call":
        return {tree[1]} | functions(tree[2])
    if kind == "neg":
        return functions(tree[1])
    if kind == "bin":
        return functions(tree[2]) | functions(tree[3])
    return set()


def _pow(a: float, b: float) -> float:
    if a < 0 and not float(b).is_integer():
        if b and float(1 / b).is_integer() and int(1 / b) % 2 == 1:  # an odd root of a negative number
            return -((-a) ** b)
        return math.nan
    return math.pow(a, b)


def evaluate(tree, env: dict[str, float]) -> float:
    """The value of ``tree`` (NaN outside its domain, never an exception)."""
    try:
        v = _eval(tree, env)
    except (ValueError, ZeroDivisionError, OverflowError):
        return math.nan
    return v if isinstance(v, float) and math.isfinite(v) else (float(v) if isinstance(v, int) else math.nan)


def _eval(n, env):
    kind = n[0]
    if kind == "num":
        return n[1]
    if kind == "const":
        return CONSTS[n[1]]
    if kind == "var":
        return env[n[1]]
    if kind == "neg":
        return -_eval(n[1], env)
    if kind == "call":
        return float(FUNCS[n[1]](_eval(n[2], env)))
    a, b = _eval(n[2], env), _eval(n[3], env)
    op = n[1]
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        return a / b
    return _pow(a, b)


def compile_fn(tree, var: str):
    """f(v) -> float for a one-variable tree."""
    return lambda v: evaluate(tree, {var: v, "x": v, "t": v, "θ": v})


# ---------------------------------------------------------------- readable notation

_SUP_DIGITS = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")
_PREC = {"+": 1, "-": 1, "*": 2, "/": 2, "neg": 3, "^": 4}
_SHOW_CONST = {"pi": "π", "π": "π", "e": "e", "tau": "τ", "τ": "τ"}


def num_text(v: float, lang: str = "fr", digits: int = 4) -> str:
    """« 0,5 », « −1,25 », « 3 »; a multiple of π written « π/2 », « −2π » when it is one (exactly, to 1e-9)."""
    if not math.isfinite(v):
        return "—"
    frac = pi_fraction(v)
    if frac:
        return frac
    if abs(v - round(v)) < 1e-8 * max(1.0, abs(v)):
        s = str(int(round(v)))
    else:
        s = f"{v:.{digits}g}" if abs(v) >= 1e-4 else f"{v:.2e}"
        if "e" not in s and "." in s:
            s = s.rstrip("0").rstrip(".")
    s = s.replace("-", "−")
    return s.replace(".", ",") if lang == "fr" else s


def pi_fraction(v: float) -> str:
    """« π/2 », « −3π/4 », « 2π » when v is k·π/d for d in 1, 2, 3, 4, 6 (|k| ≤ 24); else ''."""
    if abs(v) < 1e-12:
        return ""
    for d in (1, 2, 3, 4, 6):
        k = v * d / math.pi
        if abs(k - round(k)) < 1e-8 and 0 < abs(round(k)) <= 24:
            k = int(round(k))
            g = math.gcd(abs(k), d)
            k, dd = k // g, d // g
            head = ("−" if k < 0 else "") + ("" if abs(k) == 1 else str(abs(k))) + "π"
            return head if dd == 1 else f"{head}/{dd}"
    return ""


def pretty(tree, lang: str = "fr") -> str:
    """The expression in readable notation: « x² − 4x + 3 », « e^(−x²) », « 1 + cos θ », « sin(x)/x »."""
    return _pretty(tree, lang, 0)


def _wrap(s: str, inner: int, outer: int) -> str:
    return f"({s})" if inner < outer else s


def _is_simple(n) -> bool:
    return n[0] in ("num", "const", "var")


def _pretty(n, lang, outer) -> str:
    kind = n[0]
    if kind == "num":
        return num_text(n[1], lang, 6)
    if kind == "const":
        return _SHOW_CONST[n[1]]
    if kind == "var":
        return n[1]
    if kind == "neg":
        return _wrap("−" + _pretty(n[1], lang, 3), 3, outer)
    if kind == "call":
        arg = _pretty(n[2], lang, 0)
        name = {"sqrt": "√", "abs": "|"}.get(n[1])
        if name == "|":
            return f"|{arg}|"
        if name == "√":
            return f"√{arg}" if _is_simple(n[2]) else f"√({arg})"
        if outer <= 1 and n[1] in ("sin", "cos", "tan", "ln") and n[2][0] == "var":
            return f"{n[1]} {arg}"
        return f"{n[1]}({arg})"
    op, a, b = n[1], n[2], n[3]
    p = _PREC[op]
    if op == "^":
        base = _pretty(a, lang, 5)
        if b[0] == "num" and float(b[1]).is_integer() and 0 <= b[1] <= 99:
            return _wrap(base + str(int(b[1])).translate(_SUP_DIGITS), p, outer)
        if b[0] == "neg" and b[1][0] == "num" and float(b[1][1]).is_integer() and b[1][1] <= 99:
            return _wrap(base + ("-" + str(int(b[1][1]))).translate(_SUP_DIGITS), p, outer)
        exp = _pretty(b, lang, 0)
        return _wrap(f"{base}^{exp}" if _is_simple(b) else f"{base}^({exp})", p, outer)
    if op == "*":
        left, right = _pretty(a, lang, p), _pretty(b, lang, p + 0.5)
        # « 4x », « 2π », « 3 sin x », « x·cos x »
        if a[0] == "num" and (b[0] in ("var", "const", "call") or (b[0] == "bin" and b[1] == "^")):
            return _wrap(left + ("" if b[0] in ("var", "const") or b[1] == "^" else " ") + right, p, outer)
        return _wrap(f"{left}·{right}", p, outer)
    if op == "/":
        return _wrap(f"{_pretty(a, lang, p)}/{_pretty(b, lang, p + 0.5)}", p, outer)
    sign = " + " if op == "+" else " − "
    right = _pretty(b, lang, p + (0.5 if op == "-" else 0))
    if op == "+" and right.startswith("−"):  # « x + −3 » reads « x − 3 »
        sign, right = " − ", right[1:]
    return _wrap(_pretty(a, lang, p) + sign + right, p, outer)


# ---------------------------------------------------------------- curves

KINDS = ("cartesian", "parametric", "polar")


@dataclass
class Curve:
    kind: str  # cartesian | parametric | polar
    trees: tuple  # (f,) or (x(t), y(t)) or (r(θ),)
    label: str
    source: str  # the text it was read from (normalised)


_ASSIGN = re.compile(r"^\s*(?:(?P<name>[yrfgh]|x)\s*(?:\(\s*(?P<var>[xtθ]|theta)\s*\))?\s*=)?\s*(?P<body>.+)$", re.S)


def read_curves(spec: str, lang: str = "fr", max_curves: int = 4) -> list[Curve]:
    """« sin(x) ; cos(x) », « y = x² − 4x + 3 », « r = 1 + cos θ », « x = cos t, y = sin t », « (cos t, sin 2t) »."""
    s = normalise(spec)
    if not s:
        raise PlotError("empty expression")
    if len(s) > 4 * MAX_CHARS:
        raise PlotError("expression too long")
    out: list[Curve] = []
    # « x = cos t et y = sin t » is one parametric curve, not two functions
    s = re.sub(r"(\bx\s*(?:\(\s*t\s*\))?\s*=\s*[^;]+?)\s+(?:et|and)\s+(y\s*(?:\(\s*t\s*\))?\s*=)", r"\1, \2", s)
    for part in [p.strip() for p in re.split(r"\s*;\s*|\s+(?:et|and)\s+", s) if p.strip()]:
        out.extend(_read_one(part, lang))
    if not out:
        raise PlotError("no curve")
    if len(out) > max_curves:
        raise PlotError(f"at most {max_curves} curves")
    return out


def _read_one(part: str, lang: str) -> list[Curve]:
    # parametric: « (cos t, sin t) » or « x = cos t, y = sin t » or « x(t)=…, y(t)=… »
    m = re.fullmatch(r"\(\s*(.+?)\s*,\s*(.+?)\s*\)", part)
    pair = None
    if m and "t" in variables_of(m.group(1)) | variables_of(m.group(2)):
        pair = (m.group(1), m.group(2))
    m2 = re.fullmatch(r"x\s*(?:\(\s*t\s*\))?\s*=\s*(.+?)\s*[,;]\s*y\s*(?:\(\s*t\s*\))?\s*=\s*(.+)", part)
    if m2:
        pair = (m2.group(1), m2.group(2))
    if pair:
        tx, ty = parse(pair[0]), parse(pair[1])
        if not (variables(tx) | variables(ty)) <= {"t"}:
            raise PlotError("a parametric curve uses t only")
        return [Curve("parametric", (tx, ty), f"x = {pretty(tx, lang)}, y = {pretty(ty, lang)}", part)]
    # several functions separated by commas: « sin(x), cos(x) » (never inside parentheses)
    if _top_commas(part):
        return [c for p in _split_top(part) for c in _read_one(p, lang)]
    m = _ASSIGN.match(part)
    name, body = (m.group("name") or "", m.group("body")) if m else ("", part)
    if name == "x":
        raise PlotError("x = … needs its y = … (a parametric curve)")
    tree = parse(body)
    vs = variables(tree)
    if name == "r" or vs == {"θ"}:
        if not vs <= {"θ", "t"}:
            raise PlotError("a polar curve uses θ only")
        tree = _rename(tree, "θ")
        return [Curve("polar", (tree,), f"r = {pretty(tree, lang)}", part)]
    if vs - {"x"}:
        if vs == {"t"}:  # « trace t² » : one variable, drawn as a function of it
            tree = _rename(tree, "x")
        else:
            raise PlotError("use x for a function y = f(x)")
    return [Curve("cartesian", (tree,), f"y = {pretty(tree, lang)}", part)]


def variables_of(text: str) -> set[str]:
    try:
        return variables(parse(text))
    except PlotError:
        return set()


def _rename(n, var: str):
    kind = n[0]
    if kind == "var":
        return ("var", var)
    if kind == "neg":
        return ("neg", _rename(n[1], var))
    if kind == "call":
        return ("call", n[1], _rename(n[2], var))
    if kind == "bin":
        return ("bin", n[1], _rename(n[2], var), _rename(n[3], var))
    return n


def _top_commas(s: str) -> bool:
    depth = 0
    for ch in s:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            return True
    return False


def _split_top(s: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for ch in s:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return [p.strip() for p in out + [cur] if p.strip()]


def read_number(text: str) -> float:
    """A bound or a point: « -2π », « 3.5 », « pi/2 », « 1e3 » is refused (no variable allowed)."""
    tree = parse(text)
    if variables(tree):
        raise PlotError("a bound is a number")
    v = evaluate(tree, {})
    if not math.isfinite(v) or abs(v) > MAX_NUMBER:
        raise PlotError("not a finite number")
    return v


def read_range(text: str) -> tuple[float, float] | None:
    """« -2π:2π », « [-2π ; 2π] », « -5..5 », « 0 à 10 », « from 0 to 10 », « entre -1 et 1 »; None when empty."""
    s = normalise(text).strip()
    if not s:
        return None
    s = re.sub(r"^(?:x|t|θ|theta)\s*(?:∈|in|dans)\s*", "", s, flags=re.I)
    s = re.sub(r"^(?:entre|between|from|de|du|sur|on|over)\s+", "", s, flags=re.I).strip("[]() ")
    parts = re.split(r"\s*(?:\.\.|:|;|…|\bà\b|\ba\b|\bto\b|\bet\b|\band\b|,(?=\s*[-+]?[\dπpe(]))\s*", s, maxsplit=1)
    if len(parts) != 2:
        raise PlotError("a range is two bounds")
    a, b = read_number(parts[0].strip("[]() ")), read_number(parts[1].strip("[]() "))
    if a == b:
        raise PlotError("empty range")
    return (min(a, b), max(a, b))


# ---------------------------------------------------------------- sampling, view and remarkable points

SCALES = ("linear", "logx", "logy", "loglog")
N_CARTESIAN = 241  # points sent per function (the x grid is implied by the view: x0, x1, n)
N_CURVE = 301  # points sent per parametric or polar curve (x, y pairs)
N_FINE = 2001  # grid of the root and extremum search
MAX_POINTS = 8  # remarkable points per kind and curve
DEFAULT_X = (-10.0, 10.0)
TRIG = {"sin", "cos", "tan"}


def round_sig(v: float, n: int = 6) -> float:
    if not math.isfinite(v) or v == 0:
        return 0.0 if v == 0 else v
    return round(v, n - 1 - int(math.floor(math.log10(abs(v)))))


def _grid(a: float, b: float, n: int, log: bool) -> list[float]:
    if log:
        la, lb = math.log10(a), math.log10(b)
        return [10 ** (la + (lb - la) * i / (n - 1)) for i in range(n)]
    return [a + (b - a) * i / (n - 1) for i in range(n)]


def _tf(v: float | None, log: bool) -> float | None:
    if v is None or not math.isfinite(v):
        return None
    if log:
        return math.log10(v) if v > 0 else None
    return v


def _robust(vals: list[float]) -> tuple[float, float]:
    """The bounds of what to show: every value, unless a few huge ones (an asymptote) would flatten the rest."""
    v = sorted(vals)
    lo, hi = v[0], v[-1]
    q1, q9 = v[int(0.03 * (len(v) - 1))], v[int(0.97 * (len(v) - 1))]
    core = q9 - q1
    if core > 0 and hi - lo > 6 * core:
        lo, hi = q1 - 0.25 * core, q9 + 0.25 * core
    return lo, hi


def _pad(lo: float, hi: float, with_zero: bool) -> tuple[float, float]:
    if hi - lo < 1e-12:
        d = max(1.0, abs(lo) * 0.5)
        lo, hi = lo - d, hi + d
    span = hi - lo
    if with_zero and lo > 0 and lo < 0.35 * span:
        lo = 0.0
    if with_zero and hi < 0 and -hi < 0.35 * span:
        hi = 0.0
    span = hi - lo
    return lo - 0.06 * span, hi + 0.06 * span


def _cuts(xs: list[float], ys: list[float | None], f, span: float, tx, ty) -> list[int]:
    """Indices i where the segment i → i+1 must not be drawn: a hole, or a jump the midpoint does not bridge
    (tan, 1/x): a continuous segment's middle lies between its ends, an asymptote's does not."""
    out = []
    for i in range(len(ys) - 1):
        a, b = ys[i], ys[i + 1]
        if a is None or b is None:
            out.append(i)
            continue
        if abs(b - a) <= 0.25 * span:
            continue
        lo, hi = min(a, b) - 1e-9 * span, max(a, b) + 1e-9 * span
        for k in (0.25, 0.5, 0.75):
            m = ty(f(tx(xs[i], xs[i + 1], k)))
            if m is None or not lo <= m <= hi:
                out.append(i)
                break
    return out


def _clamp(v: float | None, lo: float, hi: float) -> float | None:
    if v is None:
        return None
    span = hi - lo
    return max(lo - 4 * span, min(hi + 4 * span, v))


def _bisect(g, a: float, b: float, ga: float) -> float:
    for _ in range(80):
        m = (a + b) / 2
        gm = g(m)
        if not math.isfinite(gm):
            return math.nan
        if gm == 0:
            return m
        if (gm > 0) == (ga > 0):
            a, ga = m, gm
        else:
            b = m
        if b - a <= 1e-15 * max(1.0, abs(a)):
            break
    return (a + b) / 2


def _golden_min(g, a: float, b: float) -> float:
    r = (math.sqrt(5) - 1) / 2
    c, d = b - r * (b - a), a + r * (b - a)
    for _ in range(90):
        if g(c) < g(d):
            b = d
        else:
            a = c
        c, d = b - r * (b - a), a + r * (b - a)
    return (a + b) / 2


def roots_of(g, a: float, b: float, log: bool, tol: float) -> list[float]:
    """Zeros of g on [a, b]: sign changes refined by bisection (a pole is not a zero: |g| must be small there),
    and touching zeros (« x² ») found as small minima of |g|."""
    xs = _grid(a, b, N_FINE, log)
    gs = [g(x) for x in xs]
    out: list[float] = []
    for i in range(len(xs) - 1):
        ga, gb = gs[i], gs[i + 1]
        if not (math.isfinite(ga) and math.isfinite(gb)):
            continue
        if ga == 0:
            out.append(xs[i])
        elif (ga > 0) != (gb > 0) and gb != 0:
            r = _bisect(g, xs[i], xs[i + 1], ga)
            if math.isfinite(r) and abs(g(r)) <= tol:
                out.append(r)
        elif (
            0 < i
            and math.isfinite(gs[i - 1])
            and abs(ga) <= abs(gs[i - 1])
            and abs(ga) < abs(gb)
            and ((ga > 0) == (gb > 0) == (gs[i - 1] > 0))
        ):
            r = _golden_min(lambda x: abs(g(x)), xs[i - 1], xs[i + 1])
            if abs(g(r)) <= tol * 1e-3:
                out.append(r)
    for k, out_x in ((0, xs[0] - (xs[1] - xs[0])), (-1, xs[-1] + (xs[-1] - xs[-2]))):
        # a zero on a bound (« sin x » on [−2π, 2π]): tiny there and of the other sign just beyond it (« e^(−x²) »
        # is tiny at ±10 too, but never crosses)
        g_out = g(out_x) if not log or out_x > 0 else math.nan
        if (
            math.isfinite(gs[k])
            and abs(gs[k]) <= tol * 1e-3
            and math.isfinite(g_out)
            and (gs[k] == 0 or (g_out > 0) != (gs[k] > 0))
        ):
            out.append(xs[k])
    return _dedupe(out, (b - a) * 1e-7)


def _dedupe(xs: list[float], eps: float) -> list[float]:
    out: list[float] = []
    for x in sorted(xs):
        if not out or x - out[-1] > eps:
            out.append(x)
    return out


def extrema_of(f, a: float, b: float, log: bool, span: float) -> list[tuple[str, float]]:
    """Local maxima and minima strictly inside [a, b]: a sign change of the slope, refined as a zero of the
    symmetric difference; none next to a hole or a jump."""
    xs = _grid(a, b, N_FINE, log)
    ys = [f(x) for x in xs]
    out: list[tuple[str, float]] = []
    for i in range(1, len(xs) - 1):
        y0, y1, y2 = ys[i - 1], ys[i], ys[i + 1]
        if not all(math.isfinite(v) for v in (y0, y1, y2)):
            continue
        d1, d2 = y1 - y0, y2 - y1
        if abs(d1) + abs(d2) > 0.5 * span:  # a jump, not a turn
            continue
        kind = "max" if d1 > 0 and d2 <= 0 and (d2 < 0 or _next(ys, i) < 0) else (
            "min" if d1 < 0 and d2 >= 0 and (d2 > 0 or _next(ys, i) > 0) else "")  # fmt: skip
        if not kind:
            continue
        step = (b - a) * 1e-7 if not log else xs[i] * 1e-7

        def slope(x, s=step):
            return f(x + s) - f(x - s)

        lo, hi = xs[i - 1], xs[i + 1]
        sl, sh = slope(lo), slope(hi)
        if math.isfinite(sl) and math.isfinite(sh) and (sl > 0) != (sh > 0):
            x = _bisect(slope, lo, hi, sl)
        else:
            x = _golden_min((lambda v: -f(v)) if kind == "max" else f, lo, hi)
        if math.isfinite(x) and math.isfinite(f(x)):
            out.append((kind, x))
    seen: list[tuple[str, float]] = []
    for k, x in out:
        if not seen or abs(x - seen[-1][1]) > (b - a) * 1e-6:
            seen.append((k, x))
    return seen


def _next(ys, i) -> int:
    """After a flat run from i: +1 if the curve goes up, -1 if down, 0 if it stays flat or stops."""
    for v in ys[i + 1 :]:
        if not math.isfinite(v):
            return 0
        if v != ys[i]:
            return 1 if v > ys[i] else -1
    return 0


def default_range(curves: list[Curve], xscale: str) -> tuple[float, float]:
    if xscale in ("logx", "loglog"):
        return (0.01, 100.0)
    if curves and all(c.kind == "cartesian" and functions(c.trees[0]) and functions(c.trees[0]) <= TRIG
                      for c in curves):  # fmt: skip
        return (-2 * math.pi, 2 * math.pi)
    return DEFAULT_X


def compute(curves: list[Curve], rng: tuple[float, float] | None = None, *, xscale: str = "linear",
            yscale: str = "linear", derivative: bool = False, at: float | None = None) -> dict:  # fmt: skip
    """Everything the card draws and the model is told, computed here: sampled curves, view, cuts, remarkable
    points. Raises PlotError for what cannot be drawn."""
    kinds = {c.kind for c in curves}
    if len(kinds) > 1:
        raise PlotError("one kind of curve per graph (functions, parametric or polar)")
    kind = kinds.pop()
    if kind != "cartesian":
        return _compute_curve(curves, kind, rng, at)
    logx, logy = xscale in ("logx", "loglog"), yscale in ("logy", "loglog") or xscale == "loglog"
    a, b = rng or default_range(curves, "logx" if logx else "linear")
    if logx and a <= 0:
        raise PlotError("a logarithmic x axis needs x > 0")
    fns = [compile_fn(c.trees[0], "x") for c in curves]
    labels = [c.label for c in curves]
    roles = ["f"] * len(curves)
    if derivative:
        for i in range(len(curves)):

            def d(x, f=fns[i]):
                s = max(abs(x), 1.0) * 1e-6
                return (f(x + s) - f(x - s)) / (2 * s)

            fns.append(d)
            labels.append(f"({labels[i][4:]})′" if labels[i].startswith("y = ") else labels[i] + "′")
            roles.append("derivative")
    xs = _grid(a, b, N_CARTESIAN, logx)

    def ty(v):
        return _tf(v, logy)

    tys = [[ty(f(x)) for x in xs] for f in fns]
    finite = [v for row in tys for v in row if v is not None]
    if not finite:
        raise PlotError("the function has no value on this interval")
    lo, hi = _pad(*_robust(finite), not logy)
    span = hi - lo

    def tx(x0, x1, k):
        return 10 ** (math.log10(x0) + (math.log10(x1) - math.log10(x0)) * k) if logx else x0 + (x1 - x0) * k

    out_curves = []
    for j, f in enumerate(fns):
        cuts = _cuts(xs, tys[j], f, span, tx, ty)
        ys = [_clamp(v, lo, hi) for v in tys[j]]
        out_curves.append({"label": labels[j], "role": roles[j],
                           "y": [None if v is None else round_sig(10**v if logy else v, 4) for v in ys],
                           "cuts": cuts})  # fmt: skip
    ylo, yhi = (10**lo, 10**hi) if logy else (lo, hi)
    view = {"x": [round_sig(a, 8), round_sig(b, 8)], "y": [round_sig(ylo, 6), round_sig(yhi, 6)], "n": N_CARTESIAN}
    points = _cartesian_points(fns[: len(curves)], a, b, logx, (yhi - ylo) if logy else span, at)
    if rng is None and not logx and (a, b) == DEFAULT_X:
        # no interval asked: the window that shows the remarkable points (« x² − 4x + 3 »: [−2 ; 5], not ±10)
        xs_seen = [p["x"] for p in points if p["kind"] in ("root", "min", "max", "cross", "at")]
        if xs_seen:
            mid, half = (min(xs_seen) + max(xs_seen)) / 2, max(max(xs_seen) - min(xs_seen), 4.0) / 2 * 1.75
            na, nb = math.floor((mid - half) * 2) / 2, math.ceil((mid + half) * 2) / 2
            if nb - na < 0.8 * (b - a):
                got = compute(curves, (na, nb), xscale=xscale, yscale=yscale, derivative=derivative, at=at)
                got["auto_range"] = True
                return got
    return {"kind": "cartesian", "xscale": "log" if logx else "linear", "yscale": "log" if logy else "linear",
            "view": view, "curves": out_curves, "points": points, "range": (a, b)}  # fmt: skip


def _cartesian_points(fns, a, b, logx, span, at) -> list[dict]:
    pts: list[dict] = []
    tol = max(1e-9, 1e-7 * span)
    for j, f in enumerate(fns):
        rs = roots_of(f, a, b, logx, tol)
        for x in rs[:MAX_POINTS]:
            pts.append({"kind": "root", "curve": j, "x": x, "y": 0.0})
        if len(rs) > MAX_POINTS:
            pts.append({"kind": "more_roots", "curve": j, "n": len(rs)})
        for k, x in extrema_of(f, a, b, logx, span)[:MAX_POINTS]:
            pts.append({"kind": k, "curve": j, "x": x, "y": f(x)})
        if a < 0 < b and math.isfinite(f(0.0)) and not any(abs(p.get("x", 1)) < 1e-12 for p in pts if p["curve"] == j):
            pts.append({"kind": "yint", "curve": j, "x": 0.0, "y": f(0.0)})
        if at is not None and a <= at <= b:
            pts.append({"kind": "at", "curve": j, "x": at, "y": f(at)})
    for i in range(len(fns)):
        for j in range(i + 1, len(fns)):
            xs = roots_of(lambda x, f=fns[i], g=fns[j]: f(x) - g(x), a, b, logx, tol)
            for x in xs[:MAX_POINTS]:
                pts.append({"kind": "cross", "curve": i, "with": j, "x": x, "y": fns[i](x)})
    clean = []
    for p in pts:
        if p["kind"] == "more_roots" or (math.isfinite(p["x"]) and math.isfinite(p["y"])):
            clean.append({k: (round_sig(v, 12) if isinstance(v, float) else v) for k, v in p.items()})
    return clean


def _polar_xy(r):
    def xy(t):
        v = r(t)
        return (v * math.cos(t), v * math.sin(t)) if math.isfinite(v) else (math.nan, math.nan)

    return xy


def _param_xy(fx, fy):
    return lambda t: (fx(t), fy(t))


def _compute_curve(curves: list[Curve], kind: str, rng, at) -> dict:
    a, b = rng or (0.0, 2 * math.pi)
    if b - a > 200 * math.pi:
        raise PlotError("the parameter range is too wide")
    ts = _grid(a, b, N_CURVE, False)
    fxy, all_pts = [], []
    for c in curves:
        xy = _polar_xy(compile_fn(c.trees[0], "θ")) if kind == "polar" else _param_xy(
            compile_fn(c.trees[0], "t"), compile_fn(c.trees[1], "t"))  # fmt: skip
        fxy.append(xy)
        all_pts.append([xy(t) for t in ts])
    good = [p for pts in all_pts for p in pts if math.isfinite(p[0]) and math.isfinite(p[1])]
    if not good:
        raise PlotError("the curve has no point on this range")
    xlo, xhi = _pad(*_robust([p[0] for p in good]), True)
    ylo, yhi = _pad(*_robust([p[1] for p in good]), True)
    span = max(xhi - xlo, yhi - ylo)
    payload = []
    for c, pts, xy in zip(curves, all_pts, fxy, strict=True):
        cuts = []
        for i in range(len(pts) - 1):
            p, q = pts[i], pts[i + 1]
            if not all(math.isfinite(v) for v in (*p, *q)):
                cuts.append(i)
            elif math.hypot(q[0] - p[0], q[1] - p[1]) > 0.25 * span:
                m = xy((ts[i] + ts[i + 1]) / 2)
                gap = math.hypot(q[0] - p[0], q[1] - p[1])
                if not all(math.isfinite(v) for v in m) or math.hypot(m[0] - p[0], m[1] - p[1]) > gap:
                    cuts.append(i)
        flat = [[round_sig(_clamp(x, xlo, xhi), 4), round_sig(_clamp(y, ylo, yhi), 4)]
                if math.isfinite(x) and math.isfinite(y) else None for x, y in pts]  # fmt: skip
        payload.append({"label": c.label, "role": "f", "xy": flat, "cuts": cuts})
    points = []
    if at is not None and a <= at <= b:
        for j, xy in enumerate(fxy):
            x, y = xy(at)
            if math.isfinite(x) and math.isfinite(y):
                points.append({"kind": "at", "curve": j, "t": round_sig(at, 12), "x": round_sig(x, 12),
                               "y": round_sig(y, 12)})  # fmt: skip
    view = {"x": [round_sig(xlo, 6), round_sig(xhi, 6)], "y": [round_sig(ylo, 6), round_sig(yhi, 6)], "equal": True}
    return {"kind": kind, "xscale": "linear", "yscale": "linear", "view": view, "curves": payload,
            "points": points, "range": (a, b)}  # fmt: skip
