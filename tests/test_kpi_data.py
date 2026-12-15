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
    with pytest.raises(ValueError, match="Plusieurs feuilles"):
        fixture("budget_suivi.xlsx")
    assert fixture("budget_suivi.xlsx", sheet="Réalisé")["total"] == 261464.02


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


def test_sales_with_typographic_apostrophe_take_priority_over_order_counts():
    report = _csv("Mois;Commandes;Chiffre d’affaires (€);Coûts (€)\nJan;15;2000;1200")
    assert report["value"] == "Chiffre d’affaires (€)"
    assert (report["total"], report["total_cost"]) == (2000, 1200)


@pytest.mark.parametrize(
    "headers,body",
    [
        ("Site;Visites;Coûts", "A;230;50\nB;150;90"),
        ("Service;Montant;Dépenses", "A;120;-45\nB;45;-20"),
        ("Site;Gross margin;Expenses", "East;0.25;200"),
    ],
)
def test_no_auto_margin_for_counts_profit_or_signed_debits(headers, body):
    report = _csv(headers + "\n" + body, lang="en")
    assert report["cost"] == "" and report["total_cost"] is None
    assert all(item["cost"] is None for item in report["items"])
    assert any("Margin not calculated" in w for w in report["warnings"])


def test_avoid_sign_inversions_and_goals_in_different_units():
    with pytest.raises(ValueError, match="négatifs"):
        _csv("Site;Ventes;Dépenses\nLyon;250;-85", cost="Dépenses")
    report = _csv("Agence;Visites;Budget (€)\nLyon;125;4500")
    assert report["total"] == 125 and report["total_target"] is None
    assert any("monétaire" in w for w in report["warnings"])


def test_percentages_in_optional_columns_never_become_additive_metrics():
    report = _csv("Site;CA;Coût (%);Objectif;Coût par clic\nFrance;251;14;55%;0,90")
    assert report["numeric"] == ["CA"] and report["total"] == 251
    assert report["total_cost"] is report["total_target"] is None
    raw = _book([["Site", "Revenue", "Costs"], ["West", 120, 0.15]])
    book = openpyxl.load_workbook(io.BytesIO(raw))
    book.active["C2"].number_format = "0.00%"
    out = io.BytesIO()
    book.save(out)
    report = analyze("forecast.xlsx", out.getvalue(), lang="en")
    assert report["numeric"] == ["Revenue"] and report["total_cost"] is None


def test_decimal_with_leading_zero_cannot_be_a_thousands_group():
    assert _csv("Site;Ventes\nA;0.123\nB;-0.015")["total"] == 0.108
    assert _csv("Site;Sales\nA;0,123\nB;(0,015)", lang="en")["total"] == 0.108
    assert _csv("Site;Ventes\nA;0.123\nB;1.234")["total"] == 1.357
    assert _csv("Site;Sales\nA;0,123\nB;1,234", lang="en")["total"] == 1.357


def test_month_labels_across_years_stay_distinct_also_on_export():
    src = "Mois;Année;CA\nJan;2025;8\nJan;2026;12\nJan;2025;2"
    report = _csv(src)
    assert [(i["label"], i["value"]) for i in report["items"]] == [("Jan 2025", 10), ("Jan 2026", 12)]
    assert report == _csv(src, group="Mois", value="CA")
    orders = _csv("Order Date;Product;Units\n20250101;Red;8\n20250102;Blue;4", lang="en")
    assert orders["numeric"] == ["Units"] and orders["total"] == 12


def test_named_subtotals_and_corroborated_total_are_excluded_once():
    report = _csv(
        "Ville;CA;Coûts\nLyon;21;5\nSous-total Lyon;21;5\nParis;18;7\nParis Subtotal;18;7\nTotal France;39;12"
    )
    assert (report["rows"], report["total"], report["total_cost"]) == (2, 39, 12)
    assert len(report["warnings"]) == 1
    assert _csv("Société;Montant\nA;100\nTotal Energies;200")["total"] == 300
    assert _csv("Entreprise;Année;CA\nAcme;2026;100\nTotal Énergies;2026;40")["total"] == 140


