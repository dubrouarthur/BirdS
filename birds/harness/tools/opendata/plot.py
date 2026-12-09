"""plot_function: the scientific grapher. Curves y = f(x), parametric (x(t), y(t)) and polar r(θ), linear or logarithmic
axes, remarkable points and the derivative on request: every figure is computed here (birds/harness/plotmath.py:
a whitelisted parser, never ``eval``), the browser only draws the points it is sent (birds/web/static/plot.js).

No network, no key: the tool lives with the open-data tools because it shares their plumbing (catalogue entry, router
grounding and veto in ``opendata_route.py``, a card under the answer with its source and licence shown).
The result text gives the model the exact values to quote; the card carries the sampled curves (``ctx.step_info``).
"""

from __future__ import annotations

import math

from birds.harness import plotmath as P
from birds.harness.guard import ToolError

from . import http

MAX_CURVES = 4
SOURCE = {
    "fr": {"label": "Calcul de Bird sur votre expression", "license": "Libre réutilisation (vos formules)"},
    "en": {"label": "Computed by Bird from your expression", "license": "Free to reuse (your formulas)"},
}
_KIND_WORDS = {
    "fr": {"root": "racine", "max": "maximum local", "min": "minimum local", "cross": "intersection",
           "yint": "ordonnée à l'origine", "at": "valeur"},
    "en": {"root": "root", "max": "local maximum", "min": "local minimum", "cross": "intersection",
           "yint": "y-intercept", "at": "value"},
}  # fmt: skip


def _scale(args: dict) -> tuple[str, str]:
    s = str(args.get("scale") or "linear").strip().lower().replace("-", "").replace(" ", "")
    s = {"log": "logy", "semilog": "logy", "semilogy": "logy", "semilogx": "logx", "logxy": "loglog"}.get(s, s)
    if s not in P.SCALES:
        s = "linear"
    return ("logx" if s in ("logx", "loglog") else "linear", "logy" if s in ("logy", "loglog") else "linear")


def _yes(v) -> bool:
    return v is True or str(v or "").strip().lower() in ("yes", "oui", "true", "1")


def read_args(args: dict, lang: str = "fr"):
    """(curves, range, xscale, yscale, derivative, at) from the call's arguments; PlotError when unusable."""
    curves = P.read_curves(str(args.get("expr") or ""), lang, MAX_CURVES)
    rng = P.read_range(str(args.get("range") or "")) if args.get("range") else None
    xscale, yscale = _scale(args)
    at = None
    if args.get("at") not in (None, ""):
        at = P.read_number(str(args["at"]).split("=")[-1])
    derivative = _yes(args.get("derivative")) and all(c.kind == "cartesian" for c in curves)
    if derivative and len(curves) > 3:
        raise P.PlotError("the derivative is drawn for 3 functions at most")
    return curves, rng, xscale, yscale, derivative, at


def _txt(v: float, lang: str) -> str:
    return P.num_text(P.round_sig(v, 10) if math.isfinite(v) else v, lang, 5)


def _pair(x: float, y: float, lang: str) -> str:
    return f"({_txt(x, lang)} ; {_txt(y, lang)})" if lang == "fr" else f"({_txt(x, lang)}, {_txt(y, lang)})"


