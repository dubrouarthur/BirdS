"""Exact computer algebra card (« Calcul formel »), from the user's own words. No network, no model for the maths.

« dérive x² sin(x) », « primitive de 1/(1+x²) », « intégrale de x e^x de 0 à 1 », « résous x² − 5x + 6 = 0 »,
« résous 2x + y = 7 et x − y = 2 », « x² − 4 > 0 », « factorise x³ − 1 », « factorise 360 », « développe (x+1)⁴ »,
« simplifie sin(x)² + cos(x)² », « limite de sin(x)/x en 0 », « développement limité de e^x en 0 à l'ordre 4 » ->
``detect`` reads the operation and its expression, ``compute`` works it out exactly (SymPy, BSD licence), ``card``
writes the card (type ``calc``, kind ``algebra``: the same lane as the exact calculator) and ``summary`` the results
handed to the model. A small model gets symbolic maths wrong; the harness does not, and it checks itself: a primitive
is differentiated back, a solution is substituted into its equation.

Safety. The user's text never reaches ``eval`` or ``sympify``: a small parser of its own builds the SymPy objects
from a closed grammar (numbers, single-letter symbols, a fixed list of functions and constants). Sizes are bounded
(characters, nodes, exponents, factorials) and the computation runs in a child process with a deadline
(``run``), so an expression that would run for ever costs a few seconds and no more.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

MAX_CHARS = 200
MAX_NODES = 160
MAX_DEPTH = 40
MAX_EXPONENT = 200
MAX_FACTORIAL = 60
MAX_SERIES = 12
TIMEOUT_S = 6.0
OPS = ("derive", "integrate", "solve", "factor", "expand", "simplify", "limit", "series")


class AlgebraError(ValueError):
    """The expression is not one this card works out (unreadable, too large, or outside the grammar)."""


# ------------------------------------------------------------------ the grammar

_FUNCS = ("asin", "acos", "atan", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh", "sin", "cos", "tan", "exp",
          "log10", "log2", "ln", "log", "sqrt", "racine", "cbrt", "abs")  # fmt: skip
_CONSTS = ("pi", "π", "oo", "∞", "inf", "infini", "infinity")
_SUPER = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9"}
_TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:[.,]\d+)?|\.\d+)|(?P<root>[√∛])|(?P<name>[A-Za-zπ∞]+)|(?P<op>\*\*|<=|>=|[-+*/^()|!=<>,]))")


def normalise(text: str) -> str:
    """The typed expression in the grammar's own alphabet (× ÷ − · ² …)."""
    s = str(text or "").strip()
    s = (s.replace("−", "-").replace("–", "-").replace("×", "*").replace("·", "*").replace("⋅", "*").replace("÷", "/")
         .replace("≤", "<=").replace("≥", ">=").replace("⩽", "<=").replace("⩾", ">=").replace("**", "^")
         .replace(" ", " ").replace(" ", " ").replace("’", "'"))  # fmt: skip
    s = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: "^" + "".join(_SUPER[c] for c in m.group(0)), s)
    s = s.replace("⁻", "^-").replace("^^", "^")
    return s


def _tokens(s: str) -> list[tuple[str, str]]:
    out, i = [], 0
    while i < len(s):
        if s[i].isspace():
            i += 1
            continue
        m = _TOKEN.match(s, i)
        if not m:
            raise AlgebraError(f"unreadable: {s[i : i + 8]!r}")
        i = m.end()
        if m.group("num"):
            out.append(("num", m.group("num").replace(",", ".")))
        elif m.group("root"):
            out.append(("func", "sqrt" if m.group("root") == "√" else "cbrt"))
        elif m.group("name"):
            out.extend(_split_name(m.group("name")))
        else:
            out.append(("op", m.group("op")))
    if len(out) > MAX_NODES:
        raise AlgebraError("too long")
    return out


def _split_name(word: str) -> list[tuple[str, str]]:
    """« sinx » -> sin, x ; « xy » -> x, y ; « pi » -> pi. Unknown words of several letters are refused: prose is
    not algebra (« développe ton idée » must not become t·o·n·i·d·e·e)."""
    out, i, low = [], 0, word.lower()
    singles = 0
    while i < len(word):
        for name in (*_FUNCS, *_CONSTS):
            if low.startswith(name, i):
                kind = "func" if name in _FUNCS else "const"
                out.append((kind, name))
                i += len(name)
                break
        else:
            c = word[i]
            if c.isalpha() and c.isascii():
                out.append(("sym", c))
                singles += 1
            else:
                raise AlgebraError(f"unknown name: {word!r}")
            i += 1
    if singles > 3 and not any(k == "func" for k, _ in out):
        raise AlgebraError(f"not algebra: {word!r}")
    return out


