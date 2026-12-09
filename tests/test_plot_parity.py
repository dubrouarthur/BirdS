"""The grapher's grammar and numbers in the browser (static/plot-eval.js, plot-calc.js) against the harness
(birds/harness/plotmath.py): the same trees, the same refusals, the same values, the same readable notation, the same
remarkable points. Both sides run on one list of expressions; Node evaluates the JavaScript modules as they are served.
"""

from __future__ import annotations

import json
import math
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from birds.harness import plotmath as P

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "birds/web/static"
sys.path.insert(0, str(ROOT / "scripts"))
import bench_plot as B  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node not installed")

VALID = [
    "x", "2x", "x^2 - 4x + 3", "x² − 4x + 3", "x³ - 3x", "x⁴ - x²", "x⁵ + x⁻² + x¹⁰", "x⁻¹", "½x", "0,5x + 1", ".5x", "3.x",
    "sin(x)", "sin x", "sinx", "sin 2x", "sin 2x cos x", "3 sin x", "x cos x", "xsin(x)", "2sin(x)cos(x)", "sin^2(x) + cos^2(x)",
    "sin(x)/x", "tan(x)", "tg(x)", "asin(x)", "arcsin(x)", "acos(x/3)", "arccos(x)", "atan(x)", "arctan(2x)",
    "sinh(x)", "sh(x)", "cosh(x)", "ch x", "tanh(x)", "th(x)", "exp(x)", "e^x", "e^-x²", "e^(-x^2/2)", "exp(-x^2/2)",
    "ln(x)", "ln x", "log(x)", "lg(x)", "log10(x)", "log2(x)", "log10x", "log2 x", "sqrt(x)", "racine(x)", "rac(x+1)", "√x", "√(x+1)",
    "∛x", "cbrt(x)", "abs(x)", "|x|", "|x-1|", "|x| + |x - 2|", "floor(x)", "ceil(x)", "sign(x)", "sgn(x)", "floor(x/2)*2",
    "x^x", "x^(1/3)", "x^(2/3)", "(-8)^(1/3) + x", "x^-1", "x^-2", "2^x", "2^-x", "2^3^x", "-x^2", "(-x)^2", "--x", "+x", "-+-x",
    "1/x", "1/(x-1)", "1/(x^2-1)", "(x+1)(x-1)", "(x+1)/(x-1)", "x(x+1)", "2(x+1)", "(x)(x)", "2pi x", "2πx", "πx", "x/π", "tau x",
    "τ/x", "e x", "ex", "xe^x", "pi", "e", "3", "1 + 2*3 - 4/5", "2**x", "2×x", "x÷2", "x·x", "x⋅x", "x − 1", "x – 1",
    "1e9", "1e10x", "1.2.3", "1000000000", "0.001x", "x/1000", "x*1e3", "1 000", "SIN(X)", "Cos(x)", "x ↦ x² − 1", "x -> x^2", "x → 2x",
    "sin(cos(tan(x)))", "ln(ln(x))", "sqrt(1 - x^2)", "sqrt(x^2 - 1)", "exp(exp(x))", "exp(-exp(x))", "1/exp(1000x)",
    "atan(1/x)", "tanh(exp(x))", "atan(exp(1000x))", "x^1000", "0^x", "0^-x", "1^x", "x^0", "(x-x)^0", "(x^2)^0.5",
    "ln(x)/x", "x ln x", "x^2 sin(1/x)", "sin(x) + cos(2x) - tan(x/3)", "floor(sin(x)*3)", "sign(sin(x))", "cbrt(x^3 - x)",
    "((((x))))", "x^2^0.5", "10^x", "10^10^x", "1/(1/x)", "1/(x-x)", "sqrt(-1) * 0 + x", "(-1)^x", "(-2)^(x)", "(-8)^(-1/3) * x",
    "t", "t^2", "2t + 1", "θ", "1 + cos θ", "1 + cos(theta)", "2 sin(3θ)", "θ/2", "phi", "φ^2", "cos(t) + t",
]  # fmt: skip
INVALID = [
    "", "   ", "__import__('os').system('ls')", "x.__class__", "open('f')", "exec(x)", "lambda: 1", "a + b", "x" * 200,
    "(" * 30 + "x" + ")" * 30, "-" * 30 + "x", "x!", "3!", "x[0]", "{x}", "x if x else 1", "2 ** 3 ** 4 @ 1", "sin()", "sin",
    "sin cos x", "sin +", "sin * x", "(x", "x)", "|x", "x|", "2|x|", "x +", "+", "*x", "x * / 2", "x ^", "^x", "x,y", "1" + "0" * 12,
    "y", "foo(x)", "xy", "x = 2", "x # 2", "x $", "x & 1", "x % 2", "x'", "\"x\"", "sin^x(x)", "sin^(2)(x)", "x^^2",
    "x..2", "x²²" + "+x" * 60, "+".join(["x"] * 45), "sqrt", "√", "π π π (", "()", "(())", "||",
]  # fmt: skip
XS = [-1e6, -100.0, -10.0, -7.5, -math.pi, -2.0, -1.5, -1.0, -0.75, -0.5, -1e-3, -1e-9, 0.0, 1e-9, 1e-3, 0.25, 0.5, 0.9,
      1.0, 1.1, 1.5, 2.0, math.e, 3.0, math.pi, 4.25, 7.0, 10.0, 33.3, 100.0, 710.0, 1e6, 1e300]  # fmt: skip
