"""Deterministic reading of the user's own words for the scientific grapher (plot_function, tools/opendata/plot.py).

A hint for the model router and its fallback, never the decider when the router answered (birds/harness/router.py).
It says yes only when the words ask to DRAW (« trace », « courbe », « plot », « graph »…) AND hold a formula the
whitelisted parser reads (birds/harness/plotmath.py): « trace sin(x) et cos(x) entre -2π et 2π », « courbe de
x² - 4x + 3, où s'annule-t-elle ? », « trace la cardioïde r = 1 + cos θ », « plot e^-x² ». Silent on figures to chart
(« graphique des ventes : janvier 120 »: make_chart), on « fonction » in its other senses (« fonction de la
mitochondrie »), on code or how-tos (« écris une fonction Python qui trace sin(x) »). Pure, no I/O.
"""

from __future__ import annotations

import math
import re

from birds.harness import plotmath as P
from birds.harness.intents import Intent

_CUE = re.compile(
    r"\b(?:trac(?:e|er|ez|es|é|ée|és|ées)|retrace\w*|dessine\w*|repr[ée]sente\w*|repr[ée]sentation\s+graphique|"
    r"courbes?|graphes?|graphiques?|plot\w*|graph(?:s|ing)?|draw\w*|sketch\w*|visuali[sz]e\w*)\b",
    re.I,
)
# code, a spreadsheet, a how-to, a piece of writing: the formula is content there, never a card
_NOT = re.compile(
    r"\b(?:python|javascript|js|matlab|matplotlib|numpy|latex|tikz|excel|tableur|sheets?|geogebra|desmos|code|"
    r"script|programme\w*|program|algorithme|fonction\s+(?:python|javascript|js)|function\s+in|"
    r"comment|how\s+(?:do|to|can)|pourquoi|why|explique\w*|explain\w*|d[ée]montre\w*|prove|r[ée]dige\w*|"
    r"[ée]cri(?:s|re|vez)|write|traduis\w*|translat\w*|r[ée]sume\w*|summari[sz]e\w*|exercices?|cours\s+sur)\b",
    re.I,
)
_B = r"[-−+]?\s*(?:\d+(?:[.,]\d+)?\s*(?:π|pi)?|(?:π|pi))(?:\s*/\s*\d+)?"
_RANGES = (
    re.compile(rf"(?:\bpour\s+[xtθ]\s+)?\b(?:entre|between)\s+(?P<a>{_B})\s+(?:et|and)\s+(?P<b>{_B})", re.I),
    re.compile(
        rf"(?:\bpour\s+[xtθ]\s+|\bfor\s+[xtθ]\s+)?(?:\ballant\s+)?\b(?:de|from|du)\s+(?P<a>{_B})\s+"
        rf"(?:à|a|au|to|jusqu'à)\s+(?P<b>{_B})",
        re.I,
    ),  # fmt: skip
    re.compile(
        rf"(?:\b(?:sur|on|over|dans|in)\s*|[xtθ]\s*∈\s*|∈\s*)[\[\]]\s*(?P<a>{_B})\s*[;,]\s*(?P<b>{_B})\s*[\]\[]", re.I
    ),  # fmt: skip
    re.compile(rf"\b(?:sur|on|over)\s+(?P<a>{_B})\s*(?:\.\.|…)\s*(?P<b>{_B})", re.I),
)
_AT = (
    re.compile(
        rf"\b(?:valeur|value|image)\s+(?:de\s+\w+\s+)?(?:en|at|pour|for|of|à)\s+(?:[xtθ]\s*=\s*)?(?P<v>{_B})", re.I
    ),  # fmt: skip
    re.compile(rf"\b(?:en|at|pour|for)\s+[xtθ]\s*=\s*(?P<v>{_B})", re.I),
    re.compile(rf"\b[fgh]\s*\(\s*(?P<v>{_B})\s*\)", re.I),
)
_DERIV = re.compile(r"\bd[ée]riv[ée]e?s?\b|\bderivatives?\b|\bf\s*['′]\s*\(", re.I)
_LOGLOG = re.compile(r"\blog[- ]?log\b|\b(?:deux|both|two)\s+axes\s+(?:en\s+)?log", re.I)
_LOGX = re.compile(r"\baxe\s+des\s+(?:x|abscisses)\s+(?:en\s+)?log\w*|\blog(?:arithmic)?\s+x[- ]axis|"
                   r"\bx\s+(?:axis\s+)?(?:en\s+|on\s+a\s+)?log\w*\s*(?:scale|[ée]chelle)?\b|\bsemi[- ]?log\s*x\b", re.I)  # fmt: skip
_LOGY = re.compile(r"[ée]chelle\s+(?:semi[- ])?log\w*|\blog(?:arithmic)?\s+scale|\bsemi[- ]?log\w*|"
                   r"\baxe\s+des\s+(?:y|ordonn[ée]es)\s+(?:en\s+)?log\w*|\blog(?:arithmic)?\s+y[- ]axis|"
                   r"\ben\s+log\b|\bon\s+a\s+log\b", re.I)  # fmt: skip

