"""Parity of the large XLSX data grid and the complete workbook, using the real local API."""

import base64
import datetime as dt
import hashlib
import io
import zipfile

import openpyxl
import pytest
from fastapi.testclient import TestClient
from openpyxl.styles import Font, PatternFill
from openpyxl.utils.datetime import CALENDAR_MAC_1904

from birds.web import workbook_window as grid
from birds.web.server import create_app
from birds.web.settings import Settings


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(Settings(demo_delay=0, signing_secret=b"x" * 32, signing="configured", rate_limit=0))) as c:
        yield c


def save(wb):
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


@pytest.fixture(scope="module")
def large():
    wb = openpyxl.Workbook()
    wb.epoch = CALENDAR_MAC_1904
    ws = wb.active
    ws.title = "Suivi"
    ws.freeze_panes = "B2"
    ws.column_dimensions["A"].width = 22.75
    ws.append(["Date", "Montant", "Référence", "Actif"])
    ws["A1"].font = Font(bold=True, color="002266")
    for r in range(2, 1402):
        token = base64.b64encode(hashlib.shake_256(str(r).encode()).digest(260)).decode()
        ws.append([dt.date(2023, 10, 4) + dt.timedelta(days=r), r / 10, token, False])
        ws.cell(r, 1).number_format = "dd/mm/yyyy"
        ws.cell(r, 2).number_format = '#,##0.00 "€"'
    ws["E1400"] = 0
    ws["F1401"] = False
    ws["H1402"] = ""
    ws["I1403"].fill = PatternFill("solid", fgColor="EFAB00")
    ws["X20000"].number_format = "0.00%"
    ws.row_dimensions[22000].height = 30
    content = save(wb)
    assert len(content) >= grid.MIN_FILE
    return content


def body(content, **opts):
    return {"name": "suivi.xlsx", "content": base64.b64encode(content).decode(), "encoding": "base64",
            "sheet": "Suivi", **opts}


def post(client, route, payload):
    response = client.post("/api/workbook/" + route, json=payload)
    assert response.status_code == 200, response.text[:300]
    return response.json()


@pytest.mark.parametrize(("r0", "r1", "lang"), [(1, 25, "fr"), (1375, 1510, "en"), (300, 990, "fr")])
def test_open_and_scroll_match_the_full_view(client, large, r0, r1, lang):
    payload = body(large, r0=r0, r1=r1, lang=lang)
    full = post(client, "open", payload)
    quick = post(client, "open", {**payload, "quick": True})
    rows = post(client, "rows", payload)
    assert quick["quick"] is True and "audit" not in quick and "audit" in full
    assert quick["version"] == full["version"] == rows["version"] == 1
    assert quick["window"] == full["window"] == rows["window"]
    actual, expected = quick["sheets"][0], full["sheets"][0]
    assert actual == {**expected, "headers": {}, "region": None}
    assert actual["used"] == 1401 and actual["cols"] == 12 and actual["freeze"] == {"r": 1, "c": 1}
    if r0 == 1:
        assert quick["window"]["rows"][1]["cells"][0][1] == "06/10/2023"
    if r0 == 1375:
        assert [1403, 9, {"bg": "#EFAB00"}] in quick["window"]["styles"]
        assert quick["window"]["r1"] == 1421
    if r0 == 300:
        assert quick["window"]["r1"] == 799


def test_dimensions_ignore_trailing_empty_cells_and_empty_rows(large, tmp_path):
    path = tmp_path / "suivi.xlsx"
    path.write_bytes(large)
    st = grid.read(path, 1, 10)
    sheet = st.book.sheets[0]
    assert (sheet.max_row, sheet.max_col) == (1401, 6)
    assert all(r <= 10 for r, _ in st.wb.active._cells)