NUMBERS = [0.0, -0.0, 1.0, -1.0, 0.5, -0.5, 0.125, 2.5, 1.0625, 0.15625, 0.03125, 12345.5, 12344.5, 123456.7, 0.1, 0.2, 1 / 3,
           -2 / 3, 1e-4, 9.9999e-5, 1e-5, 3.0517578125e-5, 1.23456789e-7, 1234.5678, 99999.5, 999999.5, 1e9, 1e15, 1e22,
           -1e22, 1.5e300, math.pi, -math.pi, 2 * math.pi, math.pi / 2, -3 * math.pi / 4, math.pi / 6, 7 * math.pi / 3,
           25 * math.pi, math.pi / 5, math.e, math.sqrt(2), 0.30000000000000004, 2.675, 1.005, 0.07071067811865475,
           100.0, 1000.0, 999.9999999999999, 0.0001234, 5e-324, math.inf, -math.inf, math.nan]  # fmt: skip
SPECS = [
    "sin(x) ; cos(x)", "sin(x), cos(x)", "sin(x) et cos(x)", "x^2 and 2x + 3", "y = x² − 4x + 3", "f(x) = x^3 - 3x", "g(x)=2x",
    "h(t) = t^2", "y(x) = |x|", "r = 1 + cos θ", "r(θ) = 2 sin(3θ)", "r = 2", "r = t", "1 + cos(theta)", "x = cos t, y = sin t",
    "x = cos t et y = sin t", "x(t) = cos(3t), y(t) = sin(2t)", "(cos t, sin t)", "(cos t, sin 2t)", "(t, t^2)", "(x+1, 2)",
    "(x+1)(x-1)", "t^2", "x = 2", "x = cos t", "θ + x", "x + t", "(cos t, sin x)", "r = x", "sin(x); r = 1", "1;2;3;4;5", ";",
    "sin(x) ; ; cos(x)", "atan(x), x/2", "x, y", "y = y", "πx = 1 et y = 2", "max(x, 2)", "f(x) = (x, 2)", "y = 2x ; y = x/2 ; y = -x",
]  # fmt: skip


def exprs() -> list[str]:
    out = list(VALID)
    for _, args in B.PLOT_YES:
        out.extend(p.strip() for p in re.split(r"[;]", str(args["expr"])) if p.strip())
    return list(dict.fromkeys(out))


def node(script: str, payload) -> object:
    head = "".join(f'import * as {name} from "{(STATIC / f).as_posix()}";\n' for name, f in
                   (("E", "plot-eval.js"), ("C", "plot-calc.js")) if (STATIC / f).exists() and f"{name}." in script)  # fmt: skip
    body = head + "let raw = ''; for await (const c of process.stdin) raw += c;\nconst IN = JSON.parse(raw);\n" + script
    r = subprocess.run(["node", "--input-type=module", "-e", body], input=json.dumps(payload), capture_output=True,
                       text=True, timeout=120, cwd=ROOT)  # fmt: skip
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout)


def why(e: Exception) -> str:
    """The reason without its quoted detail: « unexpected '|' » and « unexpected "|" » are the same refusal."""
    return re.sub(r"\s*['\"].*$", "", re.sub(r"\d+(\.\d+)?", "N", str(e)))


def same(a, b, rel=1e-11) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return a == b or abs(a - b) <= rel * max(abs(a), abs(b), 1e-300)


