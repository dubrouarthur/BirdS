"""Computer algebra card (birds/harness/algebra.py): what fires, what does not, exact results, the safety of the
grammar, the deadline, the card's route."""

import pytest

from birds.harness import algebra as A
from birds.harness import calc

YES = [
    ("dérive x² sin(x)", "derive"), ("dérivée de x^3 - 2x + 1", "derive"), ("dérivée seconde de e^(2x)", "derive"),
    ("peux-tu dériver sqrt(x^2+1) ?", "derive"), ("calcule la dérivée de tan(x)", "derive"),
    ("derivative of ln(x)/x", "derive"), ("primitive de 1/(1+x²)", "integrate"),
    ("intégrale de x e^x de 0 à 1", "integrate"), ("intègre sin(x) cos(x) dx", "integrate"),
    ("integrate 1/x from 1 to e", "integrate"), ("résous x² − 5x + 6 = 0", "solve"),
    ("résous 2x + y = 7 et x − y = 2", "solve"), ("x^2 - 4 > 0", "solve"), ("x^2 - 5x + 6 = 0", "solve"),
    ("solve x^2 + 1 = 0", "solve"), ("résous cos(x) = 1/2", "solve"), ("résous 3x + 2 <= 11", "solve"),
    ("factorise x³ − 1", "factor"), ("factorise 360", "factor"), ("factor x^4 - 16", "factor"),
    ("développe (x+1)⁴", "expand"), ("expand (a+b)^3", "expand"), ("simplifie sin(x)² + cos(x)²", "simplify"),
    ("simplifie √50 + √18", "simplify"), ("limite de sin(x)/x en 0", "limit"),
    ("limite de 1/x quand x tend vers 0", "limit"), ("limite de (1+1/x)^x en +infini", "limit"),
    ("limit of (x^2-1)/(x-1) as x approaches 1", "limit"),
    ("développement limité de e^x en 0 à l'ordre 4", "series"), ("taylor series of cos(x) at 0 order 6", "series"),
]  # fmt: skip

NO = [
    "développe ton idée", "simplifie ce texte", "résous mon problème de voisinage", "factorise", "dérive",
    "intègre l'équipe", "limite de vitesse en ville", "résous ce conflit", "expand on that", "solve this for me",
    "simplify the wording", "quelle est la capitale de la France ?", "développe une application en python",
    "réduis ce paragraphe", "la dérive des continents", "intégrale des œuvres de Balzac", "racines de l'arbre",
    "x = 3", "a = b", "factorise ce code en plusieurs fonctions", "rédige un mail à Paul", "", "bonjour",
    "limite de sin(x)/x",  # a limit without its point
]  # fmt: skip


@pytest.mark.parametrize("ask,op", YES)
def test_fires(ask, op):
    got = A.detect(ask)
    assert got and got["kind"] == "algebra" and got["op"] == op
    assert calc.detect(ask)["kind"] == "algebra"  # the calculator lane hands it over
    card = A.card(got, "fr")
    assert card["type"] == "calc" and card["kind"] == "algebra" and card["lines"] and card["rows"]
    assert any(ln.get("main") for ln in card["lines"])
    assert all(ln["tex"] and ln["text"] for ln in card["lines"])


@pytest.mark.parametrize("ask", NO)
def test_prose_does_not_fire(ask):
    assert A.detect(ask) is None


VALUES = [
    ("dérive x^3 - 2x + 1", "fr", "f'(x) = 3*x^2 - 2"),
    ("dérivée seconde de e^(2x)", "fr", "f''(x) = 4*exp(2*x)"),
    ("dérive 3x^2 y par rapport à y", "fr", "f'(y) = 3*x^2"),
    ("résous x² − 5x + 6 = 0", "fr", "x = 2 ou x = 3"),
    ("résous x^3 - 2x + 1 = 0", "fr", "x ≈ −1,61803"),
    ("solve x^2 + 1 = 0", "en", "x = -i or x = i"),
    ("résous cos(x) = 1/2", "fr", "{2*π*k + π/3, k entier}"),
    ("x^2 - 4 > 0", "fr", "x ∈ ]-∞ ; -2[ ∪ ]2 ; ∞["),
    ("x^2 - 4 > 0", "en", "x ∈ (-∞, -2) ∪ (2, ∞)"),
    ("résous 2x + y = 7 et x − y = 2", "fr", "x = 3 et y = 1"),
    ("primitive de 1/(1+x²)", "fr", "atan(x) + C"),
    ("intégrale de x e^x de 0 à 1", "fr", "= 1"),
    ("integrate 1/x from 1 to e", "en", "= 1"),
    ("intégrale de sin(x) de 0 à pi", "fr", "= 2"),
    ("factorise 360", "fr", "360 = 2^3 × 3^2 × 5"),
    ("factor x^4 - 16", "en", "(x - 2)*(x + 2)*(x^2 + 4)"),
    ("développe (x+1)⁴", "fr", "x^4 + 4*x^3 + 6*x^2 + 4*x + 1"),
    ("simplifie sin(x)² + cos(x)²", "fr", "Résultat : 1"),
    ("simplifie √50 + √18", "fr", "8*√2"),
    ("limite de sin(x)/x en 0", "fr", "= 1"),
    ("limite de (1+1/x)^x en +infini", "fr", "= e"),
    ("limite de 1/x quand x tend vers 0", "fr", "À gauche : -∞ ; À droite : ∞"),
    ("limite de 1/x quand x tend vers 0+", "fr", "= ∞"),
    ("développement limité de e^x en 0 à l'ordre 4", "fr", "1 + x + x^2/2 + x^3/6 + x^4/24 + o(x^4)"),
]  # fmt: skip