def plot_function(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    try:
        curves, rng, xscale, yscale, derivative, at = read_args(args or {}, lang)
        got = P.compute(curves, rng, xscale=xscale, yscale=yscale, derivative=derivative, at=at)
    except P.PlotError as e:
        raise ToolError(
            f"this expression cannot be drawn ({e}). Say so in one sentence and ask for it written like "
            "sin(x), x^2 - 4x + 3 or r = 1 + cos θ; never draw or describe a curve yourself"
        ) from None
    kind = got["kind"]
    a, b = got["range"]
    var = {"cartesian": "x", "parametric": "t", "polar": "θ"}[kind]
    points = []
    for p in got["points"]:
        if p["kind"] == "more_roots":
            points.append(p)
            continue
        q = dict(p)
        q["xt"], q["yt"] = _txt(p["x"], lang), _txt(p["y"], lang)
        if "t" in p:
            q["tt"] = _txt(p["t"], lang)
        points.append(q)
    for c, drawn in zip(curves, got["curves"], strict=False):  # the functions come first, their derivatives after
        # the formula as it was read: the card's grapher (static/plot-eval.js, the same grammar) re-samples it when
        # the reader zooms or pans, after checking that it gives the values sent here
        drawn["src"] = c.source
    rng_text = f"[{_txt(a, lang)} ; {_txt(b, lang)}]" if lang == "fr" else f"[{_txt(a, lang)}, {_txt(b, lang)}]"
    widget = {
        "type": "plot", "v": 1, "kind": kind, "var": var, "xscale": got["xscale"], "yscale": got["yscale"],
        "view": got["view"], "curves": got["curves"], "points": points, "range": [a, b], "range_text": rng_text,
        "derivative": derivative, "source": SOURCE[lang], "asks": _asks(curves, kind, a, b, derivative, xscale,
                                                                          yscale, lang, _positive(got)),
    }  # fmt: skip
    ctx.step_info = {"widget": widget, "curves": len(got["curves"]), "points": len(points), "kind": kind}
    return _result(widget, lang)


def _body(label: str) -> str:
    return label[4:] if label.startswith(("y = ", "r = ")) else label


def _positive(got: dict) -> bool:
    """Every drawn value of every function is above 0: a log y axis shows them all."""
    vals = [v for c in got["curves"] if c["role"] == "f" for v in c.get("y") or [] if v is not None]
    return bool(vals) and min(vals) > 0


def _asks(curves, kind, a, b, derivative, xscale, yscale, lang, positive=False) -> list[str]:
    """2 or 3 next steps the card offers, each a whole request the harness reads like a typed one."""
    fr = lang == "fr"
    exprs = (" et " if fr else " and ").join(c.label if kind != "cartesian" else _body(c.label) for c in curves)
    lo, hi = _txt(a, lang), _txt(b, lang)
    base = f"trace {exprs}" if fr else f"plot {exprs}"

    def between(x: str, y: str) -> str:
        return f" entre {x} et {y}" if fr else f" from {x} to {y}"

    out = []
    if kind == "cartesian" and not derivative and len(curves) <= 3:
        out.append(base + between(lo, hi) + (" avec la dérivée" if fr else " with its derivative"))
    if kind == "cartesian":
        out.append(base + between(_txt(a * 2 if a < 0 else a, lang), _txt(b * 2, lang)))
        if positive and xscale == "linear" and yscale == "linear":
            out.append(base + between(lo, hi) + (" en échelle logarithmique" if fr else " on a log scale"))
        if len(out) < 3 and a < 1 < b:  # the value at a point, computed like the rest
            out.append(base + between(lo, hi) + (" et la valeur en x = 1" if fr else " and the value at x = 1"))
    else:
        var = "θ" if kind == "polar" else "t"
        end = _txt(4 * math.pi if b <= 2 * math.pi + 1e-9 else 2 * b, lang)
        out.append(base + (f" pour {var} entre 0 et {end}" if fr else f" for {var} from 0 to {end}"))
        out.append(base + (f" avec le point en {var} = π/2" if fr else f" with the point at {var} = π/2"))
    return out[:3]


def _result(w: dict, lang: str) -> str:
    fr = lang == "fr"
    words = _KIND_WORDS[lang]
    labels = [c["label"] for c in w["curves"]]
    facts = []
    for p in w["points"]:
        name = labels[p["curve"]]
        if p["kind"] == "more_roots":
            facts.append(f"{name} : {p['n']} racines en tout sur l'intervalle" if fr else
                         f"{name}: {p['n']} roots in all on the interval")  # fmt: skip
        elif p["kind"] == "root":
            facts.append(
                f"{words['root']} de {name} : x = {p['xt']}" if fr else f"{words['root']} of {name}: x = {p['xt']}"
            )
        elif p["kind"] == "cross":
            other = labels[p["with"]]
            facts.append(f"{words['cross']} de {name} et {other} : {_pair(p['x'], p['y'], lang)}" if fr else
                         f"{words['cross']} of {name} and {other}: {_pair(p['x'], p['y'], lang)}")  # fmt: skip
        elif p["kind"] == "at" and "tt" in p:
            facts.append(f"{name} en {w['var']} = {p['tt']} : point {_pair(p['x'], p['y'], lang)}" if fr else
                         f"{name} at {w['var']} = {p['tt']}: point {_pair(p['x'], p['y'], lang)}")  # fmt: skip
        else:
            facts.append(f"{words[p['kind']]} de {name} : {_pair(p['x'], p['y'], lang)}" if fr else
                         f"{words[p['kind']]} of {name}: {_pair(p['x'], p['y'], lang)}")  # fmt: skip
    scale = {("log", "log"): " (axes logarithmiques)", ("log", "linear"): " (axe des x logarithmique)",
             ("linear", "log"): " (axe des y logarithmique)"}.get((w["xscale"], w["yscale"]), "")  # fmt: skip
    if not fr:
        scale = {" (axes logarithmiques)": " (log-log axes)", " (axe des x logarithmique)": " (log x axis)",
                 " (axe des y logarithmique)": " (log y axis)"}.get(scale, "")  # fmt: skip
    var = w["var"]
    if fr:
        out = (f"Graphique scientifique affiché à l'utilisateur (ne cite pas cette note). Courbes : {' ; '.join(labels)}, "
               f"pour {var} dans {w['range_text']}{scale}. ")  # fmt: skip
        out += ("Points calculés par Bird : " + " ; ".join(facts) + ". ") if facts else ""
        out += (
            "Donne ces valeurs exactes en 1 à 3 phrases (log désigne le logarithme décimal, ln le népérien), "
            "sans redessiner le graphique, sans tableau de valeurs ni code ; n'invente aucun autre point."
        )
    else:
        out = (
            f"Scientific graph shown to the user (do not quote this note). Curves: {'; '.join(labels)}, "
            f"for {var} in {w['range_text']}{scale}. "
        )
        out += ("Points computed by Bird: " + "; ".join(facts) + ". ") if facts else ""
        out += (
            "Give these exact values in 1 to 3 sentences (log is base 10, ln is natural), without redrawing the "
            "graph, a table of values or code; invent no other point."
        )
    return out