def num(v: float):
    return v if math.isfinite(v) else None


def test_the_same_tree_or_the_same_refusal():
    cases = exprs() + INVALID
    got = node(
        "console.log(JSON.stringify(IN.map((s) => { try { return { tree: E.parse(s) }; } "
        "catch (e) { if (!(e instanceof E.PlotError)) throw e; return { error: e.message, code: e.code }; } })));",
        cases,
    )
    for text, js in zip(cases, got, strict=True):
        try:
            tree = json.loads(json.dumps(P.parse(text)))
        except P.PlotError as e:
            assert "error" in js, (text, js)
            assert why(ValueError(js["error"])) == why(e), (text, js, str(e))
            assert js["code"], text
            continue
        assert js.get("tree") == tree, (text, js)
    for text in VALID:  # nothing of the list is refused by mistake, nothing of the other accepted
        P.parse(text)
    for text in INVALID:
        with pytest.raises(P.PlotError):
            P.read_curves(text)


def test_normalise_is_the_same_text():
    cases = exprs() + INVALID + SPECS + ["x²³", "x⁻¹²", "1,5 , 2,5", "a,b", "x↦x", " x  ↦  x ", "é", "x + 1"]
    got = node("console.log(JSON.stringify(IN.map((s) => E.normalise(s))));", cases)
    assert got == [P.normalise(s) for s in cases]


def test_the_same_values_at_every_point():
    cases = [s for s in exprs() if _parses(s)]
    xs = XS + [random.Random(7).uniform(-12, 12) for _ in range(40)]
    got = node(
        "console.log(JSON.stringify(IN.cases.map((s) => { const t = E.parse(s); const f = E.compileFn(t); "
        "return IN.xs.map((x) => { const v = f(x); return Number.isFinite(v) ? v : null; }); })));",
        {"cases": cases, "xs": xs},
    )
    n = 0
    for text, row in zip(cases, got, strict=True):
        f = P.compile_fn(P.parse(text), "x")
        for x, v in zip(xs, row, strict=True):
            want = num(f(x))
            # floor, ceil and sign of a value one ulp from a step may differ: no such point in the list
            assert same(v, want), (text, x, v, want)
            n += 1
    assert n > 9000


def _parses(s: str) -> bool:
    try:
        P.parse(s)
    except P.PlotError:
        return False
    return True


def test_numbers_are_written_the_same():
    rng = random.Random(3)
    nums = NUMBERS + [rng.uniform(-1, 1) * 10 ** rng.randint(-8, 12) for _ in range(400)]
    nums += [k / 2**j for k in range(1, 200, 7) for j in range(1, 14)]  # exact halves: Python rounds them to even
    payload = [None if math.isnan(v) else "inf" if v == math.inf else "-inf" if v == -math.inf else v for v in nums]
    got = node(
        "const val = (v) => v === null ? NaN : v === 'inf' ? Infinity : v === '-inf' ? -Infinity : v;\n"
        "console.log(JSON.stringify(IN.map(val).map((v) => [E.numText(v, 'fr', 4), E.numText(v, 'en', 5), "
        "E.numText(v, 'fr', 6), E.piFraction(v), Number.isFinite(v) ? E.roundSig(v, 4) : null, "
        "Number.isFinite(v) ? E.roundSig(v, 10) : null, Number.isFinite(v) && v ? E.formatG(v, 3) : null])));",
        payload,
    )
    for v, js in zip(nums, got, strict=True):
        fin = math.isfinite(v)
        want = [P.num_text(v, "fr", 4), P.num_text(v, "en", 5), P.num_text(v, "fr", 6), P.pi_fraction(v) if fin else "",
                P.round_sig(v, 4) if fin else None, P.round_sig(v, 10) if fin else None, f"{v:.3g}" if fin and v else None]  # fmt: skip
        if not fin:
            js[3] = ""
        assert js == want, (v, js, want)


