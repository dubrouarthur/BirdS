"""Reopen the actual presentation and its embedded sheet, including untrusted CSV labels."""
from io import BytesIO
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION

from birds.web.kpi_data import analyze
from birds.web.kpi_deck import deck

DEMO = """Mois;Ventes;Coûts;Objectif
Jan;72;50;78
Fév;86;60;82
Mars;80;56;88
Avr;114;74;95
Mai;108;72;105
Juin;140;96;112
"""


def _texts(slide):
    return [s.text.replace("\u00a0", " ") for s in slide.shapes if s.has_text_frame]


def _xlsx(blob):
    with ZipFile(BytesIO(blob)) as file:
        sheet, = [path for path in file.namelist() if path.endswith(".xlsx")]
        return load_workbook(BytesIO(file.read(sheet))).active


def test_close_revenues_have_zero_based_columns_exact_labels_and_an_editable_comparison():
    raw = b"Region;Total Revenue;Total Cost\nEurope;44625;19500\nAsia;45517.5;19890"
    data = analyze("sales.csv", raw)
    blob = deck(data)
    overview, detail = Presentation(BytesIO(blob)).slides
    chart, = [s.chart for s in overview.shapes if s.has_chart]
    assert chart.value_axis.minimum_scale == 0
    assert chart.value_axis.maximum_scale is None
    labels = chart.plots[0].data_labels
    assert labels.show_value and labels.position == XL_LABEL_POSITION.OUTSIDE_END
    assert labels.number_format == "[$-40C]#,##0.0" and not labels.number_format_is_linked
    assert chart.value_axis.tick_labels.number_format == "[$-40C]#,##0"
    assert list(_xlsx(blob).values) == [(None, "Total Revenue"), ("Europe", 44625), ("Asia", 45517.5)]
    assert "« Asia » dépasse « Europe » de 892,5 (+2 %)." in _texts(detail)
    overview, detail = Presentation(BytesIO(deck(data, lang="en"))).slides
    chart, = [s.chart for s in overview.shapes if s.has_chart]
    assert chart.plots[0].data_labels.number_format == "[$-409]#,##0.0"
    assert "“Asia” exceeds “Europe” by 892.5 (+2%)." in _texts(detail)


@pytest.mark.parametrize(("samples", "bounds"), [
    ("A;-44625\nB;-45517.5", (None, 0)),
    ("A;0\nB;0", (0, 1)),
    ("A;-10\nB;12", (None, None)),
    ("A;4;-6\nB;12;-8", (None, None)),
])
def test_columns_cross_at_zero_without_clipping_negative_values_or_targets(samples, bounds):
    headers = "Group;Sales;Target" if samples.splitlines()[0].count(";") == 2 else "Group;Sales"
    data = analyze("sales.csv", (headers + "\n" + samples).encode(), lang="en")
    overview, detail = Presentation(BytesIO(deck(data, lang="en"))).slides
    chart, = [s.chart for s in overview.shapes if s.has_chart]
    axis = chart.value_axis
    assert axis.crosses_at == 0 and (axis.minimum_scale, axis.maximum_scale) == bounds
    assert all(list(s.values) == [r[key] for r in data["items"]]
               for s, key in zip(chart.series, ("value", "target"), strict=False))
    if data["total_target"] is None:
        assert "%" not in "".join(_texts(detail))
    if data["total"] == 0:
        assert "All groups have the same value." in _texts(detail)


def test_group_ties_have_no_fake_winner_in_detail_and_crowded_charts_keep_the_table():
    data = analyze("sales.csv", b"Region;Sales\nA;100\nB;101\nC;101", lang="en")
    _, detail = Presentation(BytesIO(deck(data, lang="en"))).slides
    assert "The gap between the highest and lowest values is 1." in _texts(detail)
    raw = "Region;Sales\n" + "\n".join(f"Site {i};{123456789+i}" for i in range(24))
    overview, first, *_ = Presentation(BytesIO(deck(analyze("sales.csv", raw.encode())))).slides
    chart, = [s.chart for s in overview.shapes if s.has_chart]
    assert not chart.plots[0].has_data_labels
    table, = [s.table for s in first.shapes if s.has_table]
    assert table.cell(1, 1).text == "123\u00a0456\u00a0789"


