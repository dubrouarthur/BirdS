"""A period comparison must not silently change a unit, a group or a decimal mark."""
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook
from pptx import Presentation

from birds.web import kpi_compare, kpi_data, kpi_deck


def _xlsx(rows, formats):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    for address, fmt in formats.items():
        book.active[address].number_format = fmt
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def _pair(a, b, lang="fr"):
    def source(name, raw):
        return (name + ".csv", raw.encode()) if isinstance(raw, str) else (name + ".xlsx", raw)

    return kpi_compare.compare([source("baseline", a), source("current", b)], lang=lang)


def test_zeros_in_displayed_codes_survive_a_mixed_join_and_both_native_charts():
    book = _xlsx([["Code", "Ventes"], [1, 100], [1, 20], ["X", 15]], {"A2": "0000", "B3": "0000"})
    comparison = _pair(book, "Code;Ventes\n0001;105\n1;23\nX;15")
    assert comparison["shared"] == 3
    assert [(r["label"], r["delta"]) for r in comparison["items"]] == [("0001", 5), ("1", 3), ("X", 0)]
    sheet = load_workbook(BytesIO(kpi_compare.workbook(comparison, lang="fr")), data_only=True).active
    assert [sheet[f"A{n}"].value for n in (5, 6, 7)] == ["0001", "1", "X"]
    assert [sheet[f"D{n}"].value for n in (5, 6, 7, 8)] == [5, 3, 0, 8]
    pages = Presentation(BytesIO(kpi_deck.deck(comparison, lang="fr"))).slides
    chart, = [shape.chart for shape in pages[0].shapes if shape.has_chart]
    for i, values in enumerate(([100, 20, 15], [105, 23, 15])):
        assert list(chart.series[i].values) == [p.v for p in sheet._charts[0].series[i].val.numRef.numCache.pt] == values


@pytest.mark.parametrize("label", ["France Total", "North Grand Total", "Nord – TOTAL"])
def test_total_suffix_does_not_inflate_the_baseline(label):
    with pytest.raises(kpi_data._Error, match="totaux"):
        _pair(f"Région;Ventes\nNord;10\nSud;30\n{label};40", "Région;Ventes\nNord;15\nSud;32")


@pytest.mark.parametrize("first,second,expected,lang", [
    ("1,3220", "1,030", "2.352", "en"),
    ("1,32200 €", "1,030 €", "2.352", "en"),
    ("1.32200", "1.030", "2.352", "fr"),
    ("1.234,100", "1,030", "1235.13", "en"),
    ("1 234.100", "1.030", "1235.13", "fr"),
    ("1.234.567", "1.030", "1235597", "en"),
    ("1,234,567", "1,030", "1235597", "fr"),
    ("1234,567", "1,030", "1235.597", "en"),
    ("0,123", "1,234", "1.357", "en"),
    ("0.123", "1.234", "1.357", "fr"),
    ("1,234", "1,030", "2.264", "fr"),
    ("1,234", "1,030", "2264", "en"),
])
def test_unambiguous_cells_determine_precision_before_ui_locale(first, second, expected, lang):
    raw = f"Region;Sales\nA;{first}\nB;{second}"
    data = _pair(raw, raw, lang)
    assert data["totals"] == (Decimal(expected),) * 2


@pytest.mark.parametrize("a,b", [
    ("1,234.00\nB;1,234", "1,234\nB;1,234"),
    ("1,234\nB;1,234", "1,234.00\nB;1,234"),
    ("1,234.00\nB;1,234\nC;10,12", "1200"),
])
def test_uncertain_dialect_disagreement_does_not_invent_a_thousandfold_change(a, b):
    with pytest.raises(kpi_data._Error, match="décim"):
        _pair(f"Region;Sales\nA;{a}", f"Region;Sales\nA;{b}")


@pytest.mark.parametrize("fmt,other", [
    ("[$¥-411]#,##0", "10"),
    ("[$CA$-C0C]#,##0", "10 $"),
    ('"CA$"#,##0', "10 $"),
    ("[$AUD-C09]#,##0", "10"),
    ('"₹"#,##0', "10"),
])
def test_foreign_currency_in_a_number_format_is_not_treated_as_bare_or_us_dollars(fmt, other):
    raw = _xlsx([["Zone", "CA"], ["A", 1000]], {"B2": fmt})
    with pytest.raises(kpi_data._Error, match="devise|unités"):
        _pair(raw, f"Zone;CA\nA;{other}")


@pytest.mark.parametrize("fmt,other", [
    ("[$-409]#,##0", "10"),
    ("[$$-409]#,##0", "10 $"),
    ("[$€-40C]#,##0", "10 EUR"),
    ("[$CAD-1009]#,##0", "10 CAD"),
    ('0 "k€"', "10"),
])
def test_compatible_explicit_currency_and_locale_only_formats(fmt, other):
    raw = _xlsx([["Zone", "CA"], ["A", 1000]], {"B2": fmt})
    header = "CA (k€)" if "k€" in fmt else "CA"
    assert _pair(raw, f"Zone;{header}\nA;{other}")["totals"] == (1000, 10)


def test_unsupported_currency_in_metric_header_is_not_a_bare_measure():
    with pytest.raises(kpi_data._Error, match="devise"):
        _pair("Region;Sales (¥)\nA;10", "Region;Sales\nA;20")


def test_each_mixed_but_unambiguous_decimal_cell_keeps_its_own_separator():
    raw = "Region;Sales\nA;1 234,567\nB;1 234.567\nC;1.234.567\nD;1,234,567"
    assert _pair(raw, raw)["totals"] == (Decimal("2471603.134"),) * 2


def test_ambiguous_format_is_flagged_in_each_comparison_slide():
    csv = "Region;Sales\nNorth;1,322\nSouth;1,030"
    result = _pair(csv, csv, lang="en")
    warning, = result["warnings"]
    assert "Ambiguous separators" in warning
    slides = Presentation(BytesIO(kpi_deck.deck(result, lang="en"))).slides
    assert all(warning in slide.notes_slide.notes_text_frame.text for slide in slides)