def test_the_same_readable_notation_and_it_reads_back():
    cases = [s for s in exprs() if _parses(s)]
    got = node("console.log(JSON.stringify(IN.map((s) => { const t = E.parse(s); const fr = E.pretty(t, 'fr'); "
               "return [fr, E.pretty(t, 'en'), E.pretty(E.parse(fr), 'fr')]; })));", cases)  # fmt: skip
    for text, (fr, en, back) in zip(cases, got, strict=True):
        tree = P.parse(text)
        assert fr == P.pretty(tree, "fr") and en == P.pretty(tree, "en"), text
        # what the card shows in a formula's box is read back as the same formula (superscripts, « · », « √ », « | »)
        again = P.parse(fr)
        assert back == P.pretty(again, "fr") == fr, (text, fr, back)
        f, g = P.compile_fn(tree, "x"), P.compile_fn(again, "x")
        for x in (-2.5, -0.3, 0.7, 1.9, 4.2):
            assert same(num(f(x)), num(g(x)), 1e-9), (text, fr, x)


def test_the_same_curves_are_read():
    got = node(
        "console.log(JSON.stringify(IN.map(([s, lang]) => { try { return E.readCurves(s, lang, 4)"
        ".map((c) => [c.kind, c.trees, c.label, c.source]); } "
        "catch (e) { if (!(e instanceof E.PlotError)) throw e; return e.message; } })));",
        [[s, lang] for s in SPECS + [a["expr"] for _, a in B.PLOT_YES] for lang in ("fr", "en")],
    )
    i = 0
    for spec in SPECS + [a["expr"] for _, a in B.PLOT_YES]:
        for lang in ("fr", "en"):
            js = got[i]
            i += 1
            try:
                want = [[c.kind, json.loads(json.dumps(c.trees)), c.label, c.source] for c in P.read_curves(spec, lang, 4)]
            except P.PlotError as e:
                assert isinstance(js, str) and why(ValueError(js)) == why(e), (spec, js, str(e))
                continue
            assert js == want, (spec, lang)


def test_free_letters_are_parameters_only_where_the_card_asks_for_them():
    got = node(
        "const out = IN.map((s) => { try { const t = E.parse(s, { params: true }); "
        "return [E.parameters(t), E.pretty(t, 'fr'), E.evaluate(t, { x: 2, a: 3, b: 5, c: 7, k: 0.5, m: -1 })]; } "
        "catch (e) { return e.code; } });\n"
        "let plain; try { E.parse('a x + b'); plain = 'accepted'; } catch (e) { plain = e.code; }\n"
        "console.log(JSON.stringify([out, plain]));",
        ["a x^2 + b x + c", "a sin(k x)", "acos(x) + a", "abs(x) + ab", "m x + p", "e^(k x)", "cosa", "a·x", "ax+b", "A*x",
         "y x", "sni(x)", "z + 1"],  # fmt: skip
    )
    out, plain = got
    assert plain == "name"  # the harness's grammar: no parameter
    with pytest.raises(P.PlotError):
        P.parse("a x + b")
    assert out[0] == [["a", "b", "c"], "a·x² + b·x + c", 3 * 4 + 5 * 2 + 7]
    assert out[1][0] == ["a", "k"] and out[1][2] == pytest.approx(3 * math.sin(1.0))
    assert out[2][0] == ["a"] and out[2][1] == "acos(x) + a"  # a function name wins over a letter
    assert out[3][0] == ["a", "b"] and out[3][1] == "|x| + a·b"
    assert out[4][0] == ["m", "p"]
    assert out[5][0] == ["k"] and out[5][2] == pytest.approx(math.e)  # e stays Euler's number
    assert out[6][0] == ["a"] and out[7][0] == ["a"] and out[8] == [["a", "b"], "a·x + b", 11]
    assert out[9][0] == ["a"]
    assert out[10:] == ["name", "name", "name"]  # y, i, z are no parameters: a typo stays an error


COMPUTE = [
    ("x^2 - 4x + 3", None, "linear", False, None), ("sin(x) ; cos(x)", "-2π:2π", "linear", False, None),
    ("sin(x)", None, "linear", True, None), ("tan(x)", "-π:π", "linear", False, None), ("1/x", "-5:5", "linear", False, None),
    ("e^-x²", None, "linear", False, None), ("x^3 - 3x", None, "linear", True, 1.5), ("x^2 ; 2x + 3", None, "linear", False, None),
    ("e^x", None, "logy", False, None), ("x^3", "0.1:100", "loglog", False, None), ("ln(x)", "0.01:100", "logx", False, None),
    ("sqrt(x)", "0:25", "linear", False, 4.0), ("|x - 2|", "-5:5", "linear", False, None), ("sin(x)/x", None, "linear", False, None),
    ("x^2", None, "linear", False, None), ("floor(x)", "-3:3", "linear", False, None), ("sin(20x)", "0:10", "linear", False, None),
    ("ln(x) ; exp(x)", None, "linear", False, None), ("x^4 - 5x^2 + 4", None, "linear", False, None), ("2", None, "linear", False, None),
    ("x ; x^2 ; x^3 ; sqrt(x)", "-2:2", "linear", False, None), ("1/(x^2 - 1)", "-3:3", "linear", False, None),
    ("r = 1 + cos θ", None, "linear", False, None), ("r = 2 sin(3θ)", "0:π", "linear", False, 0.5),
    ("x = cos t, y = sin 2t", None, "linear", False, 1.0), ("(t cos t, t sin t)", "0:6π", "linear", False, None),
    ("r = 1/cos θ", None, "linear", False, None), ("r = θ", "0:4π", "linear", False, None),
]  # fmt: skip