def test_csv_dashboard_matches_chat_and_contains_native_chart_and_table():
    data = analyze("Ventes.csv", DEMO.encode())
    blob = deck(data)
    prs = Presentation(BytesIO(blob))
    overview, details, review = prs.slides
    assert {"Ventes par mois", "600", "32 %", "107,1 %"} <= set(_texts(overview))
    chart, = [s.chart for s in overview.shapes if s.has_chart]
    assert [s.name for s in chart.series] == ["Ventes", "Objectif"]
    for series, key in zip(chart.series, ("value", "target"), strict=True):
        assert list(series.values) == [x[key] for x in data["items"]]
    assert list(_xlsx(blob).values) == [(None, "Ventes", "Objectif"), *(
        (x["label"], x["value"], x["target"]) for x in data["items"]
    )]
    table, = [s.table for s in details.shapes if s.has_table]
    assert [table.cell(6, i).text for i in range(4)] == ["Juin", "140", "96", "112"]
    assert table.cell(6, 4).text == "125\u00a0%"
    assert {"Revue des écarts", "14", "54", "+40", "2 mois sur 6", "4 mois sur 6", "03  /  03"} <= set(_texts(review))
    variances, = [s.table for s in review.shapes if s.has_table]
    assert [variances.cell(1, i).text for i in range(5)] == ["Mars", "80", "88", "-8", "57,1\u00a0%"]
    assert [variances.cell(2, i).text for i in range(5)] == ["Jan", "72", "78", "-6", "42,9\u00a0%"]
    assert "107.1%" in _texts(Presentation(BytesIO(deck(data, lang="en"))).slides[0])


@pytest.mark.parametrize("samples", ["A;12;12\nB;34;34", "A;12;0\nB;34;12", "A;12;-4\nB;34;12"])
def test_no_variance_slide_if_no_difference_or_one_nonpositive_target(samples):
    data = analyze("report.csv", ("Group;Sales;Target\n" + samples).encode(), lang="en")
    assert len(Presentation(BytesIO(deck(data, lang="en"))).slides) == 2


def test_variance_totals_include_groups_outside_the_five_largest_and_ignore_costs():
    raw = "Group;Sales;Costs;Target\n" + "\n".join(f"{i};{i};500;10" for i in range(1, 13))
    data = analyze("report.csv", raw.encode(), lang="en")
    prs = Presentation(BytesIO(deck(data, lang="en")))
    review = prs.slides[-1]
    assert {"Variance review", "45", "3", "-42", "9 of 12 groups", "04  /  04"} <= set(_texts(review))
    table, = [s.table for s in review.shapes if s.has_table]
    assert len(table.rows) == 6
    assert table.cell(1, 3).text == "-9" and table.cell(1, 4).text == "20%"
    assert table.cell(5, 3).text == "-5"


def test_positive_only_variances_signed_decimal_aggregation_and_stable_ties():
    data = analyze("report.csv", b"Group;Sales;Target\nC;1.5;1\nC;1.6;2\nB;2.1;2\nA;3;3", lang="en")
    review = Presentation(BytesIO(deck(data, lang="en"))).slides[-1]
    assert {"0", "0.2", "+0.2", "Largest amounts above target"} <= set(_texts(review))
    table, = [s.table for s in review.shapes if s.has_table]
    assert [table.cell(i, 0).text for i in (1, 2)] == ["C", "B"]
    assert table.cell(1, 3).text == "+0.1"


def test_neutralize_links_formulas_and_array_formulas_without_changing_text():
    data = analyze("report.csv", b"Group;Sales\nA;4\nB;6\nC;9", lang="en")
    data["value"] = "=SUM(1)"
    strings = ["{=1+1}", "https://example.org", "=A1&1"]
    for row, text in zip(data["items"], strings, strict=True):
        row["label"] = text
    blob = deck(data, lang="en")
    sheet = _xlsx(blob)
    assert sheet["B1"].value == "=SUM(1)"
    assert [sheet.cell(i, 1).value for i in range(2, 5)] == strings
    assert all(cell.data_type != "f" and not cell.hyperlink for row in sheet for cell in row)


def test_negative_or_zero_bases_never_invent_a_ratio():
    data = analyze("Ventes.csv", "Mois;Ventes;Coûts;Objectif\nMars;-40;7;0".encode())
    overview, details = Presentation(BytesIO(deck(data))).slides
    text = _texts(overview)
    assert {"Marge brute", "-47", "Objectif", "0"} <= set(text)
    assert "%" not in " ".join(text)
    table, = [s.table for s in details.shapes if s.has_table]
    assert table.cell(1, 4).text == table.cell(1, 5).text == "—"