@pytest.mark.parametrize("ask,lang,want", VALUES)
def test_exact_values(ask, lang, want):
    got = A.detect(ask, lang)
    assert got, ask
    assert want in A.summary(A.card(got, lang), lang)


def test_the_harness_checks_itself():
    assert "Vérifié" in A.card(A.detect("primitive de x cos(x)"), "fr")["check"]
    assert "Vérifié" in A.card(A.detect("résous x^2 = 2"), "fr")["check"]
    assert "Checked" in A.card(A.detect("solve 2x + y = 7 and x - y = 2", "en"), "en")["check"]
    # degree five: no closed form, decimal values said as such, and no claim of an exact check
    c = A.card(A.detect("résous x^5 - x + 1 = 0"), "fr")
    assert c["check"] == "" and "x ≈ −1,1673" in A.summary(c)


def test_no_elementary_primitive_is_no_card():
    got = A.detect("primitive de x^x")
    assert got and A.run(got) is None
    assert calc.facts_for("primitive de x^x") == (None, "")


@pytest.mark.parametrize("text", [
    "__import__('os').system('id')", "x.__class__", "lambda: 1", "open('/etc/passwd')", "exec(1)", "x; import os",
    "eval(x)", "[x for x in y]", "x if x else y", "f'{x}'", "9^9^9", "x^100000", "200!", "(" * 60 + "x" + ")" * 60,
    "x" * 300, "1/0", "ünïcode", "x$y", "x\\y", "Symbol('x')", "sympify(x)",
])  # fmt: skip
def test_grammar_is_closed(text):
    with pytest.raises(A.AlgebraError):
        A.parse(text)
    assert A.ask("simplify", text) is None or A.run(A.ask("simplify", text), timeout=10) is None


def test_parse_reads_school_writing():
    import sympy as sp

    x = sp.Symbol("x", real=True)
    assert A.parse("2x(x+1)") == 2 * x * (x + 1)
    assert A.parse("sin 2x") == sp.sin(2 * x)
    assert A.parse("sin^2(x)") == sp.sin(x) ** 2
    assert A.parse("x²−3·x") == x**2 - 3 * x
    assert A.parse("0,5x") == sp.Rational(1, 2) * x
    assert A.parse("|x|") == sp.Abs(x)
    assert A.parse("e^x") == sp.exp(x)
    assert A.parse("√(x+1)") == sp.sqrt(x + 1)
    assert A.parse("5!") == 120
    assert A.parse("2^-2") == sp.Rational(1, 4)


def test_deadline_stops_a_runaway(monkeypatch):
    import time

    t = time.time()
    assert A.run({"kind": "algebra", "op": "factor", "expr": "x^200 - 1", "var": "x"}, timeout=0.05) is None
    assert time.time() - t < 3


def test_child_gets_no_user_text_on_its_command_line(monkeypatch):
    seen = {}
    real = A.subprocess.run

    def spy(cmd, **kw):
        seen["cmd"], seen["input"] = cmd, kw.get("input")
        return real(cmd, **kw)

    monkeypatch.setattr(A.subprocess, "run", spy)
    assert A.run(A.detect("dérive x^7"))["rows"][-1]["value"] == "f'(x) = 7*x^6"
    assert "x^7" not in " ".join(seen["cmd"]) and "x^7" in seen["input"]


def test_calc_lane_and_older_calculators_intact():
    w, facts = calc.facts_for("dérive x^2")
    assert w["kind"] == "algebra" and "f'(x) = 2*x" in facts
    assert calc.detect("combien font 15 % de 240 ?")["kind"] == "percent_of"
    assert calc.detect("combien de jours entre le 3 mars 2026 et le 15 juin 2026 ?")["kind"] == "date"
    assert calc.detect("convertis 5 miles en km")["kind"] == "unit"


def test_route():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from tests.test_web import settings

    c = TestClient(create_app(settings()))
    r = c.post("/api/algebra", json={"op": "limit", "expr": "sin(x)/x", "at": "0"})
    assert r.status_code == 200 and r.json()["card"]["rows"][0]["value"].endswith("= 1")
    r = c.post("/api/algebra", json={"op": "integrate", "expr": "x", "lo": "0", "hi": "2", "lang": "en"})
    assert r.json()["card"]["rows"][0]["value"].endswith("= 2")
    assert c.post("/api/algebra", json={"op": "solve", "expr": "__import__('os')"}).status_code == 422
    assert c.post("/api/algebra", json={"op": "derive", "expr": "bonjour le monde"}).status_code == 422
    assert c.post("/api/algebra", json={"op": "derive", "expr": "x from 1 to 2"}).status_code == 422
    assert c.post("/api/algebra", json={"op": "rm", "expr": "x"}).status_code == 422
    assert c.post("/api/algebra", json={"op": "derive", "expr": "x" * 500}).status_code == 422