class _Parser:
    """Recursive descent over the tokens, building SymPy objects directly (no eval, no sympify)."""

    def __init__(self, toks, sp):
        self.t, self.i, self.sp, self.depth = toks, 0, sp, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else ("end", "")

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def expr(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise AlgebraError("too deep")
        left = self.term()
        while self.peek() in (("op", "+"), ("op", "-")):
            op = self.take()[1]
            right = self.term()
            left = left + right if op == "+" else left - right
        self.depth -= 1
        return left

    def term(self):
        left = self.unary()
        while True:
            k, v = self.peek()
            if (k, v) in (("op", "*"), ("op", "/")):
                self.take()
                right = self.unary()
                left = left * right if v == "*" else left / right
            elif k in ("num", "sym", "func", "const") or (k, v) == ("op", "("):
                left = left * self.power()  # implicit product: 2x, x(x+1), 2 sin x
            else:
                return left

    def unary(self):
        if self.peek() == ("op", "-"):
            self.take()
            return -self.unary()
        if self.peek() == ("op", "+"):
            self.take()
            return self.unary()
        return self.power()

    def power(self):
        sp = self.sp
        base = self.postfix()
        if self.peek() == ("op", "^"):
            self.take()
            exp = self.unary()  # right associative, and x^-2
            if exp.is_number:
                if not exp.is_real or abs(exp) > MAX_EXPONENT:
                    raise AlgebraError("exponent too large")
            if base.is_number and exp.is_number and base.is_real and abs(base) > 1 and abs(exp) > 64:
                raise AlgebraError("number too large")
            return sp.Pow(base, exp)
        return base

    def postfix(self):
        sp = self.sp
        v = self.atom()
        while self.peek() == ("op", "!"):
            self.take()
            if not (v.is_Integer and 0 <= v <= MAX_FACTORIAL):
                raise AlgebraError("factorial of a small whole number only")
            v = sp.factorial(v)
        return v

    def atom(self):
        sp = self.sp
        k, v = self.take()
        if k == "num":
            return sp.Rational(v) if "." in v else sp.Integer(v)
        if k == "sym":
            if v == "e":
                return sp.E
            return sp.Symbol(v, real=True)
        if k == "const":
            return sp.pi if v in ("pi", "π") else sp.oo
        if k == "func":
            return self.call(v)
        if (k, v) == ("op", "("):
            inner = self.expr()
            if self.take() != ("op", ")"):
                raise AlgebraError("missing )")
            return inner
        if (k, v) == ("op", "|"):
            inner = self.expr()
            if self.take() != ("op", "|"):
                raise AlgebraError("missing |")
            return sp.Abs(inner)
        raise AlgebraError("unexpected " + (v or "end"))

    def call(self, name):
        sp = self.sp
        power = None
        if self.peek() == ("op", "^"):  # sin^2(x)
            self.take()
            power = self.unary()
            if not (power.is_Integer and 0 < power <= MAX_EXPONENT):
                raise AlgebraError("power of a function: a small whole number")
        if self.peek() == ("op", "("):
            self.take()
            arg = self.expr()
            if self.take() != ("op", ")"):
                raise AlgebraError("missing )")
        else:
            arg = self.implicit_arg()
        fn = {
            "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "asin": sp.asin, "acos": sp.acos, "atan": sp.atan,
            "arcsin": sp.asin, "arccos": sp.acos, "arctan": sp.atan, "sinh": sp.sinh, "cosh": sp.cosh,
            "tanh": sp.tanh, "exp": sp.exp, "ln": sp.log, "log": sp.log, "sqrt": sp.sqrt, "racine": sp.sqrt,
            "cbrt": sp.cbrt, "abs": sp.Abs, "log10": lambda a: sp.log(a, 10), "log2": lambda a: sp.log(a, 2),
        }[name]  # fmt: skip
        out = fn(arg)
        return out**power if power is not None else out

    def implicit_arg(self):
        """« sin x », « sin 2x », « ln x^2 »: the argument is the product of what follows, up to an operator."""
        k, _ = self.peek()
        if k not in ("num", "sym", "const", "func"):
            raise AlgebraError("a function needs its argument")
        arg = self.power()
        while self.peek()[0] in ("sym", "const"):
            arg = arg * self.power()
        return arg


def _sympy():
    import sympy

    return sympy


def parse(text: str):
    """One expression -> a SymPy object. Raises ``AlgebraError`` on anything outside the grammar."""
    s = normalise(text)
    if not s or len(s) > MAX_CHARS:
        raise AlgebraError("empty or too long")
    sp = _sympy()
    toks = _tokens(s)
    if any(t == ("op", o) for t in toks for o in ("=", "<", ">", "<=", ">=", ",")):
        raise AlgebraError("one expression expected")
    p = _Parser(toks, sp)
    try:
        out = p.expr()
    except (ZeroDivisionError, RecursionError, TypeError, ValueError) as e:
        if isinstance(e, AlgebraError):
            raise
        raise AlgebraError(str(e) or "invalid") from e
    if p.peek()[0] != "end":
        raise AlgebraError("unexpected " + p.peek()[1])
    if out.has(sp.nan, sp.zoo):
        raise AlgebraError("undefined")
    return out


_REL = re.compile(r"(<=|>=|=|<|>)")


def parse_relation(text: str):
    """« a = b », « a > b »… -> (kind, lhs, rhs); a bare expression is « = 0 »."""
    parts = _REL.split(normalise(text))
    if len(parts) == 1:
        return "=", parse(parts[0]), _sympy().Integer(0)
    if len(parts) != 3 or not parts[0].strip() or not parts[2].strip():
        raise AlgebraError("one relation expected")
    return parts[1], parse(parts[0]), parse(parts[2])


# ------------------------------------------------------------------ reading the ask

_VAR = r"(?P<var>[a-zA-Z])"
_WRT = re.compile(rf"\s*(?:par rapport [àa]|with respect to|selon|en fonction de|wrt)\s+{_VAR}\b", re.I)
_TAIL = re.compile(
    r"\s*(?:[?.!…]+|s'?il (?:te|vous) pla[iî]t|stp|svp|please|merci|thanks?( you)?|pas [àa] pas|step by step|"
    r"en d[ée]tail|dans (?:R|ℝ|C|ℂ)|in (?:R|ℝ))\s*$",
    re.I,
)
_LEAD = re.compile(
    r"^\s*(?:(?:peux|pourrais|pouvez|pourriez)[- ](?:tu|vous)\s+|can you\s+|could you\s+|please\s+|"
    r"j'aimerais\s+|je (?:veux|voudrais|souhaite)\s+|i (?:want|need) to\s+|merci de\s+|aide[- ]moi [àa]\s+|"
    r"help me\s+|comment\s+|how (?:do i|to)\s+|calcule[rz]?\s+|compute\s+|calculate\s+|donne(?:[- ]moi)?\s+|"
    r"give me\s+|trouve[rz]?\s+|find\s+|d[ée]termine[rz]?\s+|what is\s+|what's\s+|quelle? est\s+|quelles? sont\s+)+",
    re.I,
)
_ART = r"(?:(?:la|le|les|l'|une?|des|the|an?)\s*)?"
_OF = r"(?:\s*(?:de la fonction|de l'expression|de l'[ée]quation|du polyn[oô]me|of the function|of|de|d'|du|:)\s*)?"
_F_EQ = re.compile(r"^\s*(?:[fghy]\s*\(\s*[a-z]\s*\)|y)\s*=\s*", re.I)

_CUES: list[tuple[str, re.Pattern]] = [
    ("series", re.compile(
        rf"^{_ART}(?:d[ée]veloppement limit[ée]|dl|d[ée]veloppement (?:de|en s[ée]rie de) taylor|s[ée]rie de taylor|"
        rf"taylor (?:series|expansion)|series expansion|maclaurin series)(?![A-Za-zÀ-ÿ]){_OF}(?P<body>.+)$", re.I)),
    ("limit", re.compile(rf"^{_ART}(?:limite?|lim)(?![A-Za-zÀ-ÿ]){_OF}(?P<body>.+)$", re.I)),
    ("derive", re.compile(
        rf"^(?:{_ART}d[ée]riv[ée]e?s?(?P<nth>\s+(?:seconde|deuxi[èe]me|troisi[èe]me|n?\d+\s?(?:e|[èe]me)))?|"
        rf"d[ée]river|d[ée]rive[rz]?(?:\s+(?P<times>deux|trois|2|3)\s+fois)?|differentiate|"
        rf"{_ART}(?P<nth2>second |third )?derivative|d\s*/\s*d[a-z])(?![A-Za-zÀ-ÿ]){_OF}(?P<body>.+)$", re.I)),
    ("integrate", re.compile(
        rf"^(?:{_ART}(?:int[ée]grale|primitives?|antiderivative|integral)|int[èe]gre[rz]?|int[ée]grer|integrate|∫)(?![A-Za-zÀ-ÿ])"
        rf"{_OF}(?P<body>.+)$", re.I)),
    ("solve", re.compile(
        rf"^(?:r[ée]sou(?:s|dre|t)|r[ée]solvez|r[ée]solution|solve|{_ART}(?:solutions?|racines?|roots?|z[ée]ros?)"
        rf"|pour quel(?:le)?s? valeurs? de [a-z]|for (?:what|which) values? of [a-z])(?![A-Za-zÀ-ÿ])"
        rf"(?:\s+(?:le syst[èe]me|the system|l'[ée]quation|l'in[ée]quation|the equation|the inequality|for [a-z]))?"
        rf"{_OF}(?P<body>.+)$", re.I)),
    ("factor", re.compile(
        rf"^(?:factorise[rz]?|factoriser|factorisation|factor(?:i[sz]e)?|"
        rf"d[ée]compose[rz]?(?: en (?:produit de )?facteurs premiers)?|{_ART}d[ée]composition en facteurs premiers|"
        rf"prime factori[sz]ation|prime factors)(?![A-Za-zÀ-ÿ]){_OF}(?P<body>.+)$", re.I)),
    ("expand", re.compile(rf"^(?:d[ée]veloppe[rz]?(?: et r[ée]dui[st]?[rez]*)?|d[ée]velopper|expand)(?![A-Za-zÀ-ÿ]){_OF}(?P<body>.+)$", re.I)),
    ("simplify", re.compile(rf"^(?:simplifie[rz]?|simplifier|r[ée]dui[st]?[rez]*|simplify|reduce)(?![A-Za-zÀ-ÿ]){_OF}(?P<body>.+)$", re.I)),
]  # fmt: skip

_BOUNDS = re.compile(
    r"\s*(?:,\s*)?(?:pour [a-z] (?:allant )?|for [a-z] )?(?:de|entre|from|between)\s+(?P<a>[^ ]+?)\s+(?:[àa]|et|to|and)\s+"
    r"(?P<b>[^ ]+)\s*$", re.I)  # fmt: skip
_AT = re.compile(
    rf"\s*(?:,\s*)?(?:quand|lorsque|when|as|si|pour)?\s*{_VAR}?\s*(?:tend vers|→|->|approaches|goes to|tends to)\s*"
    r"(?P<a>[^ ]+?)(?P<side>\s*(?:\^?[+-]|par (?:valeurs )?(?:sup[ée]rieures?|inf[ée]rieures?)|"
    r"[àa] (?:droite|gauche)|from the (?:right|left)|from (?:above|below)))?\s*$", re.I)  # fmt: skip
_EN = re.compile(
    r"\s*(?:,\s*)?(?:en|at|au voisinage de|around|near|about)\s+(?:[a-z]\s*=\s*)?(?P<a>(?:\+|-)?\s*(?:l'infini|"
    r"infini|infinity|oo|∞|[^ ]+?))(?P<side>\s*(?:\^?[+-]|[àa] (?:droite|gauche)|from the (?:right|left)))?\s*$", re.I)  # fmt: skip
_ORDER = re.compile(r"\s*(?:,\s*)?(?:[àa] l'ordre|d'ordre|ordre|(?:up )?to order|of order|order)\s+(?P<n>\d{1,2})\s*$", re.I)
_AND = re.compile(r"\s*(?:;|\bet\b|\band\b|,(?!\d))\s*", re.I)
_NTH = {"seconde": 2, "deuxième": 2, "deuxieme": 2, "troisième": 3, "troisieme": 3, "deux": 2, "trois": 3,
        "second": 2, "third": 3}  # fmt: skip
_BARE = re.compile(r"^[\s0-9a-zA-Zπ√^*/+\-().,|²³⁴⁵⁶⁷⁸⁹×·÷−≤≥<>=!]+$")


def _point(raw: str) -> str:
    """A bound or a point as written, checked: « +l'infini » -> « oo », « e » stays « e »."""
    s = normalise(raw).strip().lower().replace("l'infini", "oo").replace("infinity", "oo").replace("infini", "oo")
    s = re.sub(r"\s+", "", s).replace("∞", "oo").replace("+oo", "oo")
    if parse(s).free_symbols:
        raise AlgebraError("a point is a number")
    return s


def _maths(body: str) -> bool:
    """A cheap look before parsing: algebra has a variable or a digit, and an operator, a function or a power."""
    return bool(re.search(r"[a-zA-Z0-9]", body)) and len(body) <= MAX_CHARS


def detect(text: str, lang: str = "fr") -> dict | None:
    """{kind: "algebra", op, expr, …} for an ask of symbolic maths in the user's words, or None. Nothing fires on
    prose: the body after the cue must parse whole in the closed grammar and carry a symbol (or, for a
    factorisation, be a whole number)."""
    t = " ".join(str(text or "").split())
    if not t or len(t) > 300:
        return None
    t = _TAIL.sub("", _TAIL.sub("", t))
    t = _LEAD.sub("", t)
    try:
        for op, cue in _CUES:
            m = cue.match(t)
            if m and _maths(m.group("body")):
                got = _read(op, m, lang)
                if got:
                    return got
        if _BARE.match(t) and re.search(r"[a-zA-Z]", t) and re.search(r"<=|>=|[=<>≤≥]", t):
            got = _solve(t)  # « x^2 - 5x + 6 = 0 » on its own; « x = 3 » is a statement, not a question
            if got and not got.get("system"):
                _, lhs, rhs = parse_relation(got["expr"])
                if (lhs - rhs).count_ops() < 2:
                    return None
            return got
    except (AlgebraError, RecursionError):
        return None
    return None


def _read(op: str, m: re.Match, lang: str) -> dict | None:
    body = _F_EQ.sub("", m.group("body").strip()) if op != "solve" else m.group("body").strip()
    var = None
    w = _WRT.search(body)
    if w:
        var, body = w.group("var"), body[: w.start()] + body[w.end() :]
    got: dict = {"kind": "algebra", "op": op}
    if op == "derive":
        g = m.groupdict()
        word = (g.get("nth") or g.get("times") or g.get("nth2") or "").strip().lower()
        n = _NTH.get(word) or (int(re.sub(r"\D", "", word)) if re.search(r"\d", word) else 1)
        if not 1 <= n <= 6:
            return None
        got["order"] = n
        dm = re.match(r"d\s*/\s*d([a-z])", m.group(0), re.I)
        var = var or (dm.group(1) if dm else None)
    if op == "integrate":
        b = _BOUNDS.search(body)
        if b:
            got["bounds"] = [_point(b.group("a")), _point(b.group("b"))]
            body = body[: b.start()]
        body = re.sub(r"\s*d([a-z])\s*$", lambda d: _set(got, "dvar", d.group(1)), body)
        var = var or got.pop("dvar", None)
    if op in ("limit", "series"):
        if op == "series":
            o = _ORDER.search(body)
            n = int(o.group("n")) if o else 5
            if not 1 <= n <= MAX_SERIES:
                return None
            got["order"] = n
            body = body[: o.start()] if o else body
        a = _AT.search(body) or _EN.search(body)
        if a:
            got["at"] = _point(a.group("a"))
            side = (a.group("side") or "").lower()
            if side:
                got["side"] = "+" if re.search(r"\+|sup|droite|right|above", side) else "-"
            var = var or a.groupdict().get("var")
            body = body[: a.start()]
        elif op == "limit":
            return None  # a limit needs its point
        else:
            got["at"] = "0"
        if op == "series" and not o:
            o2 = _ORDER.search(body)
            if o2:
                got["order"] = int(o2.group("n"))
                body = body[: o2.start()]
    body = _TAIL.sub("", body).strip(" :,")
    if op == "solve":
        return _solve(body, var)
    sp = _sympy()
    if op == "factor" and re.fullmatch(r"\d{1,18}", body.replace(" ", "")):
        n = int(body.replace(" ", ""))
        return {"kind": "algebra", "op": "factor", "expr": str(n), "integer": n} if n >= 2 else None
    e = parse(body)
    syms = sorted(s.name for s in e.free_symbols)
    if not syms:
        if op in ("simplify", "expand") and not e.is_Rational and e.count_ops() >= 1:
            got.update(expr=body, var="")  # « simplifie √50 + √18 »: exact numbers
            return got
        return None
    if op in ("simplify", "expand", "factor") and e.count_ops() < 1:
        return None
    var = var or ("x" if "x" in syms else syms[0])
    if var not in syms and op in ("derive", "integrate", "limit", "series"):
        if op != "derive":
            return None
    got.update(expr=body, var=var)
    _ = sp
    return got


def _set(d: dict, k: str, v: str) -> str:
    d[k] = v
    return ""


def _solve(body: str, var: str | None = None) -> dict | None:
    parts = [p for p in _AND.split(body) if p.strip()]
    if not 1 <= len(parts) <= 3:
        return None
    rels = [parse_relation(p) for p in parts]
    syms = sorted({s.name for _, a, b in rels for s in (a - b).free_symbols})
    if not syms:
        return None
    if len(parts) == 1:
        kind, lhs, rhs = rels[0]
        if kind == "=" and "=" not in normalise(parts[0]) and (lhs - rhs).count_ops() < 1:
            return None  # « résous x » is not an equation
        var = var or ("x" if "x" in syms else syms[0])
        return {"kind": "algebra", "op": "solve", "expr": parts[0].strip(), "var": var}
    if any(k != "=" for k, _, _ in rels) or len(syms) > 3:
        return None
    return {"kind": "algebra", "op": "solve", "expr": " ; ".join(p.strip() for p in parts), "var": ",".join(syms),
            "system": True}  # fmt: skip


_PHRASE = {
    "derive": "differentiate {e}", "integrate": "integrate {e}", "solve": "solve {e}", "factor": "factor {e}",
    "expand": "expand {e}", "simplify": "simplify {e}", "limit": "limit of {e} as x approaches {at}",
    "series": "taylor series of {e} at {at} order {n}",
}  # fmt: skip


def ask(op: str, expr: str, *, at: str = "", order: int = 0, lo: str = "", hi: str = "") -> dict | None:
    """The same reading as ``detect`` for an ask made in the card (an operation picked, an expression typed): one
    validated lane for both. None when the expression is not algebra."""
    if op not in OPS or not str(expr or "").strip() or len(expr) > MAX_CHARS:
        return None
    e = " ".join(str(expr).split())
    if re.search(r"\b(?:from|to|as|at|order|approaches|of)\b", e, re.I):
        return None  # the card's field holds an expression, not a sentence
    text = _PHRASE[op].format(e=e, at=(at or "0").strip(), n=order or 5)
    if op == "integrate" and lo.strip() and hi.strip():
        text += f" from {lo.strip()} to {hi.strip()}"
    return detect(text, "en")


# ------------------------------------------------------------------ the maths


def _tidy(sp, e):
    """The shortest of a few equivalent writings (a derivative straight from the rules is rarely the nicest)."""
    cands = [e]
    for f in (sp.simplify, sp.factor_terms, sp.together):
        try:
            cands.append(f(e))
        except Exception:  # noqa: BLE001 - a rewriting that fails is simply not a candidate
            pass
    return min(cands, key=lambda c: (c.count_ops(), len(str(c))))


def _is_zero(sp, e) -> bool:
    try:
        return sp.simplify(e) == 0
    except Exception:  # noqa: BLE001
        return False


def compute(got: dict) -> dict:
    """The exact result of one ask: {op, input, result, extra…} of SymPy objects (``card`` writes them out)."""
    sp = _sympy()
    op = got["op"]
    if op == "factor" and "integer" in got:
        return {"op": op, "integer": got["integer"], "factors": sp.factorint(got["integer"])}
    if op == "solve":
        return _compute_solve(sp, got)
    e = parse(got["expr"])
    x = sp.Symbol(got["var"], real=True) if got.get("var") else None
    out: dict = {"op": op, "input": e, "var": x}
    if op == "derive":
        n = got.get("order", 1)
        out.update(order=n, result=_tidy(sp, sp.diff(e, x, n)))
    elif op == "integrate":
        if got.get("bounds"):
            lo, hi = (parse(b) for b in got["bounds"])
            val = sp.integrate(e, (x, lo, hi))
            if val.has(sp.Integral):
                raise AlgebraError("no closed form")
            out.update(bounds=(lo, hi), result=sp.simplify(val))
        else:
            prim = sp.integrate(e, x)
            if prim.has(sp.Integral):
                raise AlgebraError("no elementary primitive")
            out.update(result=prim, checked=_is_zero(sp, sp.diff(prim, x) - e))
    elif op == "factor":
        out.update(result=sp.factor(e))
    elif op == "expand":
        out.update(result=sp.expand(e))
    elif op == "simplify":
        out.update(result=sp.simplify(e))
    elif op == "limit":
        a = parse(got["at"])
        side = got.get("side")
        if side or a in (sp.oo, -sp.oo):
            out.update(at=a, side=side, result=sp.limit(e, x, a, side or ("-" if a == sp.oo else "+")))
        else:
            left, right = sp.limit(e, x, a, "-"), sp.limit(e, x, a, "+")
            out.update(at=a, result=right if left == right else None, left=left, right=right)
        if any(isinstance(v, sp.Limit) or (v is not None and v.has(sp.Limit, sp.AccumBounds))
               for v in (out.get("result"), out.get("left"), out.get("right"))):  # fmt: skip
            raise AlgebraError("limit not found")
    elif op == "series":
        a, n = parse(got.get("at", "0")), got.get("order", 5)
        if a in (sp.oo, -sp.oo):
            raise AlgebraError("series at a finite point")
        ser = sp.series(e, x, a, n + 1)
        out.update(at=a, order=n, result=ser.removeO(), series=ser)
    else:
        raise AlgebraError(op)
    res = out.get("result")
    if res is not None and res.has(sp.nan, sp.zoo):
        raise AlgebraError("undefined")
    return out


def _compute_solve(sp, got: dict) -> dict:
    if got.get("system"):
        rels = [parse_relation(p) for p in got["expr"].split(";")]
        eqs = [sp.Eq(a, b) for _, a, b in rels]
        syms = [sp.Symbol(n, real=True) for n in got["var"].split(",")]
        sols = sp.solve(eqs, syms, dict=True)
        ok = all(_is_zero(sp, (eq.lhs - eq.rhs).subs(s)) for s in sols for eq in eqs) if sols else False
        return {"op": "solve", "system": eqs, "vars": syms, "solutions": sols, "checked": ok}
    kind, lhs, rhs = parse_relation(got["expr"])
    x = sp.Symbol(got["var"], real=True)
    if kind != "=":
        rel = {"<": sp.Lt, ">": sp.Gt, "<=": sp.Le, ">=": sp.Ge}[kind](lhs, rhs)
        sol = sp.solve_univariate_inequality(rel, x, relational=False)
        return {"op": "solve", "relation": rel, "var": x, "set": sol}
    eq = sp.Eq(lhs, rhs, evaluate=False)
    f = lhs - rhs
    xc = sp.Symbol(got["var"])  # complex roots are worth showing for a polynomial
    sol = sp.solveset(f.subs(x, xc), xc, sp.S.Complexes)
    if isinstance(sol, sp.FiniteSet):
        numeric = any(r.has(sp.CRootOf) for r in sol)  # no closed form (degree 5 and more): decimal values
        roots = [sp.N(r, 6) if numeric else r for r in sol]
        roots = sorted(roots, key=lambda r: (not r.is_real, sp.re(r).evalf(), sp.im(r).evalf()))
        if numeric:
            return {"op": "solve", "equation": eq, "var": x, "real": [r for r in roots if r.is_real],
                    "complex": [r for r in roots if not r.is_real], "checked": False, "numeric": True}
        real = [r for r in roots if r.is_real]
        other = [r for r in roots if not r.is_real]
        ok = all(_is_zero(sp, f.subs(x, r)) for r in roots)
        return {"op": "solve", "equation": eq, "var": x, "real": real, "complex": other, "checked": ok}
    sol = sp.solveset(f, x, sp.S.Reals)
    if isinstance(sol, sp.ConditionSet) or sol.has(sp.ConditionSet):
        raise AlgebraError("no closed-form solution")
    if isinstance(sol, sp.FiniteSet):
        return {"op": "solve", "equation": eq, "var": x, "real": sorted(sol, key=lambda r: r.evalf()), "complex": [],
                "checked": all(_is_zero(sp, f.subs(x, r)) for r in sol)}  # fmt: skip
    return {"op": "solve", "equation": eq, "var": x, "set": sol}


# ------------------------------------------------------------------ writing


def _tex(sp, e, lang: str) -> str:
    return sp.latex(e, ln_notation=True, decimal_separator="comma" if lang == "fr" else "period",
                    inv_trig_style="full", imaginary_unit="i")  # fmt: skip


def text_of(e, order=None) -> str:
    """Plain writing for the model and the clipboard: « 2*x*sin(x) + x^2*cos(x) »."""
    sp = _sympy()
    s = sp.sstr(e, order=order)
    s = s.replace("**", "^").replace("log(", "ln(").replace("sqrt(", "√(")
    s = re.sub(r"√\((\w+)\)", r"√\1", s)
    for a, b in (("oo", "∞"), ("pi", "π"), ("I", "i"), ("E", "e")):
        s = re.sub(rf"\b{a}\b", b, s)
    return s


def _approx(sp, e, lang: str) -> str:
    """A decimal reading of an exact value that is not already a plain number (« √2 ≈ 1,4142 »), or ''."""
    if e is None or e.free_symbols or e.is_Integer or not e.is_number or e in (sp.oo, -sp.oo):
        return ""
    try:
        v = sp.N(e, 8)
        if not v.is_real:
            re_, im = sp.re(v), sp.im(v)
            s = f"{float(re_):.5g} {'+' if im >= 0 else '−'} {abs(float(im)):.5g}i" if abs(re_) > 1e-12 else f"{float(im):.5g}i"
        else:
            if e.is_Float:
                s = f"{float(e):.5g}"
            elif e.is_Rational and len(str(e.q)) <= 4 and sp.Rational(str(float(e))) == e:
                s = f"{float(e):.10g}"
            else:
                s = f"{float(v):.6g}"
    except (TypeError, ValueError, OverflowError):
        return ""
    s = s.replace("-", "−")
    return s.replace(".", ",") if lang == "fr" else s


_T = {
    "title": ("Calcul formel", "Computer algebra"),
    "derive": ("Dérivée", "Derivative"), "integrate": ("Primitive", "Antiderivative"),
    "integral": ("Intégrale", "Integral"), "solve": ("Équation", "Equation"), "system": ("Système", "System"),
    "inequality": ("Inéquation", "Inequality"), "factor": ("Factorisation", "Factorisation"),
    "primes": ("Facteurs premiers", "Prime factors"), "expand": ("Développement", "Expansion"),
    "simplify": ("Simplification", "Simplification"), "limit": ("Limite", "Limit"),
    "series": ("Développement limité", "Taylor expansion"),
    "expression": ("Expression", "Expression"), "result": ("Résultat", "Result"),
    "approx": ("Valeur approchée", "Approximate value"), "solutions": ("Solutions", "Solutions"),
    "solution": ("Solution", "Solution"), "complex": ("Solutions complexes", "Complex solutions"),
    "none": ("Aucune solution réelle", "No real solution"), "left": ("À gauche", "From the left"),
    "right": ("À droite", "From the right"),
    "nolimit": ("Pas de limite : les limites à gauche et à droite diffèrent.",
                "No limit: the left and right limits differ."),
    "chk_prim": ("Vérifié : la dérivée de cette primitive redonne l'expression.",
                 "Checked: differentiating this antiderivative gives the expression back."),
    "chk_sol": ("Vérifié : chaque solution, reportée dans l'équation, la satisfait.",
                "Checked: each solution, put back into the equation, satisfies it."),
    "source": ("Calcul exact par le harnais de Bird · moteur SymPy (licence BSD)",
               "Exact computation by Bird's harness · SymPy engine (BSD licence)"),
    "const": ("C : constante réelle quelconque.", "C: any real constant."),
}  # fmt: skip


def card(got: dict, lang: str = "fr") -> dict:
    """The card: {type: "calc", kind: "algebra", op, title, subtitle, expr, var, lines[{label, tex, text, main}],
    rows[{label, value}], check, note, source}. ``lines`` are typeset by the browser (KaTeX); ``rows`` are the same
    results in plain text (the model's facts, copy, screen readers)."""
    sp = _sympy()
    lang = "en" if lang == "en" else "fr"
    i = 0 if lang == "fr" else 1
    L = lambda k: _T[k][i]  # noqa: E731
    r = compute(got)
    op = r["op"]
    lines: list[dict] = []
    check = note = ""

    def line(label, tex, text, main=False):
        lines.append({"label": label, "tex": tex, "text": text, **({"main": True} if main else {})})

    def value(label, e, main=False):
        line(label, _tex(sp, e, lang), text_of(e), main)
        a = _approx(sp, e, lang)
        if a and main:
            line(L("approx"), "\\approx " + a.replace(",", "{,}"), "≈ " + a)

    sub = L(op)
    if op == "factor" and "integer" in r:
        sub = L("primes")
        fs = sorted(r["factors"].items())
        tex = " \\times ".join(f"{p}^{{{k}}}" if k > 1 else str(p) for p, k in fs)
        txt = " × ".join(f"{p}^{k}" if k > 1 else str(p) for p, k in fs)
        line(L("result"), f"{r['integer']} = {tex}", f"{r['integer']} = {txt}", True)
    elif op == "solve":
        sub, check, note = _solve_lines(sp, r, lang, L, line)
    else:
        e, x = r["input"], r["var"]
        xt = x.name if x is not None else ""
        if op == "derive":
            n = r["order"]
            d = f"\\frac{{\\mathrm{{d}}{'^' + str(n) if n > 1 else ''}}}{{\\mathrm{{d}}{xt}{'^' + str(n) if n > 1 else ''}}}"
            line(L("expression"), f"f({xt}) = {_tex(sp, e, lang)}", f"f({xt}) = {text_of(e)}")
            line(L("derive"), f"{d}\\,f({xt}) = {_tex(sp, r['result'], lang)}",
                 f"f{chr(39) * n}({xt}) = {text_of(r['result'])}", True)  # fmt: skip
        elif op == "integrate" and r.get("bounds"):
            sub = L("integral")
            lo, hi = r["bounds"]
            line(L("integral"), f"\\int_{{{_tex(sp, lo, lang)}}}^{{{_tex(sp, hi, lang)}}} {_wrap(sp, e, lang)}"
                 f"\\,\\mathrm{{d}}{xt} = {_tex(sp, r['result'], lang)}",
                 f"∫ de {text_of(lo)} à {text_of(hi)} de {text_of(e)} d{xt} = {text_of(r['result'])}" if lang == "fr"
                 else f"∫ from {text_of(lo)} to {text_of(hi)} of {text_of(e)} d{xt} = {text_of(r['result'])}", True)  # fmt: skip
            a = _approx(sp, r["result"], lang)
            if a:
                line(L("approx"), "\\approx " + a.replace(",", "{,}"), "≈ " + a)
        elif op == "integrate":
            line(L("integrate"), f"\\int {_wrap(sp, e, lang)}\\,\\mathrm{{d}}{xt} = {_tex(sp, r['result'], lang)} + C",
                 f"∫ {text_of(e)} d{xt} = {text_of(r['result'])} + C", True)  # fmt: skip
            check = L("chk_prim") if r.get("checked") else ""
            note = L("const")
        elif op == "limit":
            a = r["at"]
            side = {"+": "^{+}", "-": "^{-}"}.get(r.get("side") or "", "")
            head = f"\\lim_{{{xt} \\to {_tex(sp, a, lang)}{side}}} {_wrap(sp, e, lang)}"
            htxt = f"lim ({xt} → {text_of(a)}{r.get('side') or ''}) {text_of(e)}"
            if r.get("result") is None:
                line(L("expression"), head, htxt)
                value(L("left"), r["left"], True)
                value(L("right"), r["right"], True)
                note = L("nolimit")
            else:
                line(L("limit"), f"{head} = {_tex(sp, r['result'], lang)}", f"{htxt} = {text_of(r['result'])}", True)
        elif op == "series":
            a, n = r["at"], r["order"]
            o = f"o\\!\\left({'x' if a == 0 else f'({xt} - {_tex(sp, a, lang)})'}^{{{n}}}\\right)".replace("x", xt, 1)
            poly = sp.latex(r["result"], order="rev-lex", ln_notation=True,
                            decimal_separator="comma" if lang == "fr" else "period")  # fmt: skip
            line(L("series"), f"{_tex(sp, e, lang)} = {poly} + {o}",
                 f"{text_of(e)} = {text_of(r['result'], 'rev-lex')} + o(({xt} − {text_of(a)})^{n})" if a != 0
                 else f"{text_of(e)} = {text_of(r['result'], 'rev-lex')} + o({xt}^{n})", True)  # fmt: skip
        else:
            if e.free_symbols:
                line(L("expression"), _tex(sp, e, lang), text_of(e))
            value(L(op) if op != "simplify" else L("result"), r["result"], True)
    rows = [{"label": ln["label"], "value": ln["text"], **({"main": True} if ln.get("main") else {})} for ln in lines]
    return {"type": "calc", "v": 1, "kind": "algebra", "op": op, "title": L("title"), "subtitle": sub,
            "expr": got["expr"], "var": got.get("var", ""), "lang": lang, "lines": lines, "rows": rows,
            **({"bounds": got["bounds"]} if got.get("bounds") else {}),
            **({"at": got["at"]} if got.get("at") else {}), **({"order": got["order"]} if got.get("order") else {}),
            "check": check, "note": note, "source": L("source"), "inputs": []}  # fmt: skip


def _wrap(sp, e, lang: str) -> str:
    t = _tex(sp, e, lang)
    return f"\\left({t}\\right)" if e.is_Add else t


def _solve_lines(sp, r: dict, lang: str, L, line) -> tuple[str, str, str]:
    fr = lang == "fr"
    if "system" in r:
        eqs = " \\\\ ".join(_tex(sp, q, lang) for q in r["system"])
        line(L("system"), f"\\begin{{cases}} {eqs} \\end{{cases}}", " ; ".join(f"{text_of(q.lhs)} = {text_of(q.rhs)}" for q in r["system"]))
        sols = r["solutions"]
        if not sols:
            line(L("solutions"), "\\varnothing", "aucune solution" if fr else "no solution", True)
        for s in sols[:4]:
            pairs = [(v, s[v]) for v in r["vars"] if v in s]
            line(L("solution"), ",\\; ".join(f"{v.name} = {_tex(sp, val, lang)}" for v, val in pairs),
                 (" et " if fr else " and ").join(f"{v.name} = {text_of(val)}" for v, val in pairs), True)  # fmt: skip
        return L("system"), (L("chk_sol") if r.get("checked") and sols else ""), ""
    x = r["var"]
    if "relation" in r:
        line(L("inequality"), _tex(sp, r["relation"], lang), text_of(r["relation"]))
        line(L("solutions"), f"{x.name} \\in {_tex(sp, r['set'], lang)}", f"{x.name} ∈ {_set_text(sp, r['set'], lang)}", True)
        return L("inequality"), "", ""
    eq = r["equation"]
    line(L("solve"), f"{_tex(sp, eq.lhs, lang)} = {_tex(sp, eq.rhs, lang)}", f"{text_of(eq.lhs)} = {text_of(eq.rhs)}")
    if "set" in r:
        line(L("solutions"), f"{x.name} \\in {_tex(sp, r['set'], lang)}", f"{x.name} ∈ {_set_text(sp, r['set'], lang)}", True)
        return L("solve"), "", ""
    real, other = r["real"], r["complex"]

    def many(label, roots, main):
        if r.get("numeric"):  # decimal values only: said as such, in the reader's notation
            apx = [_approx(sp, v, lang) for v in roots]
            line(label, ",\\quad ".join(f"{x.name} \\approx {a.replace(',', '{,}')}" for a in apx),
                 " ; ".join(f"{x.name} ≈ {a}" for a in apx), main)  # fmt: skip
            return
        each = [f"{x.name} = {_tex(sp, v, lang)}" for v in roots]
        # three roots and more are stacked: a phone shows them all without scrolling sideways
        tex = ",\\quad ".join(each) if len(each) < 3 else "\\begin{aligned} &" + " \\\\ &".join(each) + " \\end{aligned}"
        txt = (" ou " if fr else " or ").join(f"{x.name} = {text_of(v)}" for v in roots)
        line(label, tex, txt, main)
        apx = [(v, _approx(sp, v, lang)) for v in roots]
        if main and any(a for _, a in apx) and any(not v.is_Rational for v in roots):
            line(L("approx"), ",\\quad ".join(f"{x.name} \\approx {a.replace(',', '{,}')}" for _, a in apx if a),
                 " ; ".join(f"{x.name} ≈ {a}" for _, a in apx if a))  # fmt: skip

    if real:
        many(L("solutions") if len(real) > 1 else L("solution"), real[:8], True)
    else:
        line(L("solutions"), "\\varnothing", L("none"), True)
    if other:
        many(L("complex"), other[:8], False)
    return L("solve"), (L("chk_sol") if r.get("checked") and (real or other) else ""), ""


def _set_text(sp, s, lang: str = "fr") -> str:
    """A solution set in plain words: intervals in the reader's notation, a family « x = π/3 + 2kπ »."""
    fr = lang == "fr"
    if s == sp.S.Reals:
        return "ℝ"
    if s == sp.S.EmptySet:
        return "∅"
    if isinstance(s, sp.Union):
        return " ∪ ".join(_set_text(sp, a, lang) for a in s.args)
    if isinstance(s, sp.Interval):
        lo_open = s.left_open or s.start == -sp.oo
        hi_open = s.right_open or s.end == sp.oo
        a, b = text_of(s.start), text_of(s.end)
        if fr:
            return f"{']' if lo_open else '['}{a} ; {b}{'[' if hi_open else ']'}"
        return f"{'(' if lo_open else '['}{a}, {b}{')' if hi_open else ']'}"
    if isinstance(s, sp.FiniteSet):
        return "{" + (" ; " if fr else ", ").join(text_of(v) for v in s) + "}"
    if isinstance(s, sp.ImageSet) and s.base_sets == (sp.S.Integers,):
        k = sp.Symbol("k")
        return "{" + text_of(s.lamda.expr.subs(s.lamda.variables[0], k)) + (", k entier}" if fr else ", k an integer}")
    return text_of(s)


def summary(w: dict, lang: str = "fr") -> str:
    """The results for the model, one line."""
    sep = " : " if lang != "en" else ": "
    parts = [f"{r['label']}{sep}{r['value']}" for r in w.get("rows", [])]
    tail = f" {w['check']}" if w.get("check") else ""
    return " ; ".join(parts) + "." + tail


# ------------------------------------------------------------------ the deadline


def run(got: dict, lang: str = "fr", timeout: float = TIMEOUT_S) -> dict | None:
    """``card(got, lang)`` computed in a child process with a deadline, or None (too long, no closed form, error).
    The child receives the parsed ask as JSON on its standard input: no shell, no user text on a command line."""
    payload = json.dumps({"got": {k: v for k, v in got.items() if not k.startswith("_")}, "lang": lang})
    root = str(Path(__file__).resolve().parents[2])  # where the ``birds`` package lives, whatever the parent's path
    code = f"import sys; sys.path.insert(0, {root!r}); from birds.harness import algebra; algebra._child()"
    try:
        p = subprocess.run([sys.executable, "-I", "-c", code], input=payload, capture_output=True, text=True,
                           timeout=timeout, check=False, env={"PATH": os.environ.get("PATH", "")})  # fmt: skip
    except (subprocess.TimeoutExpired, OSError):
        return None
    if p.returncode != 0:
        return None
    try:
        out = json.loads(p.stdout)
    except ValueError:
        return None
    return out if isinstance(out, dict) and out.get("lines") else None


def _child() -> None:
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))  # a runaway expansion stops at 1 GB
    except (ImportError, ValueError, OSError):
        pass
    req = json.loads(sys.stdin.read())
    try:
        out = card(req["got"], req.get("lang", "fr"))
    except Exception:  # noqa: BLE001 - any failure of the maths is « no card », never a traceback to the user
        sys.exit(3)
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