def test_group_pagination_preserves_full_labels_and_keeps_figures_inside_slide():
    labels = [f"Région {i:02} " + "W" * 65 for i in range(24)]
    raw = "Zone;Ventes\n" + "\n".join(f"{name};{n}" for n, name in enumerate(labels))
    data = analyze("regions.csv", raw.encode())
    prs = Presentation(BytesIO(deck(data)))
    assert len(prs.slides) == 4
    assert all(name in prs.slides[0].notes_slide.notes_text_frame.text for name in labels)
    for slide in prs.slides:
        for shape in slide.shapes:
            assert 0 <= shape.left <= prs.slide_width - shape.width
            assert 0 <= shape.top <= prs.slide_height - shape.height
    tables = [s.table for page in prs.slides for s in page.shapes if s.has_table]
    assert [int(r.cells[1].text) for table in tables for r in list(table.rows)[1:]] == list(range(24))
    with pytest.raises(ValueError):
        deck({**data, "items": []})


def test_single_group_without_comparators_does_not_repeat_the_same_value():
    data = analyze("report.csv", b"Region;Sales\nSouth;42", lang="en")
    first = Presentation(BytesIO(deck(data, lang="en"))).slides[0]
    assert _texts(first).count("42") == 1
    assert "South" in _texts(first)


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_combined_groups_are_not_ranked_or_compared_as_a_single_group(lang):
    # A +3 and a -3 cancel in the last bar. Even the non-zero first group must
    # not trigger a misleading review that claims to compare all groups.
    samples = [f"S{i};10;2;{9 if i == 0 else 10}" for i in range(23)] + ["X;4;3;1", "Y;6;4;9"]
    src = "Region;Sales;Costs;Target\n" + "\n".join(samples)
    data = analyze("dashboard.csv", src.encode(), lang=lang)
    assert data["combined"] is True
    prs = Presentation(BytesIO(deck(data, lang=lang)))
    assert len(prs.slides) == 4
    texts = _texts(prs.slides[0])
    assert "240" in texts
    assert any(data["items"][-1]["label"] in text for text in texts)
    assert ("can offset" if lang == "en" else "se compenser") in prs.slides[0].notes_slide.notes_text_frame.text
    table, = [s.table for s in prs.slides[-1].shapes if s.has_table]
    assert [table.cell(8, i).text for i in range(1, 6)] == ["10", "7", "10", "—", "—"]
    plain = analyze("data.csv", src.encode(), cost="-", target="-", lang=lang)
    first = Presentation(BytesIO(deck(plain, lang=lang))).slides[0]
    assert not {"Maximum", "Moyenne par groupe", "Group average"} & set(_texts(first))
    assert "23" in _texts(first)


def test_real_other_label_and_calendar_rollup_keep_the_review():
    calendar = "Date;Sales;Target\n" + "\n".join(
        f"2025-{month:02}-{day:02};2;1" for month in (1, 2) for day in range(1, 14))
    for src in ("Region;Sales;Target\nOther (2);10;8\nNorth;1;2", calendar):
        data = analyze("metrics.csv", src.encode(), lang="en")
        assert "combined" not in data
        prs = Presentation(BytesIO(deck(data, lang="en")))
        assert "Variance review" in _texts(prs.slides[-1])
        assert "Group average" in _texts(prs.slides[0])


def test_rent_trend_preserves_the_unit_and_observations_in_an_editable_line_chart():
    title = "Loyer moyen à Paris (€/m²)"
    raw = f"Année;{title}\n2024;26,3\n2022;25,2\n2023;24,2"
    report = analyze("loyers.csv", raw.encode())
    blob = deck(report)
    overview, detail = Presentation(BytesIO(blob)).slides
    texts = _texts(overview)
    assert {title, "2022 – 2024", "Niveau en 2024", "26,3", "+1,1", "+4,4 %"} <= set(texts)
    assert not {"Total", "Moyenne par groupe", "75,7", "Maximum"} & set(texts)
    chart, = [s.chart for s in overview.shapes if s.has_chart]
    assert chart.chart_type == XL_CHART_TYPE.LINE_MARKERS
    assert not chart.series[0].smooth
    assert list(chart.series[0].values) == [25.2, 24.2, 26.3]
    assert list(_xlsx(blob).values) == [(None, title), ("2022", 25.2), ("2023", 24.2), ("2024", 26.3)]
    table, = [s.table for s in detail.shapes if s.has_table]
    assert [[cell.text for cell in row.cells] for row in table.rows] == [
        ["Année", title, "Écart", "Variation relative"],
        ["2022", "25,2", "—", "—"],
        ["2023", "24,2", "-1", "-4\u00a0%"],
        ["2024", "26,3", "+2,1", "+8,7\u00a0%"],
    ]