def test_the_same_curves_window_cuts_and_remarkable_points():
    payload = [{"spec": s, "rng": P.read_range(r) if r else None, "logx": sc in ("logx", "loglog"),
                "logy": sc in ("logy", "loglog"), "derivative": d, "at": at} for s, r, sc, d, at in COMPUTE]  # fmt: skip
    got = node(
        "console.log(JSON.stringify(IN.map((c) => C.compute(E.readCurves(c.spec, 'fr', 4), c.rng, c))));",
        payload,
    )
    seen = set()

    def flat(rows):
        return [v for row in rows for v in (row if isinstance(row, list) else [row])]

    for (spec, r, scale, deriv, at), js in zip(COMPUTE, got, strict=True):
        want = P.compute(P.read_curves(spec), P.read_range(r) if r else None,
                         xscale="logx" if scale in ("logx", "loglog") else "linear",
                         yscale="logy" if scale in ("logy", "loglog") else "linear", derivative=deriv, at=at)  # fmt: skip
        assert (js["kind"], js["xscale"], js["yscale"]) == (want["kind"], want["xscale"], want["yscale"]), spec
        assert js.get("auto_range", False) == want.get("auto_range", False), spec
        for axis in "xy":
            assert all(same(p, q, 1e-9) for p, q in zip(js["view"][axis], want["view"][axis], strict=True)), (spec, js["view"])
        assert all(same(p, q, 1e-12) for p, q in zip(js["range"], want["range"], strict=True)), spec
        for a, b in zip(js["curves"], want["curves"], strict=True):
            assert (a["label"], a["role"], a["cuts"]) == (b["label"], b["role"], b["cuts"]), (spec, a["label"])
            key = "y" if "y" in b else "xy"
            assert [v is None for v in flat(a[key])] == [v is None for v in flat(b[key])], spec
            # sent at 4 significant digits: one unit of the last digit apart at most
            assert all(same(p, q, 2e-4) for p, q in zip(flat(a[key]), flat(b[key]), strict=True)), spec
        assert [(p["kind"], p["curve"], p.get("with"), p.get("n")) for p in js["points"]] == [
            (p["kind"], p["curve"], p.get("with"), p.get("n")) for p in want["points"]], spec  # fmt: skip
        for p, q in zip(js["points"], want["points"], strict=True):
            for k in ("x", "y", "t"):
                if k in q:
                    assert abs(p[k] - q[k]) <= 1e-9 * max(1.0, abs(q[k])), (spec, p, q)
            seen.add(q["kind"])
    assert seen >= {"root", "max", "min", "cross", "yint", "at", "more_roots"}
    # the texts of the list, as the tool writes them (tools/opendata/plot.py _txt)
    from birds.harness.tools.opendata import plot as T

    pts = P.compute(P.read_curves("sin(x) ; cos(x)"), P.read_range("-2π:2π"))["points"]
    js = node("console.log(JSON.stringify(['fr', 'en'].map((l) => C.withTexts(IN, l).map((p) => [p.xt, p.yt]))));", pts)
    for lang, rows in zip(("fr", "en"), js, strict=True):
        assert rows == [[T._txt(p["x"], lang), T._txt(p["y"], lang)] for p in pts]


def test_the_card_node_unit_tests():
    """tests/js/plot.test.mjs (strings, ticks, description) and plot-live.test.mjs (edits, sliders, zoom, points)."""
    r = subprocess.run(["node", "--test", str(ROOT / "tests/js/plot.test.mjs"), str(ROOT / "tests/js/plot-live.test.mjs")],
                       capture_output=True, text=True, timeout=120, cwd=ROOT)  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]


