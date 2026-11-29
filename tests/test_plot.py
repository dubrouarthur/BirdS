"""The scientific grapher (plot_function): the whitelisted parser (never eval), the sampling and its cuts, the
remarkable points computed by the harness, the tool's card and text, the parser of the user's words, the router's
grounding and vetoes, and the whole turn on a scripted model (no network)."""

from __future__ import annotations

import json
import math
import sys
import tempfile
from pathlib import Path

import pytest

from birds.harness import catalog, opendata_route, plot_intents
from birds.harness import plotmath as P
from birds.harness import router as R
from birds.harness.guard import ToolError
from birds.harness.tools.opendata.plot import plot_function

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_plot as B  # noqa: E402


class Ctx:
    def __init__(self, lang="fr", request=""):
        self.lang, self.request, self.step_info, self.sources, self.charts = lang, request, None, [], []


def pts(got, kind, curve=0):
    return [p for p in got["points"] if p["kind"] == kind and p["curve"] == curve]


# ---------------------------------------------------------------- the parser: a whitelist, never eval


@pytest.mark.parametrize(
    "bad",
    ["__import__('os').system('ls')", "x.__class__", "open('f')", "exec(x)", "lambda: 1", "x; import os", "a + b",
     "x" * 200, "(" * 30 + "x" + ")" * 30, "x!", "x[0]", "{x}", "x if x else 1", "2 ** 3 ** 4 @ 1", "sin()"],
)  # fmt: skip
def test_anything_outside_the_grammar_is_refused(bad):
    with pytest.raises(P.PlotError):
        P.read_curves(bad)


def test_huge_powers_and_domain_errors_are_nan_never_an_exception():
    assert math.isnan(P.evaluate(P.parse("10^10^10"), {}))
    assert math.isnan(P.evaluate(P.parse("ln(x)"), {"x": -1.0}))
    assert math.isnan(P.evaluate(P.parse("1/x"), {"x": 0.0}))
    assert P.evaluate(P.parse("(-8)^(1/3)"), {}) == pytest.approx(-2.0)  # an odd root of a negative number
    with pytest.raises(P.PlotError):
        P.parse("1" + "0" * 12)  # numbers up to 1e9


@pytest.mark.parametrize(
    "text, label",
    [("x² - 4x + 3", "y = x² − 4x + 3"), ("e^-x²", "y = e^(−x²)"), ("y=0,5x+1", "y = 0,5x + 1"),
     ("|x-1|", "y = |x − 1|"), ("sqrt(x)", "y = √x"), ("2sin(x)cos(x)", "y = 2 sin(x)·cos(x)"),
     ("f(x) = x^3 - 3x", "y = x³ − 3x"), ("r = 1 + cos θ", "r = 1 + cos θ"), ("1 + cos(theta)", "r = 1 + cos θ"),
     ("(cos t, sin 2t)", "x = cos t, y = sin(2t)"), ("x = cos(3t), y = sin(2t)", "x = cos(3t), y = sin(2t)"),
     ("x ↦ x² - 1", "y = x² − 1")],
)  # fmt: skip
def test_curves_are_read_and_written_in_readable_notation(text, label):
    assert [c.label for c in P.read_curves(text)] == [label]


def test_several_curves_and_their_kinds():
    assert [c.kind for c in P.read_curves("sin(x) ; cos(x)")] == ["cartesian", "cartesian"]
    assert [c.kind for c in P.read_curves("x = cos t et y = sin t")] == ["parametric"]
    assert [c.kind for c in P.read_curves("r = cos(3θ)")] == ["polar"]
    with pytest.raises(P.PlotError):
        P.read_curves("x^1 ; x^2 ; x^3 ; x^4 ; x^5")  # four at most


@pytest.mark.parametrize(
    "text, lo, hi",
    [("-2π:2π", -2 * math.pi, 2 * math.pi), ("[-π ; π]", -math.pi, math.pi), ("0 à 10", 0, 10), ("-5..5", -5, 5),
     ("entre -1 et 1", -1, 1), ("from 0 to 2pi", 0, 2 * math.pi), ("0,1:100", 0.1, 100)],
)  # fmt: skip
def test_ranges(text, lo, hi):
    assert P.read_range(text) == pytest.approx((lo, hi))


def test_pi_multiples_are_named():
    assert P.num_text(math.pi / 2) == "π/2"
    assert P.num_text(-3 * math.pi / 4) == "−3π/4"
    assert P.num_text(2 * math.pi) == "2π"
    assert P.num_text(0.5) == "0,5" and P.num_text(0.5, "en") == "0.5"


# ---------------------------------------------------------------- what the harness computes


def test_roots_and_minimum_of_a_parabola():
    got = P.compute(P.read_curves("x² - 4x + 3"))
    assert [p["x"] for p in pts(got, "root")] == pytest.approx([1, 3])
    (m,) = pts(got, "min")
    assert (m["x"], m["y"]) == pytest.approx((2, -1))
    assert got["range"][0] < 1 and got["range"][1] > 3 and got["range"][1] - got["range"][0] < 16  # zoomed on them


