"""Scientific grapher family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``PLOT_YES``: (ask, arguments the plot_function call must carry): functions y = f(x), several at once, intervals,
  roots and extrema questions, parametric and polar curves, log scales, the derivative, a value at a point, FR and EN,
  and the asks the card itself offers (continuity);
- ``PLOT_NO``: the look-alikes: data to chart (make_chart), « fonction » in its other senses, code or a spreadsheet
  that draws, a how-to, an exercise to write, a route to trace;
- ``PLOT_ROUTER_YES``: clear asks the parser does not see (router-only).

``expr`` is compared as a set of curves by their values (« x^2 - 4x + 3 » = « x² − 4x + 3 »); ``range`` and ``at`` by
value; other arguments folded.
"""

from __future__ import annotations

import math

PLOT_YES = [
    # the owner's examples
    ("trace sin(x) et cos(x) entre -2π et 2π", {"expr": "sin(x) ; cos(x)", "range": "-2π:2π"}),
    ("courbe de x² - 4x + 3, où s'annule-t-elle ?", {"expr": "x^2 - 4x + 3"}),
    ("trace la cardioïde r = 1 + cos θ", {"expr": "r = 1 + cos θ"}),
    ("plot e^-x²", {"expr": "e^-x^2"}),
    # functions
    ("trace la courbe de f(x) = x³ - 3x", {"expr": "x^3 - 3x"}),
    ("dessine la courbe de 1/x entre -5 et 5", {"expr": "1/x", "range": "-5:5"}),
    ("trace tan(x) sur [-π ; π]", {"expr": "tan(x)", "range": "-π:π"}),
    ("graphe de sqrt(x) de 0 à 25", {"expr": "sqrt(x)", "range": "0:25"}),
    ("trace ln(x) et exp(x)", {"expr": "ln(x) ; exp(x)"}),
    ("représente graphiquement y = 2x + 1", {"expr": "2x + 1"}),
    ("trace la courbe de sin(x)/x", {"expr": "sin(x)/x"}),
    ("trace |x - 2| entre -5 et 5", {"expr": "abs(x - 2)", "range": "-5:5"}),
    ("trace la courbe de x² - 4x + 3 avec sa dérivée", {"expr": "x^2 - 4x + 3", "derivative": "yes"}),
    ("trace x^2 et 2x + 3, où se coupent-elles ?", {"expr": "x^2 ; 2x + 3"}),
    ("trace e^x en échelle logarithmique", {"expr": "e^x", "scale": "logy"}),
    ("trace x^3 en log-log de 0,1 à 100", {"expr": "x^3", "scale": "loglog", "range": "0.1:100"}),
    ("courbe de 3x² + 2x - 1 et valeur en x = 2", {"expr": "3x^2 + 2x - 1", "at": "2"}),
    ("trace la gaussienne exp(-x^2/2)", {"expr": "exp(-x^2/2)"}),
    ("trace cos(2x) pour x de 0 à 2π", {"expr": "cos(2x)", "range": "0:2π"}),
    # parametric and polar
    ("trace la courbe paramétrique x = cos(3t), y = sin(2t)", {"expr": "x = cos(3t), y = sin(2t)"}),
    ("trace le cercle (cos t, sin t)", {"expr": "(cos t, sin t)"}),
    ("trace la rosace r = cos(3θ)", {"expr": "r = cos(3θ)"}),
    ("trace la spirale r = θ entre 0 et 6π", {"expr": "r = θ", "range": "0:6π"}),
    # English
    ("plot sin(x) and cos(x) from -2pi to 2pi", {"expr": "sin(x) ; cos(x)", "range": "-2π:2π"}),
    ("graph y = x^2 - 4x + 3", {"expr": "x^2 - 4x + 3"}),
    ("draw the curve of 1/x", {"expr": "1/x"}),
    ("plot the cardioid r = 1 + cos(theta)", {"expr": "r = 1 + cos θ"}),
    ("plot x^2 with its derivative", {"expr": "x^2", "derivative": "yes"}),
    ("plot ln(x) on a log scale", {"expr": "ln(x)", "scale": "logy"}),
    # the card's own asks (continuity): each one draws the updated graph
    ("trace x² − 4x + 3 entre −1 et 5 avec la dérivée", {"expr": "x^2 - 4x + 3", "range": "-1:5", "derivative": "yes"}),
    ("trace sin x et cos x entre −4π et 4π", {"expr": "sin(x) ; cos(x)", "range": "-4π:4π"}),
    ("trace r = 1 + cos θ pour θ entre 0 et 4π", {"expr": "r = 1 + cos θ", "range": "0:4π"}),
    ("plot e^(−x²) from −10 to 20 with its derivative", {"expr": "e^-x^2", "range": "-10:20", "derivative": "yes"}),
]

