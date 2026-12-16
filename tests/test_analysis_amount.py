"""An order file with a quantity and a unit price but no amount: « chiffre d'affaires par région » is the sum of
quantity × unit price, and figures the model computed itself with a program on the file are not replaced by another
measure (production, 16/12/2026: the revenue per region was answered with the total quantity)."""

from __future__ import annotations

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


def _run(answer, output, tool="run_python", error=None):
    step = SimpleNamespace(tool=tool, error=error, result=output)
    return SimpleNamespace(answer=answer, charts=[], report={}, steps=[step],
                           messages=[{"role": "tool", "content": output}])


def test_figures_computed_by_a_program_of_the_turn_are_kept(tmp_path):
    prep = prepare(_file(tmp_path), ["commandes.csv"], "quelle est la quantité par région ?", "fr")
    assert prep is not None and prep.result is not None
    answer = "Prix moyen pondéré par région : Nord 14,23 €, Sud 89,92 €, Ouest 5,56 €."
    run = _run(answer, "Nord 14.23\nSud 89.92\nOuest 5.56\n")
    finish(run, prep, "quel est le prix moyen pondéré par région ?")
    assert run.answer == answer and run.report["data_check"] == {"program": True}
    assert "answer" not in prep.card  # the harness's quantity table is not shown beside another measure


def test_invented_figures_are_still_replaced(tmp_path):
    prep = prepare(_file(tmp_path), ["commandes.csv"], "quelle est la quantité par région ?", "fr")
    for run in (_run("Nord 14,23 €, Sud 77,10 €, Ouest 5,56 €.", "Nord 14.23\nSud 89.92\nOuest 5.56\n"),  # one off
                _run("Nord 14,23 €, Sud 89,92 €.", "[exit code 1]\nNord 14.23\nSud 89.92\n"),  # a failed program
                _run("Nord 14,23 €, Sud 89,92 €.", "Nord 14.23\nSud 89.92\n", error="boom"),
                _run("Nord 14,23 €, Sud 89,92 €.", "Nord 14.23\nSud 89.92\n", tool="web_search")):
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
    c = ctx(computed=["Nord 10973.6\nOuest 10387.0\nEst 10376.9\nSud 7917.9\n"], message="[fichier] fais un graphique")
    make_chart(args, c)
    assert c.charts[0]["source"] == "file"
    with pytest.raises(ToolError, match="not in the data"):  # one invented bar is still refused
        make_chart({**args, "rows": [*args["rows"][:3], ["Sud", 9000]]}, ctx(prior="Nord 10 973,60 €, Ouest 10 387 €"))