def test_sine_and_cosine_cross_at_odd_multiples_of_quarter_pi():
    got = P.compute(P.read_curves("sin(x) ; cos(x)"), P.read_range("-2π:2π"))
    cross = sorted(p["x"] for p in got["points"] if p["kind"] == "cross")
    assert cross == pytest.approx([-7 * math.pi / 4, -3 * math.pi / 4, math.pi / 4, 5 * math.pi / 4])
    assert [p["x"] for p in pts(got, "root")] == pytest.approx([-2 * math.pi, -math.pi, 0, math.pi, 2 * math.pi])


def test_an_asymptote_is_cut_and_never_counted_as_a_root():
    got = P.compute(P.read_curves("tan(x)"), P.read_range("-π:π"))
    assert len(got["curves"][0]["cuts"]) >= 2  # at -π/2 and π/2
    assert [p["x"] for p in pts(got, "root")] == pytest.approx([-math.pi, 0, math.pi])
    inv = P.compute(P.read_curves("1/x"))
    assert not pts(inv, "root") and inv["curves"][0]["cuts"]


def test_a_tiny_value_on_a_bound_is_not_a_root():
    got = P.compute(P.read_curves("e^-x²"), P.read_range("-10:10"))
    assert not pts(got, "root")
    assert [(p["x"], p["y"]) for p in pts(got, "max")] == [pytest.approx((0, 1))]


def test_the_derivative_is_drawn_from_the_same_function():
    got = P.compute(P.read_curves("x^2"), P.read_range("-2:2"), derivative=True)
    d = got["curves"][1]
    assert d["role"] == "derivative" and d["label"] == "(x²)′"
    xs = [-2 + 4 * i / (got["view"]["n"] - 1) for i in range(got["view"]["n"])]
    assert all(abs(y - 2 * x) < 1e-3 for x, y in zip(xs, d["y"], strict=True))


def test_log_axes_and_the_value_at_a_point():
    got = P.compute(P.read_curves("x^3"), P.read_range("0.1:100"), xscale="logx", yscale="logy")
    assert got["xscale"] == got["yscale"] == "log"
    assert got["view"]["y"][0] > 0
    at = P.compute(P.read_curves("3x^2 + 2x - 1"), at=2.0)
    assert [p["y"] for p in pts(at, "at")] == pytest.approx([15])
    with pytest.raises(P.PlotError):
        P.compute(P.read_curves("x"), (-1, 1), xscale="logx")


def test_polar_and_parametric_curves_keep_equal_units():
    got = P.compute(P.read_curves("r = 1 + cos θ"))
    assert got["kind"] == "polar" and got["view"]["equal"]
    xs = [p[0] for p in got["curves"][0]["xy"] if p]
    assert max(xs) == pytest.approx(2, abs=1e-3) and min(xs) == pytest.approx(-0.25, abs=0.01)
    par = P.compute(P.read_curves("(cos t, sin t)"))
    assert all(abs(math.hypot(*p) - 1) < 1e-3 for p in par["curves"][0]["xy"] if p)


def test_the_payload_stays_under_the_card_cap():
    from birds.web.widgets import MAX_PLOT_BYTES

    for expr in ("sin x ; cos x ; tan x", "x^3 - 3x ; 1/x ; exp(x)"):
        ctx = Ctx()
        plot_function({"expr": expr, "derivative": "yes"}, ctx)
        assert len(json.dumps(ctx.step_info["widget"], ensure_ascii=False)) < MAX_PLOT_BYTES


# ---------------------------------------------------------------- the tool


def test_the_tool_gives_exact_values_and_a_sourced_card_with_next_asks():
    ctx = Ctx(request="courbe de x² - 4x + 3, où s'annule-t-elle ?")
    out = plot_function({"expr": "x^2 - 4x + 3"}, ctx)
    assert "racine de y = x² − 4x + 3 : x = 1" in out and "x = 3" in out and "(2 ; −1)" in out
    assert "n'invente aucun autre point" in out
    w = ctx.step_info["widget"]
    assert w["type"] == "plot" and w["source"]["label"] and w["source"]["license"]
    assert 2 <= len(w["asks"]) <= 3 and all(plot_intents.plot(a) for a in w["asks"])  # each ask draws again


def test_english_and_a_bad_formula():
    ctx = Ctx("en")
    out = plot_function({"expr": "sin(x)", "range": "0:2pi"}, ctx)
    assert out.startswith("Scientific graph shown") and "root of y = sin x: x = π" in out
    assert all(plot_intents.plot(a, "en") for a in ctx.step_info["widget"]["asks"])
    with pytest.raises(ToolError, match="cannot be drawn"):
        plot_function({"expr": "__import__('os')"}, Ctx())


# ---------------------------------------------------------------- the user's words: the fixed set


def test_the_parser_on_the_fixed_set():
    assert [q for q, a in B.PLOT_YES if not B.started((q, a))] == []
    assert [q for q in B.PLOT_NO if B.touched(q)] == []