def test_the_grapher_never_evaluates_text_as_code():
    """Strict CSP: no eval, no Function constructor, no inline style or markup in the grapher's modules."""
    for name in ("plot-eval.js", "plot-calc.js", "plot-live.js", "plot.js"):
        src = (STATIC / name).read_text(encoding="utf-8")
        code = "\n".join(line.split("//")[0] for line in src.splitlines())
        assert not re.search(r"\beval\s*\(|new\s+Function|\bFunction\s*\(|innerHTML|insertAdjacentHTML|setAttribute\(\s*[\"']style", code), name
        assert "setTimeout(\"" not in code and "setTimeout('" not in code, name


class _Ctx:
    def __init__(self, lang):
        self.lang, self.request, self.step_info, self.sources, self.charts = lang, "", None, [], []


def _widgets() -> list[tuple[dict, str]]:
    from birds.harness.tools.opendata.plot import plot_function

    out = []
    for i, (_, args) in enumerate(B.PLOT_YES):
        ctx = _Ctx("en" if i % 3 == 0 else "fr")
        plot_function(dict(args), ctx)
        out.append((ctx.step_info["widget"], ctx.lang))
    return out


def test_every_card_of_the_bench_becomes_a_grapher_whose_first_state_is_the_harness_result():
    """static/plot-live.js reads the formula sent with each curve (« src ») and takes the card over only when its own
    values are the ones sent; on the harness's window, it then finds the harness's remarkable points again."""
    cards = _widgets()
    assert len(cards) >= 30 and all("src" in c for w, _ in cards for c in w["curves"] if c["role"] == "f")
    script = (
        f'import {{ PlotModel }} from "{(STATIC / "plot-live.js").as_posix()}";\n'
        "console.log(JSON.stringify(IN.map(([w, lang]) => { const m = PlotModel.from(w, lang); if (!m) return null;\n"
        "  const first = { live: m.live, rows: m.rows.map((r) => r.text) };\n"
        "  m.adopt({ x: w.view.x, y: w.view.y }); m.view.x = w.range.map((v) => (m.logx ? Math.log10(v) : v));\n"
        "  if (m.kind !== 'cartesian') m.view = { x: [...w.view.x], y: [...w.view.y] };\n"
        "  const snap = m.snapshot(w.view.n || 301);\n"
        "  return { first, kind: snap.kind, labels: snap.curves.map((c) => [c.label, c.role]), "
        "cuts: snap.curves.map((c) => c.cuts), points: m.computePoints() }; })));"
    )
    got = node(script, cards)
    for (w, _lang), js in zip(cards, got, strict=True):
        name = [c["label"] for c in w["curves"]]
        assert js is not None, name
        assert js["first"] == {"live": False, "rows": [c["label"] for c in w["curves"] if c["role"] == "f"]}, name
        assert js["kind"] == w["kind"] and js["labels"] == [[c["label"], c["role"]] for c in w["curves"]], name
        assert js["cuts"] == [c["cuts"] for c in w["curves"]], name
        want = w["points"]
        assert [(p["kind"], p["curve"]) for p in js["points"]] == [(p["kind"], p["curve"]) for p in want], name
        for p, q in zip(js["points"], want, strict=True):
            if p["kind"] != "more_roots":
                assert (p["xt"], p["yt"]) == (q["xt"], q["yt"]), (name, p, q)  # the same texts in the list
    # a card stored before « src » was sent: its labels are read back; a label the browser cannot read stays a picture
    old = [({**w, "curves": [{k: v for k, v in c.items() if k != "src"} for c in w["curves"]]}, lang) for w, lang in cards]
    broken = json.loads(json.dumps(cards[0][0]))
    broken["curves"][0]["y"] = [None if v is None else v * 1.5 + 1 for v in broken["curves"][0]["y"]]
    back = node(
        f'import {{ PlotModel }} from "{(STATIC / "plot-live.js").as_posix()}";\n'
        "console.log(JSON.stringify(IN.map(([w, lang]) => !!PlotModel.from(w, lang))));",
        [*old, (broken, "fr")],
    )
    assert back[-1] is False  # other values than the formula's: never taken over
    assert sum(back[:-1]) == len(old), [w["curves"][0]["label"] for (w, _), ok in zip(old, back, strict=False) if not ok]
