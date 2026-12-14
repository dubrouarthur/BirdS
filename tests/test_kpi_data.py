"""KPI imports preserve totals, use whole inputs and never evaluate user-supplied expressions."""

import io
import zipfile
from datetime import date

import openpyxl
import pytest

from birds.web.kpi_data import analyze


def _csv(rows, **kwargs):
    return analyze("outil.CSV", rows.encode("utf-8-sig"), **kwargs)


def _book(rows, *, cover=False):
    book = openpyxl.Workbook()
    if cover:
        book.active.title = "Accueil"
        book.active["A1"] = "Rapport"
        book.create_sheet()
    data = book.worksheets[-1]
    data.title = "Rapport"
    for row in rows:
        data.append(row)
    book.create_sheet("Confidentiel").sheet_state = "hidden"
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


def _replace(raw, part, old, new):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(out, "w") as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == part:
                assert old in data
                data = data.replace(old, new)
            dst.writestr(name, data)
    return out.getvalue()


def test_exact_sums_dimensions_and_optional_measures():
    result = _csv(
        "Mois;Ventes;Coûts;Objectif\nMai;1 200,10 €;110;1 100\n\nJuin;120,20;70;180\n"
        "Mois;Ventes;Coûts;Objectif\nMai;(1 200,00);10;20\nTotal;120,30;190;1300\n"
    )
    assert len(result.pop("warnings")) == 2
    assert result == dict(
        sheets=[],
        sheet="",
        columns=["Mois", "Ventes", "Coûts", "Objectif"],
        numeric=["Ventes", "Coûts", "Objectif"],
        group="Mois",
        value="Ventes",
        cost="Coûts",
        target="Objectif",
        rows=3,
        total=120.3,
        total_cost=190,
        total_target=1300,
        items=[
            dict(label="Mai", value=0.1, cost=120, target=1120),
            dict(label="Juin", value=120.2, cost=70, target=180),
        ],
    )


def test_custom_selection_disables_optional_numbers():
    result = _csv(
        'Month,Region,Sales,Expenses,Target\nM1,"North, West","$1,234.50",22,15\nM2,South,0,9,30',
        group="Region",
        value="Expenses",
        cost="-",
        target="-",
        lang="en",
    )
    assert result["total"] == 31
    assert result["cost"] == result["target"] == ""
    assert result["total_cost"] is result["total_target"] is None
    assert result["items"][0] == dict(label="North, West", value=22, cost=None, target=None)
    assert _csv('Region,Sales\nA,"1,234"\nB,"12,345.67"', lang="en")["total"] == 13579.67


def test_xlsx_matches_csv_preserves_dates_ignores_hidden_sheets():
    raw = _book([["Date", "Ventes", "Objectif"], [date(2026, 1, 1), 0, 5], [date(2026, 2, 1), 0.1, 9]], cover=True)
    data = analyze("suivi.xlsx", raw)
    assert data.pop("sheet") == "Rapport" and data.pop("sheets") == ["Accueil", "Rapport"]
    same = _csv("Date;Ventes;Objectif\n2026-01-01;0;5\n2026-02-01;0,10;9")
    assert data == {k: v for k, v in same.items() if k not in ("sheet", "sheets")}
    with pytest.raises(ValueError, match="visible"):
        analyze("suivi.xlsx", raw, sheet="Confidentiel")


def test_xlsx_saved_formulas_not_executed_and_dimensions_not_trusted():
    raw = _book([["Equipe", "Montant"], ["Est", 10], ["Ouest", "=B2+3"]])
    part = "xl/worksheets/sheet1.xml"
    with pytest.raises(ValueError, match="Recalculez"):
        analyze("suivi.xlsx", raw)
    raw = _replace(raw, part, b"</f><v></v>", b"</f><v>15</v>")
    data = analyze("suivi.xlsx", _replace(raw, part, b"A1:B3", b"A1:B2"))
    assert data["total"] == 25 and data["rows"] == 2 and len(data["warnings"]) == 1


@pytest.mark.parametrize(
    "rows",
    [
        "A;B\n",
        "A;A\nX;1",
        "A;;B\nX;1;2",
        "Mois;Ventes\nX;1;2",
        "Mois;Ventes\nX;=1+2",
        "Mois;Ventes\nX;NaN",
        "Mois;Ventes\nX;20%",
        "Mois;Ventes\nX;1\nY;",
        "Mois;Ventes\nX;4 $\nY;3 €",
        "Mois;Ventes\nX;1 2 3",
        "Mois;Ventes\nX;9007199254740992",
        "A;B\nX;2,1,2",
        'A;B\nX;"9',
        "Mois;Ventes\nX;0.000000001",
        "Mois;Ventes;Coûts\nX;1;\nY;70;1",
        "Mois;Ventes\n;1",
    ],
)
def test_ambiguous_or_incomplete_data_never_become_zeros(rows):
    with pytest.raises(ValueError):
        _csv(rows)


def test_supported_limits_and_default_short_group():
    assert _csv("Mois;Ventes\n" + "J;1\n" * 10_000)["total"] == 10_000
    with pytest.raises(ValueError, match="10,000"):
        _csv("Mois;Ventes\n" + "J;1\n" * 10_001, lang="en")
    many = "Date;Équipe;Ventes\n" + "".join(f"J{i};Nord;1\n" for i in range(25))
    assert _csv(many)["group"] == "Équipe"
    with pytest.raises(ValueError, match="24"):
        _csv(many, group="Date")


def test_reject_bad_archives_invalid_column_and_binary_csv_in_public_language():
    raw = _book([["Agence", "Ventes"], ["Nord", 3]])
    dtd = _replace(raw, "xl/workbook.xml", b"<workbook", b"<!DOCTYPE workbook><workbook")
    with pytest.raises(ValueError, match="Cannot read"):
        analyze("secret.xlsx", dtd, lang="en")
    with pytest.raises(ValueError):
        analyze("bad.csv", raw)
    with pytest.raises(ValueError):
        analyze("bad.xlsm", raw)
    with pytest.raises(ValueError, match="grouping"):
        analyze("ventes.xlsx", raw, group="Unknown", lang="en")
    with pytest.raises(ValueError, match="numériques"):
        analyze("ventes.xlsx", raw, cost="Ventes")


@pytest.mark.parametrize(
    "rows",
    [
        "Month;Sales (€);Costs ($)\nJune;30;22",
        "Mois;Ventes (EUR);Coûts (€)\nJuin;3 $;2",
        "Mois;Ratio (%)\nJuin;40",
        "Mois;Ventes\nJuin;1€3",
    ],
)
def test_refuse_non_additive_metrics_and_unit_conflicts(rows):
    with pytest.raises(ValueError, match="numériques"):
        _csv(rows)


def test_csv_windows_encoding_and_negative_accounting_amounts():
    raw = "sep=;\r\nÉquipe;Ventes (€)\r\nÎle;12,40 €\r\nRégion;(0,40)\r\n".encode("cp1252")
    result = analyze("suivi.csv", raw)
    assert result["total"] == 12 and result["items"][1]["value"] == -0.4


def test_wrong_declared_type_or_active_file_is_not_treated_as_plain_data():
    raw = _book([["Mois", "Ventes"], ["Mai", 20]])
    active = _replace(raw, "[Content_Types].xml", b"spreadsheetml.sheet.main", b"ms-excel.sheet.macroEnabled.main")
    with pytest.raises(ValueError, match="sans macros"):
        analyze("ventes.xlsx", active)