def test_currency_columns_and_scale_must_agree():
    assert _csv("Ville;CA (k€);Coûts (kEUR)\nBrest;10;6")["total_cost"] == 6
    assert _csv("Site;CA (€);Devise\nA;100;EUR\nB;200;€")["total"] == 300
    with pytest.raises(ValueError, match="numériques"):
        _csv("Ville;CA (k€);Coûts (€)\nBrest;10;6000")
    with pytest.raises(ValueError, match="devise"):
        _csv("Société;CA;Devise\nA;100;EUR\nB;200;USD")
    with pytest.raises(ValueError, match="currency"):
        _csv("Region;Revenue ($);Currency\nA;100;EUR", lang="en")


def test_currency_in_excel_cell_format_is_respected_without_converting_the_number():
    book = openpyxl.Workbook()
    book.active.append(["Region", "Revenue", "Costs"])
    book.active.append(["East", 1.234, 0.5])
    book.active["B2"].number_format = "[$€-40C] #,##0.000"
    book.active["C2"].number_format = '"€"0.00'
    out = io.BytesIO()
    book.save(out)
    assert analyze("data.xlsx", out.getvalue())["total"] == 1.234
    book.active["C2"].number_format = "[$$-409] #,##0.00"
    out = io.BytesIO()
    book.save(out)
    with pytest.raises(ValueError, match="numériques"):
        analyze("data.xlsx", out.getvalue())


def test_headerless_rent_history_uses_the_sheet_title_and_never_sums_levels():
    book = openpyxl.Workbook()
    book.active.title = "Accueil"
    book.active.append(["Données", "Notes"])
    book.active.append(["Logement", "Documentation"])
    sheet = book.create_sheet("Évolution des loyers à Paris")
    for i in reversed(range(10)):
        sheet.append([2016 + i, (203 + i) / 10])
    raw = io.BytesIO()
    book.save(raw)
    report = analyze("paris.xlsx", raw.getvalue())
    assert report["trend"] is True and report["rows"] == 10
    assert report["value"] == report["sheet"] == "Évolution des loyers à Paris"
    assert report["group"] == "Année" and report["numeric"] == [report["value"]]
    assert report["columns"] == ["Année", report["value"]]
    assert report["items"][0] == {"label": "2016", "value": 20.3, "target": None, "cost": None}
    assert report["items"][-1]["label"] == "2025" and report["items"][-1]["value"] == 21.2
    assert report["cost"] == report["target"] == ""
    assert report["total"] is report["total_cost"] is report["total_target"] is None
    assert report == analyze(
        "paris.xlsx", raw.getvalue(), sheet=report["sheet"], group="Année", value=report["value"], cost="-", target="-"
    )


def test_rent_history_preserves_explicit_headers_and_skips_a_trailing_source():
    raw = _book(
        [
            ["Évolution des loyers à Paris"],
            [],
            [None, "Année", None, "Loyer moyen (€/m²)", "Variation (%)"],
            [None, 2020, None, "20,30 €/m²", None],
            [None, 2021, None, "20,50 €/m²", 0.98],
            [],
            [None, "Source : observatoire local, relevé 2021"],
        ]
    )
    report = analyze("loyers.xlsx", raw)
    assert report["trend"] and report["numeric"] == ["Loyer moyen (€/m²)"] and "unit" not in report
    assert report["rows"] == 2 and [r["value"] for r in report["items"]] == [20.3, 20.5]
    assert any("source" in msg for msg in report["warnings"])
    assert any("ligne 3" in msg for msg in report["warnings"])


def test_annual_index_and_unit_price_are_sorted_but_sales_remain_additive():
    report = _csv("Year;Consumer price index\n2024;100.4\n2023;99.5\nSource: local survey", lang="en")
    assert report["trend"] and [r["label"] for r in report["items"]] == ["2023", "2024"]
    assert report["total"] is None
    mixed = "Année;Prix unitaire;Ventes;Coûts\n2024;1,20;320;155\n2025;1,80;340;182"
    sales = _csv(mixed)
    assert "trend" not in sales and sales["total"] == 660 and sales["total_cost"] == 337
    price = _csv(mixed, value="Prix unitaire")
    assert price["trend"] and price["total"] is price["total_cost"] is None
    assert [r["value"] for r in price["items"]] == [1.2, 1.8]
    with pytest.raises(ValueError, match="devise"):
        _csv("Année;Prix unitaire;Devise\n2024;1,20;EUR\n2025;1,80;USD")


