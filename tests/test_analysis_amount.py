"""An order file with a quantity and a unit price but no amount: « chiffre d'affaires par région » is the sum of
quantity × unit price, and figures the model computed itself with a program on the file are not replaced by another
measure (production, 16/12/2026: the revenue per region was answered with the total quantity)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from birds.harness.analysis import read_table
from birds.harness.analysis.hooks import finish, prepare
from birds.harness.analysis.profile import frame_of

ROWS = [("Nord", 10, 12.5), ("Sud", 4, 99.9), ("Nord", 3, 20.0), ("Ouest", 7, 15.0), ("Sud", 1, 50.0),
        ("Ouest", 20, 2.25)]
REVENUE = {"Nord": 185.0, "Sud": 449.6, "Ouest": 150.0}


def _file(tmp_path, header="Région;Quantité;Prix unitaire", extra=None):
    lines = [header] + [f"{r};{q};{str(p).replace('.', ',')}" + (f";{extra(q, p)}" if extra else "")
                        for r, q, p in ROWS]
    (tmp_path / "commandes.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tmp_path


def test_the_amount_is_derived_when_the_file_has_quantity_and_unit_price(tmp_path):
    frame = frame_of(read_table(_file(tmp_path) / "commandes.csv"))
    derived = [c for c in frame.columns if c.derived]
    assert [c.name for c in derived] == ["Montant (Quantité × Prix unitaire)"]
    assert derived[0].values[:2] == [125.0, 399.6]


def test_no_derived_amount_when_the_file_already_has_one(tmp_path):
    folder = _file(tmp_path, "Région;Quantité;Prix unitaire;Montant", extra=lambda q, p: str(q * p).replace(".", ","))
    frame = frame_of(read_table(folder / "commandes.csv"))
    assert not [c for c in frame.columns if c.derived]


def test_revenue_per_region_is_not_the_quantity(tmp_path):
    prep = prepare(_file(tmp_path), ["commandes.csv"], "quel est le chiffre d'affaires par région ?", "fr")
    assert prep is not None and prep.result is not None
    assert "Montant (Quantité × Prix unitaire)" in prep.result["title"]
    got = {str(r[0]): float(r[1]) for r in prep.result["rows"]}
    assert {k: round(v, 2) for k, v in got.items() if k in REVENUE} == REVENUE
    assert "6 lignes × 3 colonnes" in prep.note  # the file's own columns, the derived one is not counted


CODE = "import pandas as pd\ndf = pd.read_csv('commandes.csv', sep=';', decimal=',')\nprint(df)"


def _run(answer, output, tool="run_python", error=None, code=CODE):
    step = SimpleNamespace(tool=tool, error=error, result=output, arguments={"code": code})
    return SimpleNamespace(answer=answer, charts=[], report={}, steps=[step],
                           messages=[{"role": "tool", "content": output}])


def test_figures_computed_by_a_program_of_the_turn_are_kept(tmp_path):
    prep = prepare(_file(tmp_path), ["commandes.csv"], "quelle est la quantité par région ?", "fr")
    assert prep is not None and prep.result is not None
    answer = "Prix moyen pondéré par région : Nord 14,23 €, Sud 89,92 €, Ouest 5,56 €."
    run = _run(answer, "Nord 14.23\nSud 89.92\nOuest 5.56\n")
    finish(run, prep, "quel est le prix moyen pondéré par région ?")
    assert run.answer == answer and run.report["data_check"] == {"program": True}
    # the harness's own verified result is never dropped for a program's output
    assert prep.card.get("answer") and prep.plan is not None


def test_invented_figures_are_still_replaced(tmp_path):
    prep = prepare(_file(tmp_path), ["commandes.csv"], "quelle est la quantité par région ?", "fr")
    good, said = "Nord 14.23\nSud 89.92\n", "Nord 14,23 €, Sud 89,92 €."
    invented = "import pandas as pd\npd.read_csv('commandes.csv')\nprint('Nord', 14.23)\nprint('Sud 89.92')"
    for run in (_run("Nord 14,23 €, Sud 77,10 €, Ouest 5,56 €.", "Nord 14.23\nSud 89.92\nOuest 5.56\n"),  # one off
                _run(said, "[exit code 1]\n" + good),  # a failed program
                _run(said, good + "\n[exit code 1]\nTraceback: 14.23 89.92"),  # the marker comes after the output
                _run(said, "ok\n[stderr]\n" + good, tool="run_command"),  # figures of the error stream
                _run(said, good, error="boom"),
                _run(said, good, tool="web_search"),
                _run(said, good, code=invented),  # the figures are literals of the program
                _run(said, good, code="print(14.23, 89.92)"),
                _run(said, good, code="x = 7 * 2.0329\nprint(x)")):  # no file of the conversation is read
        finish(run, prep, "quel est le prix moyen pondéré par région ?")
        assert "14,23" not in run.answer and run.report["data_check"].get("replaced"), run.answer


def test_a_rich_chart_may_plot_the_previous_answer_and_a_program_output():
    """Live 16/12/2026: « fais un graphique en barres » under the revenue per region; the hbar was refused three
    times as « not in the data » although the person had just read those figures."""
    import pytest

    from birds.harness.guard import ToolError
    from birds.harness.tools.chart import make_chart

    args = {"title": "CA par région", "type": "hbar", "columns": ["Région", "CA"], "unit": "€",
            "rows": [["Nord", 10973.6], ["Ouest", 10387], ["Est", 10376.9], ["Sud", 7917.9]]}

    def ctx(**more):
        base = SimpleNamespace(charts=[], lang="fr", request="fais un graphique en barres", message="", fetched=[],
                               step_info=None, prior="", computed=[])
        base.message = base.request
        for k, v in more.items():
            setattr(base, k, v)
        return base

    with pytest.raises(ToolError, match="not in the data"):
        make_chart(args, ctx())
    c = ctx(prior="Nord 10 973,60 €, Ouest 10 387,00 €, Est 10 376,90 €, Sud 7 917,90 €.")
    make_chart(args, c)
    assert c.charts[0]["source"] == "answer"
    c = ctx(computed=[10973.6, 10387.0, 10376.9, 7917.9], message="[fichier] fais un graphique")
    make_chart(args, c)
    assert c.charts[0]["source"] == "program"  # « Calculé par un programme », never « le fichier joint »
    with pytest.raises(ToolError, match="not in the data"):  # one invented bar is still refused
        make_chart({**args, "rows": [*args["rows"][:3], ["Sud", 9000]]}, ctx(prior="Nord 10 973,60 €, Ouest 10 387 €"))


def test_what_a_program_printed_counts_only_when_it_computed_it(tmp_path):
    """Review 16/12/2026: any figure a program printed was chartable and passed the number check."""
    from birds.harness.agent import _program_figures

    (tmp_path / "ventes.csv").write_text("a;b\n1;2\n", encoding="utf-8")
    ctx = SimpleNamespace(workspace=tmp_path)
    read = "import pandas as pd\ndf = pd.read_csv('ventes.csv', sep=';')\nprint(df.b.sum() * 24105.5)"
    assert _program_figures({"code": read}, "48211.0\n", ctx) == [48211.0]
    assert _program_figures({"code": "print(48211, 39874)"}, "48211 39874\n", ctx) == []
    assert _program_figures({"code": read + "\nprint(48_211)"}, "48211\n", ctx) == []
    assert _program_figures({"code": read}, "48211.0\n[exit code 1]\nValueError 39874", ctx) == []
    assert _program_figures({"command": "awk -F';' '{s+=$2} END {print s*3}' ventes.csv"},
                            "6\n[stderr]\nwarning 39874\n", ctx) == [6.0]
    labels = (Path(__file__).parents[1] / "birds/web/static/i18n.js").read_text(encoding="utf-8")
    assert labels.count('"chart.source.program"') == 2  # French and English


import pytest  # noqa: E402


@pytest.mark.parametrize(("header", "rows"), [
    ("Région;Quantité;Prix total", None), ("Région;Quantité;Prix", None), ("Région;Quantité;Prix TTC", None),
    ("Région;Quantité;Prix moyen du marché", None), ("Produit;Nombre de salariés;Prix unitaire", None),
    ("Produit;Nb jours;Prix unitaire", None), ("Produit;Quantité en stock;Prix unitaire", None),
    ("Produit;Stock;Prix unitaire", None),
    ("Région;Quantité;Prix unitaire;Remise", ["N;10;12,5;0,1", "S;4;99,9;0,2", "N;3;20;0"]),
    ("Région;Quantité;Prix unitaire;TVA", ["N;10;12,5;2,5", "S;4;99,9;19,98", "N;3;20;4"]),
    ("Région;Quantité;Prix unitaire;Frais de port", ["N;10;12,5;4,9", "S;4;99,9;0", "N;3;20;4"]),
    ("Région;Quantité;Prix unitaire;Devise", ["N;10;12,5;EUR", "S;4;99,9;USD", "N;3;20;GBP"]),
    ("Produit;Quantité;PU HT;PU TTC", ["A;100;12,5;15", "B;50;99,9;119,9", "C;5;2;2,4"]),
    ("Produit;Qty;Unit price;Line total", ["A;100;12.5;1250", "B;50;99.9;4995", "C;1;2;2"]),
])
def test_no_amount_is_derived_when_the_product_would_be_a_guess(tmp_path, header, rows):
    lines = [header, *(rows or ["Nord;10;12,5", "Sud;4;99,9", "Nord;3;20"])]
    (tmp_path / "f.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert not [c for c in frame_of(read_table(tmp_path / "f.csv")).columns if c.derived]


def test_one_currency_still_derives_and_the_card_says_computed(tmp_path):
    (tmp_path / "f.csv").write_text("Région;Quantité;Prix unitaire (€);Devise\nN;10;12,5;EUR\nS;4;99,9;EUR\nN;3;20;EUR\n",
                                    encoding="utf-8")
    prep = prepare(tmp_path, ["f.csv"], "résume ce fichier", "fr")
    assert prep.card["cols"] == 4 and [c["name"] for c in prep.card["columns"] if c.get("derived")] == [
        "Montant (Quantité × Prix unitaire (€))"]
    assert "4 colonnes" in prep.note and "calculé par Bird : pas une colonne du fichier" in prep.note
    prep = prepare(tmp_path, ["f.csv"], "chiffre d'affaires par région", "fr")
    assert "est calculé par Bird, ligne par ligne" in prep.result["method"]
