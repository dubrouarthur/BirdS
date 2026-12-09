"""Body mass index in the exact calculator (birds/harness/calc.py): fires on the index named with a weight and a
height, WHO classes, the browser recomputes with the same rule."""

import json
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from birds.harness import calc

STATIC = Path(__file__).resolve().parents[1] / "birds/web/static"


@pytest.mark.parametrize("ask,lang,want", [
    ("quel est mon IMC pour 70 kg et 1,75 m ?", "fr", "IMC : 22,9 ; Catégorie (OMS, adulte) : Corpulence normale"),
    ("IMC 82 kg 1m80", "fr", "IMC : 25,3 ; Catégorie (OMS, adulte) : Surpoids"),
    ("calcule mon imc : 95 kilos, 1.70 m", "fr", "IMC : 32,9 ; Catégorie (OMS, adulte) : Obésité (classe I)"),
    ("indice de masse corporelle pour 50 kg et 175 cm", "fr", "IMC : 16,3 ; Catégorie (OMS, adulte) : Insuffisance"),
    ("bmi for 60 kg and 165 cm", "en", "BMI: 22 ; Category (WHO, adult): Normal weight"),
    ("my body mass index: 120 kg, 1.70 m", "en", "BMI: 41.5 ; Category (WHO, adult): Obesity (class III)"),
])  # fmt: skip
def test_values(ask, lang, want):
    w, facts = calc.facts_for(ask, lang)
    assert w["kind"] == "bmi" and want in facts
    assert "diagnos" in w["note"] and ("OMS" in w["source"] or "WHO" in w["source"])
    assert [i["key"] for i in w["inputs"]] == ["kg", "cm"]


@pytest.mark.parametrize("ask", [
    "c'est quoi l'IMC ?", "l'IMC moyen en France est de 25", "je pèse 70 kg et je mesure 1,75 m",
    "IMC pour 70 kg", "IMC 5 kg 1,75 m", "IMC 70 kg 3,10 m", "what is a healthy BMI?",
])  # fmt: skip
def test_no_card_without_the_index_and_both_measures(ask):
    got = calc.detect(ask)
    assert got is None or got["kind"] != "bmi"


def test_class_bounds():
    assert calc.bmi_class(Decimal("18.4")) == "Insuffisance pondérale"
    assert calc.bmi_class(Decimal("18.5")) == "Corpulence normale"
    assert calc.bmi_class(Decimal("24.9")) == "Corpulence normale"
    assert calc.bmi_class(Decimal("25")) == "Surpoids"
    assert calc.bmi_class(Decimal("30"), "en") == "Obesity (class I)"
    assert calc.bmi_class(Decimal("40")) == "Obésité (classe III)"


def test_browser_and_harness_agree():
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    cases = [(kg, cm, lang) for kg in (45, 58.5, 70, 82, 95, 130) for cm in (150, 165, 175, 180, 198)
             for lang in ("fr", "en")]  # fmt: skip
    cards = []
    for kg, cm, lang in cases:
        w, _ = calc.facts_for(f"IMC {str(kg).replace('.', ',')} kg {cm} cm", lang)
        cards.append({"w": {"lang": lang}, "v": {"kg": kg, "cm": cm}, "rows": [r["value"] for r in w["rows"]]})
    script = (
        "globalThis.document = {documentElement: {lang: 'fr'}}; globalThis.localStorage = {getItem: () => null};"
        f"const m = await import({json.dumps((STATIC / 'modules.js').as_uri())});"
        "const cards = JSON.parse(process.argv[1]);"
        "const bad = cards.filter((c) => JSON.stringify(m.bmiRows(c.w, c.v)) !== JSON.stringify(c.rows))"
        ".map((c) => [c.rows, m.bmiRows(c.w, c.v)]);"
        "console.log(JSON.stringify(bad.slice(0, 5)));"
    )
    p = subprocess.run(["node", "--input-type=module", "-e", script, json.dumps(cards)], capture_output=True,
                       text=True, timeout=60)  # fmt: skip
    assert p.returncode == 0, p.stderr[-800:]
    norm = p.stdout.strip().replace(" ", " ").replace(" ", " ")
    assert norm == "[]", norm
