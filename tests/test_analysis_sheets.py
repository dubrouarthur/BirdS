"""Spreadsheet analysis, pass of 09/12/2026: cells with a unit, the column the person names, the question Bird asks
instead of guessing, the method line, the new operations, and the fixed evaluation (scripts/sheets_eval.py)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from birds.harness.analysis import hooks, planner
from birds.harness.analysis.cells import unit_numbers
from birds.harness.analysis.profile import frame_of
from birds.harness.analysis.query import QueryError, normalize, run_query
from birds.harness.analysis.table import read_table

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "fixtures" / "data"
METEO = "Meteo-heure-par-heure-a-Lyon-jeudi-10-decembre-2.csv"


def ask(name: str, text: str, lang: str = "fr"):
    return hooks.prepare(DATA, [name], text, lang, mode="rules")


def frame(name: str):
    return frame_of(read_table(DATA / name))


# ---------------------------------------------------------------- cells with a unit (the owner's weather file)


def test_a_number_with_a_unit_is_a_number():
    assert unit_numbers(["1026 hPa", "1 024 hPa", None, "1021,5 hPa"]) == ([1026.0, 1024.0, None, 1021.5], "hPa")
    assert unit_numbers(["4 °C", "-1 °C", "−3 °C"]) == ([4.0, -1.0, -3.0], "°C")
    assert unit_numbers(["0,6 mm", "0 mm"]) == ([0.6, 0.0], "mm")
    assert unit_numbers(["12 km/h", "8 km/h"]) == ([12.0, 8.0], "km/h")
    # several numbers in a cell, two units in the column, a plain word: text, never half a number
    assert unit_numbers(["E 2 km/h, rafales 8 km/h"]) is None
    assert unit_numbers(["4 °C", "39 °F"]) is None
    assert unit_numbers(["Nord", "Sud"]) is None


def test_the_weather_file_is_read_with_its_units():
    cols = {c.name: (c.type, c.unit) for c in frame(METEO).columns}
    assert cols["Pression"] == ("number", "hPa") and cols["Temp."] == ("number", "°C")
    assert cols["Pluie"] == ("number", "mm") and cols["Humidité"] == ("number", "%")
    assert cols["Vent"][0] != "number"  # « E 2 km/h, rafales 8 km/h » stays text


@pytest.mark.parametrize(("text", "lang", "column", "agg", "unit"), [
    ("calcule la moyenne de pression", "fr", "Pression", "mean", "hPa"),
    ("moyenne de la température", "fr", "Temp.", "mean", "°C"),
    ("temp moyenne", "fr", "Temp.", "mean", "°C"),
    ("pression max", "fr", "Pression", "max", "hPa"),
    ("somme de la pluie", "fr", "Pluie", "sum", "mm"),
    ("average pressure", "en", "Pression", "mean", "hPa"),
    ("max temperature", "en", "Temp.", "max", "°C"),
    ("total rain", "en", "Pluie", "sum", "mm"),
])  # fmt: skip
def test_the_column_the_person_names_is_the_one_computed(text, lang, column, agg, unit):
    prep = ask(METEO, text, lang)
    q = prep.result["query"]
    assert (q["measure"], q["agg"]) == (column, agg) and prep.result["unit"] == unit
    values = [v for v in frame(METEO).col(column).values if v is not None]
    want = {"mean": sum(values) / len(values), "max": max(values), "sum": sum(values)}[agg]
    assert prep.result["scalar"] == pytest.approx(want, abs=1e-3)


def test_a_named_column_that_is_not_numeric_is_said_never_replaced():
    prep = ask(METEO, "moyenne du vent")
    assert prep.result is None and prep.ask["kind"] == "not_numeric"
    assert "« Vent »" in prep.ask["question"] and "n'est pas numérique" in prep.ask["question"]
    assert [o["label"] for o in prep.ask["options"]][:2] == ["Temp.", "Ressenti"]
    assert prep.ask["options"][0]["ask"] == "moyenne de Temp."
    again = ask(METEO, prep.ask["options"][0]["ask"])  # the chip's own request computes
    assert again.result["query"]["measure"] == "Temp." and again.ask is None
    en = ask(METEO, "average wind", "en")
    assert en.ask["kind"] == "not_numeric" and "is not numeric" in en.ask["question"]


# ---------------------------------------------------------------- Bird asks rather than guessing


def test_two_columns_for_one_word_is_a_question_with_its_choices():
    prep = ask("export_magasins.csv", "CA par magasin")
    assert prep.result is None and prep.ask["kind"] == "ambiguous"
    assert [o["label"] for o in prep.ask["options"]] == ["CA HT", "CA TTC"]
    assert prep.card["ask"]["question"] == prep.ask["question"] and "answer" not in prep.card
    picked = ask("export_magasins.csv", prep.ask["options"][1]["ask"])
    assert picked.ask is None and picked.result["query"]["measure"] == "CA TTC"


def test_a_group_that_is_no_column_is_a_question():
    prep = ask("ventes.csv", "CA par vendeur")
    assert prep.ask is None or prep.ask["kind"] == "missing"  # « vendeur » may be a synonym of « Commercial »
    prep = ask("ventes.csv", "CA par entrepôt")
    assert prep.result is None and prep.ask["kind"] == "missing" and prep.ask["options"]


def test_no_question_when_each_word_names_its_own_column():
    for name, text in (("ventes.csv", "y a-t-il une corrélation entre la quantité et le CA ?"),
                       ("rh_effectifs.csv", "écart de salaire moyen entre les hommes et les femmes"),
                       ("rh_effectifs.csv", "combien de salariés par site ?")):  # fmt: skip
        prep = ask(name, text)
        assert prep.ask is None and prep.result is not None, text


# ---------------------------------------------------------------- the method line and the rows used


def test_the_method_says_the_formula_the_filters_and_the_rows_used():
    prep = ask("export_magasins.csv", "marge moyenne par magasin au premier trimestre")
    m = prep.result["method"]
    assert m.startswith("Moyenne de « Marge » (somme ÷ nombre de valeurs) par « Magasin »")
    assert "Filtres : Mois : T1" in m and "36 lignes utilisées sur 144 (108 hors filtres)" in m
    assert "Libellés regroupés : Lyon (LYON, lyon)" in m  # the spellings merged are said
    assert (prep.result["n_used"], prep.result["n_total"]) == (36, 144)
    assert "Méthode" in prep.note and m in prep.note  # the model reads it, the card shows it
    assert prep.card["answer"]["result"]["method"] == m
    en = ask("ventes.csv", "average revenue per order for each sales rep", "en")
    assert en.result["method"].startswith("Mean of") or en.result["method"].startswith("Average of")


# ---------------------------------------------------------------- the operations


def test_top_of_each_group_share_kept_spans_outliers_and_rows():
    f = frame("ventes.csv")
    top = run_query(f, normalize(f, {"op": "aggregate", "measure": "CA (€)", "agg": "sum", "by": "Produit",
                                     "per": "Région", "top": 2}))  # fmt: skip
    assert top["kind"] == "grouped" and top["columns"] == ["Région", "Produit", "CA (€)"]
    assert len(top["rows"]) == 2 * len({r[0] for r in top["rows"]})
    share = run_query(f, normalize(f, {"op": "aggregate", "measure": "CA (€)", "agg": "sum", "share": True,
                                       "filters": [{"col": "Région", "op": "eq", "value": "Nord"}]}))  # fmt: skip
    part, whole = share["figures"]["part"], share["figures"]["whole"]
    assert share["unit"] == "%" and share["scalar"] == pytest.approx(100 * part / whole, abs=0.05)
    spans = run_query(f, normalize(f, {"op": "compare", "measure": "CA (€)", "agg": "sum", "time": "Date",
                                       "spans": ["2024-T1", "2025-T1"]}))  # fmt: skip
    assert spans["kind"] == "compare"
    out = run_query(frame("rh_effectifs.csv"), normalize(frame("rh_effectifs.csv"), {"op": "outliers",
                                                                                      "measure": "Salaire brut"}))
    assert out["rows"] == [["Jules Morel", 14500]] and "Tukey" in out["method"]
    rows = run_query(f, normalize(f, {"op": "rows", "measure": "CA (€)", "top": 3, "sort": "desc"}))
    assert [r[1] for r in rows["rows"]] == sorted((v for v in f.col("CA (€)").values if v is not None), reverse=True)[:3]
    assert rows["rows"][0][0].startswith("ligne ")  # no column tells the orders apart: the row, its date, its labels


def test_budget_beside_actual_reads_the_other_sheet():
    prep = ask("budget_suivi.xlsx", "quels services dépassent leur budget ?")
    r = prep.result
    assert r["kind"] == "versus" and r["columns"] == ["Service", "Budget annuel", "Montant", "Écart", "Consommé (%)"]
    assert r["rows"] and all(row[3] > 0 for row in r["rows"])  # only the overruns
    assert "feuille « Budget »" in r["method"]


def test_a_filter_the_engine_cannot_read_is_refused_not_a_crash():
    f = frame("ventes.csv")
    with pytest.raises(QueryError):
        normalize(f, {"op": "aggregate", "measure": "CA (€)", "agg": "sum",
                      "filters": [{"col": "CA (€)", "op": "between", "value": [1, 2, 3]}]})  # fmt: skip


def test_percentages_and_levels_are_averaged_not_added():
    prep = ask("export_magasins.csv", "taux de marge par magasin")
    assert prep.result["query"]["agg"] == "mean"
    assert ask(METEO, "pression par conditions").result["query"]["agg"] == "mean"


# ---------------------------------------------------------------- the planner: schema and the guard on what was written


def test_the_schema_offers_the_new_keys_and_against_only_with_another_sheet():
    one = planner.schema(frame("ventes.csv"))["properties"]["analysis"]["anyOf"][1]["properties"]
    assert {"per", "rank", "cumulative", "spans"} <= set(one) and "against" not in one
    assert {"outliers", "rows"} <= set(one["op"]["enum"]) and "last" in one["filters"]["items"]["properties"]["op"]["enum"]
    two = planner.schema(frame("budget_suivi.xlsx"))["properties"]["analysis"]["anyOf"][1]["properties"]
    assert "Budget annuel" in two["against"]["enum"]


def test_a_period_the_message_wrote_is_never_dropped_by_the_plan():
    f = frame("ventes.csv")
    base = planner.rule_plan(f, "CA des 3 derniers mois")
    assert any(x["op"] == "last" for x in base["query"]["filters"])
    model = {"query": normalize(f, {"op": "aggregate", "measure": "CA (€)", "agg": "sum", "time": "Date",
                                    "period": "month"}), "chart": "line", "why": "model"}  # fmt: skip
    kept = planner.keep_written(f, model, base)
    assert kept["kept"] == ["period"] and any(x["op"] == "last" for x in kept["query"]["filters"])
    assert kept["query"]["period"] == "month"  # the rest of the plan stays the model's
    other = {**model, "query": {**model["query"], "measure": "Quantité"}}
    assert planner.keep_written(f, other, base) is other  # another measure: the plan is left alone


# ---------------------------------------------------------------- the fixed evaluation


def test_the_fixed_questions_stay_answered_by_the_rules():
    sys.path.insert(0, str(ROOT / "scripts"))
    import sheets_eval as E

    rows = [E.run_case(c) for c in E.CASES]
    total = E.summarize(rows)
    assert total["cases"] >= 72 and total["wrong"] == 0 and total["asked"] == 0, [r for r in rows if r["verdict"] != "ok"]
    assert total["ok"] >= 71  # 09/12/2026: 71/72 (27/72 before), the one left needs the model