# the words a formula may hold (functions, constants, variables); any other word ends it
_MATH_WORDS = {*P.FUNCS, "arcsin", "arccos", "arctan", "pi", "π", "e", "x", "t", "θ", "theta", "tau", "τ", "√", "∛"}
_WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿθπτ√∛]+(?:['’-][A-Za-zÀ-ÖØ-öø-ÿ]+)*")
_NAMED_OK = re.compile(r"\s*(?:\(\s*(?:[xtθ]|theta)\s*\))?\s*=")


def _strip_known(text: str) -> tuple[str, dict]:
    """The text without its range, point and option words; the options read from them."""
    out: dict = {}
    t = text
    for rx in _RANGES:
        m = rx.search(t)
        if m:
            try:
                a, b = P.read_number(m.group("a")), P.read_number(m.group("b"))
            except P.PlotError:
                continue
            if a != b:
                out["range"] = f"{_compact(m.group('a'))}:{_compact(m.group('b'))}"
                t = t[: m.start()] + " § " + t[m.end() :]
                break
    for rx in _AT:
        m = rx.search(t)
        if m:
            try:
                P.read_number(m.group("v"))
            except P.PlotError:
                continue
            out["at"] = _compact(m.group("v"))
            t = t[: m.start()] + " § " + t[m.end() :]
            break
    if _DERIV.search(t):
        out["derivative"] = "yes"
    if _LOGLOG.search(t):
        out["scale"] = "loglog"
    elif _LOGX.search(t):
        out["scale"] = "logx"
    elif _LOGY.search(t):
        out["scale"] = "logy"
    return t, out


def _compact(s: str) -> str:
    return re.sub(r"\s+", "", P.normalise(s))


def spans(text: str) -> list[str]:
    """The pieces of ``text`` made only of formula words, numbers and operators (« sin(x) », « r = 1 + cos θ »)."""
    t = P.normalise(text)
    pieces: list[str] = []
    cur, last = [], 0
    for m in _WORD.finditer(t):
        w = m.group(0)
        low = w.lower() if not any(c in w for c in "θπτ√∛") else w
        keep = low in _MATH_WORDS or (low in ("y", "r", "f", "g", "h") and _NAMED_OK.match(t, m.end()))
        if keep:
            continue
        cur.append(t[last : m.start()])
        pieces.append("".join(cur))
        cur, last = [], m.end()
    cur.append(t[last:])
    pieces.append("".join(cur))
    out = []
    for p in pieces:
        for q in p.split("§"):
            q = q.strip(" ,.;:?!'\"«»“”")
            q = re.sub(r"^=\s*", "", q)
            if q:
                out.append(q)
    return out


def _formula(piece: str) -> bool:
    """A piece worth drawing: a variable with an operator, a function, or a « y = »; never a lone number or « x »."""
    if not re.search(r"[xtθ]|theta", piece):
        return False
    return bool(re.search(r"[-+*/^()²³√|=]|\d|\b(?:" + "|".join(P.FUNCS) + r")\b", piece))


def curves_in(text: str, lang: str = "fr") -> tuple[list[str], dict]:
    """(formulas the parser reads in these words, options), without asking whether a graph is wanted."""
    t, opts = _strip_known(text or "")
    found: list[str] = []
    pend = ""
    for piece in spans(t):
        if not _formula(piece):
            continue
        if re.match(r"x\s*(?:\(\s*t\s*\))?\s*=", piece) and not re.search(r"\by\s*(?:\(\s*t\s*\))?\s*=", piece):
            pend = piece  # « x = cos t » then « y = sin t » (split by « et »): one parametric curve
            continue
        if pend and re.match(r"y\s*(?:\(\s*t\s*\))?\s*=", piece):
            piece, pend = f"{pend}, {piece}", ""
        try:
            P.read_curves(piece, lang)
        except P.PlotError:
            continue
        found.append(re.sub(r"\|([^|]+)\|", r"abs(\1)", piece))
    return found, opts


def plot(text: str, lang: str = "fr") -> Intent | None:
    """The plot_function call these words ask for, or None."""
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 300 or not _CUE.search(t) or _NOT.search(t):
        return None
    found, opts = curves_in(t, lang)
    if not found:
        return None
    expr = " ; ".join(found)
    if len(expr) > 80:
        return None
    args = {"expr": expr, **opts}
    try:
        from birds.harness.tools.opendata.plot import read_args

        curves, rng, *_ = read_args(args, lang)
    except (P.PlotError, ValueError):
        return None
    if len({c.kind for c in curves}) > 1:
        return None
    if rng is not None and curves[0].kind == "cartesian" and opts.get("scale") in ("logx", "loglog") and rng[0] <= 0:
        args.pop("scale")
    return Intent("plot_function", args, keep_web=False)


def numbers_in(text: str) -> set[float]:
    """Every bound-like number the user wrote (« -2π », « 2pi », « 0,5 », « 10 »), as values."""
    out: set[float] = set()
    for m in re.finditer(_B, P.normalise(text or ""), re.I):
        try:
            out.add(round(P.read_number(m.group(0)), 9))
            out.add(round(abs(P.read_number(m.group(0))), 9))
        except P.PlotError:
            continue
    return out


DEFAULT_BOUNDS = {0.0, round(math.pi, 9), round(2 * math.pi, 9), round(4 * math.pi, 9), 10.0, 1.0, 0.01, 100.0}