# ---------------------------------------------------------------- the router: grounding and vetoes


def test_the_catalogue_entry_is_valid_and_grounded():
    m = catalog.BY_NAME["plot_function"]
    assert m.family == "plot" and m.kind == catalog.PREFILL and m.available
    assert "plot_function(" in catalog.text("fr") and "plot_function(" in catalog.text("en")
    for words, args in m.examples:
        clean, why = catalog.check_args("plot_function", args)
        assert clean is not None, why
        assert R.ground(R.Call("plot_function", clean), words, "") == "", words


def test_grounding_accepts_another_notation_and_refuses_a_made_up_formula():
    words = "trace sin(x) et cos(x) entre -2π et 2π"
    assert opendata_route.ground_plot({"expr": "sin(x);cos(x)", "range": "-2pi:2pi"}, words, "") == ""
    assert opendata_route.ground_plot({"expr": "x^2 - 4*x + 3"}, "courbe de x² − 4x + 3", "") == ""
    assert opendata_route.ground_plot({"expr": "tan(x)"}, words, "") == "formula not in the user's words"
    assert opendata_route.ground_plot({"expr": "sin(x)", "range": "-7:7"}, words, "") == "range not in the user's words"
    assert opendata_route.ground_plot({"expr": "sin(x)", "scale": "logy"}, words, "") == (
        "log scale not in the user's words")  # fmt: skip
    assert opendata_route.ground_plot({"expr": "sin(x)", "derivative": "yes"}, words, "") == (
        "derivative not in the user's words")  # fmt: skip
    # a follow-up reads the previous request (the user's own words, never the model's text)
    ctx = "demande : courbe de x² - 4x + 3"  # the previous request, as router.previous_summary gives it
    assert opendata_route.ground_plot({"expr": "x^2 - 4x + 3", "derivative": "yes"}, "et avec la dérivée ?", ctx) == ""
    call = R.Call("plot_function", {"expr": "x^2 - 4x + 3", "derivative": "yes"})
    assert R.veto_reason(call, "et avec la dérivée ?", context=ctx) == ""
    assert R.veto_reason(call, "et avec la dérivée ?") != ""  # no graph before: nothing to derive


@pytest.mark.parametrize("q", ["fonction de la mitochondrie", "écris une fonction Python qui trace sin(x)",
                               "comment tracer une courbe dans Excel ?", "résous x² - 4x + 3 = 0",
                               "graphique des ventes : janvier 120, février 135"])  # fmt: skip
def test_the_known_false_triggers_are_vetoed(q):
    assert R.veto_reason(R.Call("plot_function", {"expr": "x^2"}), q)


def test_a_formula_goes_to_the_grapher_not_to_the_data_chart():
    q = "trace sin(x) et cos(x) entre -2π et 2π"
    assert R.veto_reason(R.Call("make_chart", {}), q).startswith("a formula to plot")
    d = R.regex_decision(q)
    assert d.tools() == ["plot_function"]
    assert R.veto_reason(R.Call("make_chart", {}), "graphique des ventes : janvier 120, février 135, mars 160") == ""


def test_hybrid_keeps_the_parsers_graph_when_the_model_draws_a_data_chart():
    q = "courbe de x² - 4x + 3, où s'annule-t-elle ?"
    obj = {"modules": [{"tool": "make_chart", "args": {}}], "agent": "off", "needs_web": False}
    model, _, vetoed = R.validate(obj, q)
    assert vetoed and not model.modules
    d = R.merge(model, R.regex_decision(q))
    assert d.tools() == ["plot_function"]


# ---------------------------------------------------------------- a whole turn (scripted model, no network)


def test_a_turn_draws_the_card_and_the_model_gets_the_values():
    import httpx

    from birds.harness import Agent, Config
    from birds.harness.llm import FakeClient
    from birds.harness.template import TemplateTokenizer
    from birds.harness.tools import StaticBackend
    from birds.web.widgets import build_widgets

    cfg = Config(workspace=Path(tempfile.mkdtemp()), audit_file=None, geo_cache_dir=None)
    agent = Agent(FakeClient(["Elle s'annule en x = 1 et x = 3."] * 4), TemplateTokenizer(), cfg,
                  search=StaticBackend([]), http=httpx.Client())  # fmt: skip
    run = agent.run("courbe de x² - 4x + 3, où s'annule-t-elle ?", lang="fr")
    step = next(s for s in run.steps if s.tool == "plot_function")
    assert not step.error and step.result and "Graphique scientifique" in step.result
    from datetime import datetime

    cards = build_widgets(run.steps, "courbe", "fr", datetime.now(), b"k" * 32)
    assert [c["type"] for c in cards] == ["plot"]


def test_the_demo_writes_its_sentence_from_the_card():
    from birds.web import opendata_demo

    ctx = Ctx()
    plot_function({"expr": "x^2 - 4x + 3"}, ctx)
    text, titles = opendata_demo.answer("plot_function", [ctx.step_info["widget"]], [], {}, "fr")
    assert "x = 1, 3" in text and "(2 ; −1)" in text and titles == {}