def test_time_gaps_use_a_real_calendar_axis_without_intermediate_observations():
    data = analyze("index.csv", b"Year;Consumer price index\n2012;100\n2024;98\n2025;91.7", lang="en")
    blob = deck(data, lang="en")
    slide = Presentation(BytesIO(blob)).slides[0]
    assert {"Level in 2025", "91.7", "-8.3", "-8.3%"} <= set(_texts(slide))
    assert "€" not in "".join(_texts(slide))
    assert [(row[0].year, row[1]) for row in list(_xlsx(blob).values)[1:]] == [(2012, 100), (2024, 98), (2025, 91.7)]
    with ZipFile(BytesIO(blob)) as z:
        assert b"<c:dateAx>" in z.read("ppt/charts/chart1.xml")


@pytest.mark.parametrize("base", [-12, 0])
def test_trend_never_divides_by_a_nonpositive_baseline(base):
    report = analyze("loyers.csv", f"Année;Loyer\n2024;{base}\n2025;12".encode())
    overview, detail = Presentation(BytesIO(deck(report))).slides
    assert "%" not in "".join(_texts(overview))
    assert {"Niveau en 2024", "Niveau en 2025", str(base), "12", f"+{12-base}"} <= set(_texts(overview))
    table, = [s.table for s in detail.shapes if s.has_table]
    assert table.cell(2, 3).text == "—"
    with pytest.raises(ValueError):
        deck({**report, "items": report["items"][:1]})


def test_trend_pagination_preserves_changes_across_pages_and_neutralizes_worksheet_formulas():
    raw = "Année;Loyer\n" + "\n".join(f"{2000 + i};{100 + i}" for i in range(24))
    data = analyze("loyers.csv", raw.encode())
    data["value"] = "=SUM(1)"
    blob = deck(data)
    slides = Presentation(BytesIO(blob)).slides
    assert len(slides) == 4 and "01  /  04" in _texts(slides[0])
    tables = [s.table for slide in slides for s in slide.shapes if s.has_table]
    assert [row.cells[0].text for table in tables for row in list(table.rows)[1:]] == [str(2000 + i) for i in range(24)]
    assert tables[1].cell(1, 2).text == tables[2].cell(1, 2).text == "+1"
    assert _xlsx(blob)["B1"].data_type == "s"


def test_paris_rent_pages_balance_the_rows_and_highlight_real_intervals():
    amounts = ("20,3", "20,8", "21,6", "21,4", "22,9", "22,5", "23,1", "23,4", "24,5", "24,8")
    src = "Année;Loyer moyen (€/m²)\n" + "\n".join(f"{2016 + i};{amount}" for i, amount in enumerate(amounts))
    report = analyze("loyers.csv", src.encode())
    report["sheet"] = "Évolution des loyers à Paris"
    overview, first, last = Presentation(BytesIO(deck(report))).slides
    assert report["sheet"] in _texts(overview)
    assert {"Relevés   ·   2016 – 2020", "2019 → 2020", "+1,5   (+7 %)"} <= set(_texts(first))
    assert {"Relevés   ·   2021 – 2025", "2023 → 2024", "+1,1   (+4,7 %)"} <= set(_texts(last))
    tables = [s.table for slide in (first, last) for s in slide.shapes if s.has_table]
    assert [len(table.rows) - 1 for table in tables] == [5, 5]
    assert tables[1].cell(1, 2).text == "-0,4"


def test_annual_highlight_handles_a_drop_between_pages_and_unchanged_series():
    raw = "Year;Rent\n" + "\n".join(f"{2010 + i};{20 if i < 5 else 12}" for i in range(9))
    report = analyze("rent.csv", raw.encode(), lang="en")
    _, first, last = Presentation(BytesIO(deck(report, lang="en"))).slides
    assert "No change between observations" in _texts(first)
    assert {"2014 → 2015", "-8   (-40%)"} <= set(_texts(last))
    assert "Largest change" in _texts(last)


@pytest.mark.parametrize(("length", "sizes"), [(9, [5, 4]), (17, [6, 6, 5]), (24, [8, 8, 8])])
def test_sales_tables_do_not_leave_an_orphan_row(length, sizes):
    src = "Region;Sales\n" + "\n".join(f"Site {i};{i}" for i in range(length))
    slides = Presentation(BytesIO(deck(analyze("data.csv", src.encode(), lang="en"), lang="en"))).slides
    tables = [s.table for slide in slides for s in slide.shapes if s.has_table]
    assert [len(table.rows) - 1 for table in tables] == sizes
    assert [int(r.cells[1].text) for t in tables for r in list(t.rows)[1:]] == list(range(length))