@pytest.mark.parametrize(
    "rows",
    [
        "2024;20",
        "2024;20\n2024;24",
        "2024;20\n;24",
        "2024;20\n2025;",
        "2024;20 €\n2025;22 $",
        "2024;20\nSource: note\n2025;22",
        "\n".join(f"{1990 + i};20" for i in range(25)),
    ],
)
def test_never_sum_or_drop_incompatible_observations(rows):
    with pytest.raises(ValueError):
        _csv("Année;Loyer moyen\n" + rows)


def _paris_book(header, body, formats):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Évolution des loyers à Paris"
    sheet.append(header)
    for row in body:
        sheet.append(row)
    for cell, fmt in formats.items():
        sheet[cell].number_format = fmt
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_generic_annual_value_with_an_extra_percentage_is_not_summed():
    rows = [[2016, 20.345, None], [2017, 20.7, 0.01745]]
    for formats in ({}, {"B2": '0.0 "€/m²"', "B3": '0.0 "€/m²"', "C3": "0.00%"}):
        raw = _paris_book(["Année", "Valeur", "Variation (%)"], rows, formats)
        report = analyze("paris.xlsx", raw)
        assert report["trend"] and report["total"] is None
        assert report["numeric"] == ["Valeur"]
        assert [i["value"] for i in report["items"]] == [20.345, 20.7]
        assert report.get("unit") == ("€/m²" if formats else None)
    report = _csv("Évolution des loyers à Paris;;\nAnnée;Valeur;Variation (%)\n2016;20,3;\n2017;20,7;1,97")
    assert report["trend"] and report["total"] is None


def test_annual_location_selected_from_title_with_formatted_area_units():
    fmt = '0.0 "€/m²"'
    raw = _paris_book(
        ["Année", "Île-de-France", "Paris"],
        [[2016, 18.4, 20.3], [2017, 19, 20.7]],
        dict.fromkeys(("B2", "B3", "C2", "C3"), fmt),
    )
    report = analyze("paris.xlsx", raw)
    assert report["trend"] and report["total"] is None and report["value"] == "Paris"
    assert [i["value"] for i in report["items"]] == [20.3, 20.7]
    alternate = analyze("paris.xlsx", raw, value="Île-de-France")
    assert [i["value"] for i in alternate["items"]] == [18.4, 19]
    for formats in ({}, dict.fromkeys(("B2", "B3", "C2", "C3"), fmt)):
        generic = _paris_book(
            ["Année", "Île-de-France", "Valeur"],
            [[2016, 18.4, 20.3], [2017, 19, 20.7]],
            formats,
        )
        report = analyze("paris.xlsx", generic)
        assert report["trend"] and report["total"] is None and report["value"] == "Valeur"
        assert [i["value"] for i in report["items"]] == [20.3, 20.7]


def test_ambiguous_levels_require_selection_and_annual_sales_keep_their_own_totals():
    src = "Year;Unit price;Price index\n2016;3;98\n2017;5;100"
    with pytest.raises(ValueError, match="Several annual series"):
        _csv(src, lang="en")
    assert _csv(src, value="Unit price")["items"][1]["value"] == 5
    raw = _paris_book(["Année", "Ventes", "Coûts"], [[2016, 250, 120], [2017, 230, 80]], {})
    sales = analyze("paris.xlsx", raw)
    assert "trend" not in sales and sales["total"] == 480 and sales["total_cost"] == 200


def test_amount_per_square_metre_and_absolute_currency_are_not_comparable():
    assert _csv("Année;Loyer\n2016;20,3 €/m²\n2017;21 €/m2")["unit"] == "€/m²"
    assert _csv("Year;Rent\n2016;20.3 /m²\n2017;21 /m2", lang="en")["unit"] == "per m²"
    with pytest.raises(ValueError, match="par m²"):
        _csv("Année;Loyer moyen\n2016;20,3 €/m²\n2017;1 100 €")
    raw = _paris_book(["Année", "Valeur"], [[2016, 20.3], [2017, 1100]], {"B2": '0.0 "€/m²"', "B3": '0.0 "€"'})
    with pytest.raises(ValueError, match="per m²"):
        analyze("paris.xlsx", raw, lang="en")