PLOT_NO = [
    # data to chart: make_chart
    "graphique des ventes : janvier 120, février 135, mars 160",
    "fais une courbe de l'évolution du CA : 2022 1,2 M ; 2023 1,5 M",
    "trace un graphique de la population de Paris depuis 2012",
    "un camembert de la répartition des dépenses",
    # « fonction » in other senses
    "fonction de la mitochondrie",
    "quelle est la fonction du foie ?",
    "fiche de fonction d'un chef de projet",
    "à quoi sert la fonction RECHERCHEV ?",
    # code, a spreadsheet, an exercise or a how-to
    "écris une fonction Python qui trace sin(x)",
    "code matplotlib pour tracer x^2",
    "comment tracer une courbe dans Excel ?",
    "how do I plot sin(x) in matplotlib?",
    "explique la dérivée de x²",
    "rédige un exercice sur la fonction x² - 4x + 3",
    "write a LaTeX snippet that draws a parabola",
    # other senses of « trace » and « courbe »
    "trace l'itinéraire de Lyon à Grenoble",
    "la courbe d'apprentissage d'un nouvel outil",
    "dessine-moi un mouton",
    "trace la relation entre x et y dans l'étude",
    "courbe de croissance de mon bébé",
    "draw a diagram of the architecture",
    "plot twist du film",
    # a calculation, not a graph
    "calcule 3x + 2 = 11",
    "résous x² - 4x + 3 = 0",
]

# clear asks the parser misses: router-only (router_data family "plot_router"), never on the regex bench
PLOT_ROUTER_YES = [
    ("à quoi ressemble la fonction x ↦ x² - 1 ?", {"expr": "x^2 - 1"}),
    ("montre-moi sin(x) sur une période", {"expr": "sin(x)"}),
    ("what does e^-x² look like?", {"expr": "e^-x^2"}),
]


def _fold(v) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", str(v)).encode("ascii", "ignore").decode().lower()
    return " ".join(s.replace("'", " ").split())


def _fingerprints(expr: str) -> list[tuple] | None:
    from birds.harness import plotmath as P

    try:
        curves = P.read_curves(str(expr))
    except P.PlotError:
        return None
    out = []
    for c in curves:
        fns = [P.compile_fn(t, {"cartesian": "x", "parametric": "t", "polar": "θ"}[c.kind]) for t in c.trees]
        pts = (0.37, 1.13, 2.71, 0.05, 4.4)
        out.append((c.kind, tuple(round(f(v), 6) if math.isfinite(f(v)) else None for f in fns for v in pts)))
    return sorted(out, key=str)


def same_expr(got, want) -> bool:
    a, b = _fingerprints(got), _fingerprints(want)
    return a is not None and a == b


def _value(s) -> float | None:
    from birds.harness import plotmath as P

    try:
        return P.read_number(str(s))
    except P.PlotError:
        return None


def same_range(got, want) -> bool:
    from birds.harness import plotmath as P

    try:
        a, b = P.read_range(str(got)), P.read_range(str(want))
    except P.PlotError:
        return False
    return a is not None and b is not None and all(abs(x - y) < 1e-9 for x, y in zip(a, b, strict=True))


def args_match(got: dict, want: dict) -> bool:
    for k, v in want.items():
        if k not in got:
            return False
        if k == "expr":
            if not same_expr(got[k], v):
                return False
        elif k == "range":
            if not same_range(got[k], v):
                return False
        elif k == "at":
            a, b = _value(got[k]), _value(v)
            if a is None or b is None or abs(a - b) > 1e-9:
                return False
        elif _fold(got[k]) != _fold(v):
            return False
    return True


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def started(item) -> bool:
    """The grapher's parser starts the expected plot_function call (and only that one)."""
    from birds.harness import opendata_intents

    q, want = item
    found = opendata_intents.detect(q, False, _lang(q))
    return bool(found and found[0].args and found[0].tool == "plot_function" and args_match(found[0].args, want))


def touched(q: str) -> bool:
    """Any plot_function call started (a "no" must start none)."""
    from birds.harness import opendata_intents

    return any(i.tool == "plot_function" and i.args for i in opendata_intents.detect(q, False, _lang(q)))
