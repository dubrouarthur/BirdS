"""KPI imports preserve totals, use whole inputs and never evaluate user-supplied expressions."""

import io
import zipfile
from datetime import date, timedelta
from pathlib import Path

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
    assert _csv("Mois;Ventes\n" + "J;1\n" * 50_000)["total"] == 50_000
    with pytest.raises(ValueError, match="50,000"):
        _csv("Mois;Ventes\n" + "J;1\n" * 50_001, lang="en")
    many = "Date;Équipe;Ventes\n" + "".join(f"J{i};Nord;1\n" for i in range(25))
    assert _csv(many)["group"] == "Équipe"
    data = _csv(many, group="Date")
    assert len(data["items"]) == 24 and data["items"][-1]["label"] == "Autres (2)"
    assert sum(row["value"] for row in data["items"]) == data["total"] == 25
    assert data["warnings"]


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


def test_titles_spacers_duplicate_and_long_headers_round_trip():
    long = "Montant des ventes pour la région " + "nord" * 20
    raw = (
        "Rapport annuel;;;;;\n\nMois;Ventes;;Ventes;;" + long + "\nMai;45;;8;1;50\nJuin;20;;10;2;53\nTotal;65;;18;3;103"
    ).encode()
    result = analyze("ventes.csv", raw)
    assert result["columns"][:4] == ["Mois", "Ventes", "Ventes (2)", "Colonne 5"]
    assert max(map(len, result["columns"])) == 80
    assert result["total"] == 65 and result["rows"] == 2
    assert any("ligne 3" in msg for msg in result["warnings"])
    for name, total in zip(result["columns"][2:], [18, 3, 103], strict=True):
        assert analyze("ventes.csv", raw, value=name)["total"] == total
    assert _csv("A;A\nX;1")["columns"] == ["A", "A (2)"]
    assert _csv("A;;B\nX;1;2", lang="en")["columns"] == ["A", "Column 2", "B"]


def test_pick_data_over_a_nonnumeric_cover_and_exclude_hidden_tabs():
    b = openpyxl.Workbook()
    b.active.title = "Summary"
    b.active.append(["Company", "Reports"])
    b.active.append(["North", "Distribution"])
    s = b.create_sheet("Orders")
    s.append(["2026", "", ""])
    s.append([])
    s.append(["Month", "Region", "Sales", "Target"])
    s.append(["Jan", "A", 120, 100])
    s.append(["Feb", "A", 10, 20])
    b.copy_worksheet(s).sheet_state = "hidden"
    out = io.BytesIO()
    b.save(out)
    result = analyze("orders.xlsx", out.getvalue(), lang="en")
    assert result["sheet"] == "Orders" and result["sheets"] == ["Summary", "Orders"]
    assert result["total"] == 130 and result["total_target"] == 120
    assert "row 3" in result["warnings"][0]


def test_actual_exports_with_merged_headers_or_repeated_rows_and_accounting_refunds():
    def fixture(name, **opts):
        return analyze(name, (Path(__file__).parent / "fixtures" / "data" / name).read_bytes(), **opts)

    merged = fixture("budget_fusion.xlsx")
    assert merged["group"] == "Service" and merged["value"] == "Réel 2025" and merged["target"] == "Prévu 2025"
    assert merged["total"] == 1395.19 and merged["total_target"] == 1377
    assert fixture("budget_fusion.xlsx", value="Réel 2024")["target"] == "Prévu 2024"
    sales = fixture("export_magasins.csv", value="CA TTC")
    assert sales["total"] == 1533189.39 and sales["rows"] == 144 and "Taux de marge" not in sales["numeric"]
    assert fixture("budget_suivi.xlsx")["total"] == 261464.02


def test_collapsed_groups_never_drop_revenue_cost_or_target():
    data = _csv("Region;Sales;Costs;Target\n" + "".join(f"S{i};{i};1;2\n" for i in range(35)), lang="en")
    assert len(data["items"]) == 24
    assert data["items"][-1] == dict(label="Other (12)", value=66, cost=12, target=24)
    for key in ("value", "cost", "target"):
        assert sum(r[key] for r in data["items"]) == data["total" if key == "value" else "total_" + key]
    assert any("combined" in msg for msg in data["warnings"])


def test_monthly_rollup_of_large_time_series_and_wide_tsv():
    raw = "Date\tRevenue\n" + "".join(f"{date(2026, 1, 1) + timedelta(i)}\t1\n" for i in range(90))
    result = analyze("month.tsv", raw.encode(), lang="en")
    assert [item["value"] for item in result["items"]] == [31, 28, 31]
    assert "month" in result["warnings"][0]
    wide = _csv("Région;" + ";" * 130 + "CA\nSud;" + ";" * 130 + "500")
    assert wide["columns"] == ["Région", "CA"] and wide["total"] == 500


def test_records_are_counted_only_with_explicit_record_ids():
    text = "Order ID;Status\n477;Delivered\n812;Sent\n812;Sent"
    result = _csv(text, lang="en")
    assert result["value"] == "Row count" and result["group"] == "Status" and result["total"] == 3
    assert result["numeric"] == ["Row count"] and result["warnings"]
    assert _csv(text, value=result["value"], group=result["group"], lang="en") == result
    with pytest.raises(ValueError):
        _csv(text, value="Order ID")


@pytest.mark.parametrize(
    "text",
    [
        "Product;Note\nA;hello\nB;world",
        "Order ID;Region;Rate\n8204;A;0.9",
        "Région;Taux de marge;Code postal\nNord;0,12;72000",
        "Ville;Prix moyen\nParis;1000",
        "Department;Average age\nSales;41",
    ],
)
def test_never_sum_an_identifier_or_average_or_turn_prose_into_a_measure(text):
    with pytest.raises(ValueError, match="chat"):
        _csv(text)


def test_mismatched_source_total_triggers_warning_without_inflating_the_report():
    data = _csv("Mois;CA\nJan;0,1\nFév;0,2\nSous-total;0,3\nTotal;0,4")
    assert data["total"] == 0.3 and data["rows"] == 2
    assert any("diffère" in w for w in data["warnings"])


def test_xlsx_without_trailing_header_uses_true_column_position():
    raw = _book([["Titre"], ["Mois"], ["Avril", None, 81], ["Mai", None, 12]])
    result = analyze("test.xlsx", raw)
    assert result["value"] == "Colonne 3" and result["total"] == 93