def test_end_label_must_match_all_measures_before_excluding_a_named_total():
    prefix = "Ville;CA;Coûts\nLyon;21;5\nParis;18;7\n"
    result = _csv(prefix + "France Total;39;12")
    assert (result["rows"], result["total"], result["total_cost"]) == (2, 39, 12)
    assert _csv(prefix + "SARL Total;39;10")["total"] == 78
    assert _csv(prefix + "SARL Total;25;12")["total"] == 64


def test_amounts_and_total_share_context_and_surface_any_locale_assumption():
    def sales(values):
        return _csv("Region;Sales\n" + values, lang="en")

    for example in ("A;1,3220\nB;1,030\nTotal;2,352", "A;1,322\nB;1,030\nTotal;2,3520"):
        result = sales(example)
        assert result["total"] == 2.352 and result["warnings"] == ["Bird excluded one total row."]
    result = sales("A;1,322\nB;1,030")
    assert result["total"] == 2352 and "Ambiguous separators" in result["warnings"][0]
    result = sales("A;1,322\nB;1,030\nTotal;2,0000")
    assert result["total"] == 2352 and "differs" in result["warnings"][-1]


def test_subtotals_for_contiguous_groups_and_integer_total_evidence():
    report = _csv("Region;Sales\nNorth;45\nNorth;55\nNorth Total;100\nSouth;60\nTotal South;60\nTotal;160")
    assert report["rows"] == 3 and report["total"] == 160
    report = _csv("Région;Ventes\nNorth;1,234\nSouth;2,451\nFrance Total;3685")
    assert report["rows"] == 2 and report["total"] == 3685
    assert report["warnings"] == ["Bird a exclu une ligne de total."]
    result = _csv("Année;Loyer moyen\n2024;1,234\n2025;1,256")
    assert result["trend"] and "Séparateurs ambigus" in result["warnings"][0]


@pytest.mark.parametrize("value", ["EUR 175", "175 CAD", "=100+75", "175 CHF"])
def test_multiple_data_sheets_include_text_amounts_and_formulas(value):
    book = openpyxl.Workbook()
    book.active.append(["Région", "Ventes"])
    book.active.append(["Lyon", 99999])
    sales = book.create_sheet("Ventes")
    sales.append(["Région", "Ventes"])
    sales.append(["Paris", value])
    raw = io.BytesIO()
    book.save(raw)
    with pytest.raises(ValueError, match="Plusieurs feuilles"):
        analyze("test.xlsx", raw.getvalue())
    if value.startswith("="):
        with pytest.raises(ValueError, match="formule"):
            analyze("test.xlsx", raw.getvalue(), sheet="Ventes")
    else:
        assert analyze("test.xlsx", raw.getvalue(), sheet="Ventes")["total"] == 175


@pytest.mark.parametrize("hidden", ["row", "column"])
def test_single_import_never_adds_hidden_records(hidden):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Région", "Ventes"])
    sheet.append(["Paris", 185])
    sheet.append(["Annulé", 99999])
    if hidden == "row":
        sheet.row_dimensions[3].hidden = True
    else:
        sheet.column_dimensions["B"].hidden = True
    book.create_sheet(" ").append(["Autre"])
    raw = io.BytesIO()
    book.save(raw)
    with pytest.raises(ValueError, match="masquées"):
        analyze("test.xlsx", raw.getvalue(), sheet=sheet.title)


@pytest.mark.parametrize("name", ["Réalisé", "Revenus TTC"])
def test_currency_guard_for_nonstandard_measures(name):
    raw = f"Mois;Prévu;{name};Devise\n2025-12;120;100;EUR\n2026-01;100;110;USD"
    with pytest.raises(ValueError, match="devise"):
        _csv(raw)
    assert _csv(raw.replace("USD", "EUR"))["total"] == 210
