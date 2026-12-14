"""Reopen the actual presentation and its embedded sheet, including untrusted CSV labels."""
from io import BytesIO
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from pptx import Presentation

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
