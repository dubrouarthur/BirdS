"""Small, self-contained workbook fixtures for the agent's targeted range reader."""

import io
import zipfile

import pytest
from openpyxl import Workbook

from birds.canvas import office_range

NAME = "L'été à Lyon"


def _file(wb):
    stream = io.BytesIO()
    wb.save(stream)
    return stream.getvalue()


@pytest.fixture
def book():
    wb = Workbook()
    wb.active.title = "Confidentiel"
    wb.active["A1"] = "Données privées"
    ws = wb.create_sheet(NAME)
    ws["A1"] = "Hors plage"
    ws["B2"], ws["C2"], ws["D2"] = 0, False, "  deux  espaces\net une ligne  "
    ws["B3"], ws["C3"], ws["D3"] = 12.3456789, "=SUM(B2:B3)", "=B2*2"
    ws["B4"] = "=valeur littérale"
    ws["B4"].data_type = "s"
    ws["C4"] = "=UNKNOWN_METHOD(42)"
    ws["E2"] = "Exclu"
    return _file(wb)


def _rewrite(data, *, cache=False, large=False, merge=False):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dest:
        for name in src.namelist():
            part = src.read(name)
            if name == "xl/worksheets/sheet2.xml":
                if cache:
                    part = part.replace(b"</f><v></v>", b"</f><v>0</v>", 1)
                if merge:
                    part = part.replace(b"</sheetData>", b'</sheetData><mergeCells>'
                                        b'<mergeCell ref="A50:XFD1048576"/></mergeCells>')
            dest.writestr(name, part)
        if large:
            dest.writestr("xl/media/item", b"x" * 2_100_000)
    return out.getvalue()


def test_exact_sheet_window_literal_data_and_trailing_blanks(book):
    result = office_range.outline(book, NAME, "$b$2:D5")
    assert result["lines"] == len(result["items"]) == 12 and result["next"] is None
    assert result["kind"] == "xlsx" and len(result["text"].splitlines()) == 12
    assert not any(term in str(result) for term in ("Confidentiel", "privées", "Hors plage", "Exclu"))
    assert "['L''été à Lyon'!B2] 0" in result["text"]
    assert "['L''été à Lyon'!C2] FALSE" in result["text"]
    assert '"  deux  espaces\\net une ligne  "' in result["text"]
    assert 'B4] "=valeur littérale"' in result["text"]
    assert result["text"].endswith("D5] (empty)")
    assert result["text"].count("(empty)") == 4


def test_compute_only_missing_values_and_do_not_return_dependencies(book):
    result = office_range.outline(book, NAME, "C3:D3")
    assert "=SUM(B2:B3) (= 12.3456789) [recalculé]" in result["text"]
    assert "=B2*2 (= 0) [recalculé]" in result["text"] and "B3]" not in result["text"]
    result = office_range.outline(book, NAME, "C4")
    assert "UNKNOWN_METHOD(42) (sans valeur en cache)" in result["text"]


def test_cached_zero_wins_over_different_computed_value(book, monkeypatch):
    monkeypatch.setattr(office_range, "_engine", lambda *_: pytest.fail("unexpected recalculation"))
    result = office_range.outline(_rewrite(book, cache=True), NAME, "C3")
    assert result["text"] == "['L''été à Lyon'!C3] =SUM(B2:B3) (= 0) [cache]"


@pytest.mark.parametrize("reason", ["large", "merge"])
def test_do_not_expand_large_inputs_to_compute_a_missing_value(book, reason, monkeypatch):
    original = office_range.load_workbook

    def stream_only(*args, **kwargs):
        if not kwargs.get("read_only"):
            pytest.fail("unexpected materialization of a large workbook")
        return original(*args, **kwargs)

    monkeypatch.setattr(office_range, "load_workbook", stream_only)
    result = office_range.outline(_rewrite(book, **{reason: True}), NAME, "C3")
    assert "=SUM(B2:B3) (sans valeur en cache)" in result["text"]


def test_maximum_corner_and_500_cells_including_empty(book):
    wb = Workbook()
    wb.active["XFD1048576"] = "Fin"
    result = office_range.outline(_file(wb), "Sheet", "XFD1048576")
    assert result["text"] == '[Sheet!XFD1048576] "Fin"'
    result = office_range.outline(book, NAME, "AA1:AT25")
    assert result["lines"] == 500 and result["next"] == 400
    assert "start=400" in result["text"]
    end = office_range.outline(book, NAME, "AA1:AT25", start=result["next"])
    assert end["next"] is None and end["text"].endswith("AT25] (empty)")


def test_paging_never_repeats_a_cell_or_loses_next_after_long_value():
    wb = Workbook()
    wb.active["A1"] = "x" * 12000
    wb.active["A2"] = "Deuxième"
    data = _file(wb)
    short = office_range.outline(data, "Sheet", "A1:B5", max_chars=32)
    assert short["next"] == 1 and len(short["text"]) <= 32 and "start=1" in short["text"]
    start, seen = 0, []
    while start is not None:
        result = office_range.outline(data, "Sheet", "A1:B5", start=start, max_chars=64)
        assert len(result["text"]) <= 64
        if start == 0:
            assert "…\n… next page: start=1" in result["text"]
        if start == 1:
            assert "Deuxième" in result["text"]
        seen.extend(line.split("]")[0] for line in result["text"].splitlines() if line.startswith("["))
        assert result["next"] is None or start < result["next"] < 10
        start = result["next"]
    assert seen == [f"[Sheet!{col}{r}" for r in range(1, 6) for col in "AB"]


@pytest.mark.parametrize("sheet", ["", "  ", "autre", "L'été à LYON", None])
def test_sheet_name_is_required_and_must_match_exactly(book, sheet):
    with pytest.raises(ValueError, match="worksheet"):
        office_range.outline(book, sheet, "A1")


@pytest.mark.parametrize("address", ["A", "B:C", "", "2:4", "A0", "B2:A1", "Sheet!A2", "A1,B2", "XFE1", "A1048577"])
def test_invalid_coordinates_rejected_before_parsing(address):
    with pytest.raises(ValueError, match="A1"):
        office_range.outline(b"", NAME, address)


@pytest.mark.parametrize("address", ["A1:A501", "A1:Z20", "A1:XFD1048576"])
def test_range_bound_is_inclusive_and_precedes_open(address):
    with pytest.raises(ValueError, match="500"):
        office_range.outline(b"", NAME, address)


def test_invalid_and_overcompressed_zips_are_refused():
    with pytest.raises(ValueError, match="BadZipFile"):
        office_range.outline(b"not a workbook", NAME, "A1")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", b" " * 2_100_000)
    with pytest.raises(ValueError, match="decompressed"):
        office_range.outline(out.getvalue(), NAME, "A1")