def test_shared_strings_include_an_empty_entry_beyond_the_values(client, large):
    # Excel uses shared strings whereas openpyxl writes inline strings.
    data = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(large)) as src, zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as out:
        for name in src.namelist():
            content = src.read(name)
            if name == "[Content_Types].xml":
                override = (b'<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-'
                            b'officedocument.spreadsheetml.sharedStrings+xml"/>')
                content = content.replace(b"</Types>", override + b"</Types>")
            if name == "xl/_rels/workbook.xml.rels":
                rel = (b'<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                       b'sharedStrings" Target="sharedStrings.xml" Id="rIdS"/>')
                content = content.replace(b"</Relationships>", rel + b"</Relationships>")
            if name == grid._SHEET:
                content = content.replace(b't="inlineStr"><is><t>Date</t></is>', b't="s"><v>0</v>')
                content = content.replace(b'r="H1402" t="inlineStr"></c>', b'r="H1402" t="s"><v>1</v></c>')
                assert b'<v>1</v></c></row><row r="1403"' in content
            out.writestr(name, content)
        out.writestr(grid._STRINGS, b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                     b'<si><t>Jour</t></si><si><t></t></si></sst>')
    payload = body(data.getvalue(), r1=5)
    quick = post(client, "open", {**payload, "quick": True})
    full = post(client, "open", payload)
    assert quick["quick"] and quick["window"] == full["window"]
    assert full["window"]["rows"][0]["cells"][0][1] == "Jour"
    assert quick["sheets"][0]["used"] == full["sheets"][0]["used"] == 1401


@pytest.mark.parametrize("kind", ["hidden_formula", "second_sheet", "merged"])
def test_any_dependency_outside_the_window_requires_full_open(client, large, kind):
    wb = openpyxl.load_workbook(io.BytesIO(large))
    ws = wb.active
    if kind == "hidden_formula":
        ws["A22000"] = "=B2+1"
        ws.row_dimensions[22000].hidden = True
    elif kind == "second_sheet":
        wb.create_sheet("Autre").sheet_state = "hidden"
    else:
        ws.merge_cells("J700:K700")
    payload = body(save(wb), r0=1, r1=10, quick=True)
    data = post(client, "open", payload)
    assert not data.get("quick") and "audit" in data
    if kind == "hidden_formula":
        assert data["stats"]["formulas"] == 1
        rows = post(client, "rows", {**payload, "r0": 22000, "r1": 22000})
        assert "f" in rows["window"]["rows"][0]["cells"][0][2]
    elif kind == "second_sheet":
        assert len(data["sheets"]) == 2 and data["sheets"][1]["hidden"]


def test_apply_preview_replay_and_export_never_use_a_partial_file(client, large, monkeypatch):
    def no_window(*a):
        pytest.fail("The partial grid must never be used for a change or for export")

    monkeypatch.setattr(grid, "read", no_window)
    data = body(large, r0=1, r1=10, quick=True)
    edit = {"ops": [{"op": "set_values", "range": "Suivi!B1401", "values": [[77]]}]}
    preview = post(client, "apply", {**data, "patch": edit, "dry_run": True})
    applied = post(client, "apply", {**data, "patch": edit})
    assert preview["ok"] and applied["ok"]
    data.update(patches=[applied["patch"]], r0=1401, r1=1401)
    reopened = post(client, "open", data)
    assert not reopened.get("quick") and reopened["version"] == 2
    assert post(client, "rows", data)["window"] == reopened["window"]
    exported = client.post("/api/workbook/export", json=data)
    assert exported.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(exported.content)).active
    assert ws["B1401"].value == 77 and ws["B2"].value == 0.2
    assert ws["X20000"].number_format == "0.00%"


@pytest.mark.parametrize("part", [grid._SHEET, "xl/styles.xml", "xl/workbook.xml"])
def test_office_xml_declarations_rejected_before_parsing(client, large, part, monkeypatch):
    data = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(large)) as src, zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as out:
        for name in src.namelist():
            content = src.read(name)
            if name == part:
                content = b'<!DOCTYPE test [<!ENTITY x "unwanted">]>' + content
            out.writestr(name, content)
    monkeypatch.setattr(openpyxl, "load_workbook", lambda *a, **kw: pytest.fail("unsafe XML reached openpyxl"))
    reply = client.post("/api/workbook/open", json=body(data.getvalue(), quick=True))
    assert reply.status_code == 422 and reply.json()["detail"]["code"] == "workbook_unreadable"


@pytest.fixture(scope="module")
def dense():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Suivi"
    ws.freeze_panes = "B2"
    ws.append(["Date", "Région", "Actif", "CA (€)"])
    for i in range(500):
        ws.append([dt.date(2026, 1, 1) + dt.timedelta(days=i), "Paris & Lyon", False, i / 10])
    return save(wb)


@pytest.mark.parametrize(("r0", "r1"), [(1, 10), (250, 259), (495, 509)])
def test_dense_slice_keeps_coordinates_formats_and_last_row(client, dense, monkeypatch, r0, r1):
    monkeypatch.setattr(grid, "MIN_FILE", 0)
    with zipfile.ZipFile(io.BytesIO(dense)) as archive:
        xml = archive.read(grid._SHEET)
    clipped = grid._compact_dense(xml, r0, r1, 10_000)
    assert len(clipped) < len(xml) // 10
    assert b'<row r="1">' in clipped and b'<row r="501">' in clipped
    payload = body(dense, r0=r0, r1=r1)
    full = post(client, "open", payload)
    quick = post(client, "open", {**payload, "quick": True})
    assert quick["quick"] is True and quick["sheets"][0]["used"] == 501
    assert quick["window"] == full["window"] == post(client, "rows", payload)["window"]


def test_dense_scan_checks_omitted_rows_and_rejects_bad_xml(dense, tmp_path, monkeypatch):
    monkeypatch.setattr(grid, "MIN_FILE", 0)
    with zipfile.ZipFile(io.BytesIO(dense)) as archive:
        xml = archive.read(grid._SHEET)
        assert grid._compact_dense(xml, 1, 10, 2003) == xml  # full area is 501 * 4
        for bad in (xml.replace(b"A1:D501", b"A1:D500"), xml.replace(b'r="A300"', b'r="A299"'),
                    xml.replace(b'r="C300"', b'r="D300"'), xml.replace(b'<row r="300">', b'<row r="301">')):
            assert bad != xml and grid._compact_dense(bad, 1, 10, 10_000) == bad
        # The value is far outside the viewport. It must still be parsed and rejected.
        malformed = xml.replace(b'<v>29.8</v>', b'<v>&invalid;</v>')
        assert malformed != xml
        path = tmp_path / "invalid.xlsx"
        with zipfile.ZipFile(path, "w") as out:
            for part in archive.namelist():
                out.writestr(part, malformed if part == grid._SHEET else archive.read(part))
    assert grid.read(path, 1, 10) is None
