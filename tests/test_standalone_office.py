"""Offline checks on saved files, with no credential, endpoint or web application."""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import zipfile
from io import BytesIO

import pytest
from docx import Document
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from pptx import Presentation

from birds import office_check
from birds.harness import deckcode, doccode


def _xlsx():
    book = Workbook()
    sheet = book.active
    sheet.title = "PRIVATE-KPI"
    sheet["A1"], sheet["A2"] = 0, 7
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=1, min_row=1, max_row=2))
    sheet.add_chart(chart, "B1")
    book.create_sheet("Data")["A1"] = "=1+2"
    data = BytesIO()
    book.save(data)
    return data.getvalue()


def _run(capsys, path, *args, code="ok"):
    before = path.read_bytes() if path.is_file() else None
    status = office_check.main([str(path), *args])
    captured = capsys.readouterr()
    assert not captured.err
    assert "PRIVATE" not in captured.out
    entry = json.loads(captured.out)
    assert status == int(code != "ok")
    assert entry["code"] == code and entry["ok"] == (status == 0)
    if before is not None:
        assert path.read_bytes() == before


def test_workbook_contract_on_disk(tmp_path, capsys, monkeypatch):
    def offline(*args):
        pytest.fail("No network access permitted")

    monkeypatch.setattr(socket.socket, "connect", offline)
    path = tmp_path / "PRIVATE.XLSX"
    path.write_bytes(_xlsx())
    _run(capsys, path, "--sheet", "PRIVATE-KPI", "--sheet", "Data", "--charts", "1")
    _run(capsys, path, "--sheet", "PRIVATE-MISSING", code="incomplete")
    _run(capsys, path, "--charts", "2", code="incomplete")
    # A weaker user-supplied minimum must not override a missing native chart on a specific sheet.
    plan = {"sheets": [{"name": "Data", "blocks": [{"kind": "chart"}]}]}
    path.write_bytes(doccode.embed(_xlsx(), "raise SystemExit(90)", plan, "xlsx"))
    _run(capsys, path, "--charts", "0", code="incomplete")


@pytest.mark.parametrize("ext", ["xlsx", "docx", "pptx"])
def test_empty_body(tmp_path, capsys, ext):
    path = tmp_path / f"PRIVATE.{ext}"
    obj = {"xlsx": Workbook, "docx": Document, "pptx": Presentation}[ext]()
    if ext == "pptx":
        obj.slides.add_slide(obj.slide_layouts[6])
    if ext == "docx":
        obj.sections[0].header.paragraphs[0].text = "PRIVATE"
    obj.save(path)
    _run(capsys, path, code="empty")


def test_docx_and_pptx(tmp_path, capsys):
    path = tmp_path / "PRIVATE.docx"
    doc = Document()
    doc.add_paragraph("PRIVATE")
    doc.save(path)
    _run(capsys, path)
    path = tmp_path / "PRIVATE.pptx"
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = "PRIVATE"
    deck.save(path)
    _run(capsys, path)
    path.write_bytes(deckcode.embed(path.read_bytes(), "raise SystemExit(90)", {"slides": [{}, {}]}))
    _run(capsys, path, code="incomplete")


@pytest.mark.parametrize(("part", "body", "code"), [
    ("xl/vbaProject.bin", b"PRIVATE", "refused"),
    ("xl/PRIVATE.rels", b'<Relationships><Relationship Type="image" TargetMode="External" '
                        b'Target="https://PRIVATE.invalid/"/></Relationships>', "refused"),
    ("xl/worksheets/other.xml", b'<worksheet><mergeCell ref="A1:XFD1048576"/></worksheet>', "unreadable"),
    ("PRIVATE.xml", b'<!DOCTYPE test><test/>', "refused"),
])
def test_refuse_before_reader(tmp_path, capsys, monkeypatch, part, body, code):
    path = tmp_path / "PRIVATE.xlsx"
    path.write_bytes(_xlsx())
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr(part, body)
    monkeypatch.setattr(office_check.office_evidence, "content_issue", lambda *a, **k: pytest.fail("reader called"))
    _run(capsys, path, code=code)


def test_bad_files_limits_and_local_paths(tmp_path, capsys, monkeypatch):
    path = tmp_path / "PRIVATE.xlsx"
    _run(capsys, path, code="unreadable")
    path.write_bytes(b"PRIVATE")
    _run(capsys, path, code="unreadable")
    path.write_bytes(_xlsx())
    alias = tmp_path / "link.xlsx"
    alias.symlink_to(path)
    _run(capsys, alias, code="unreadable")
    monkeypatch.setattr(office_check, "MAX_FILE", 40)
    _run(capsys, path, code="unreadable")


@pytest.mark.parametrize("args", [
    ["PRIVATE.xlsx", "--charts", "-1"], ["PRIVATE.xlsx", "--charts", "PRIVATE"],
    ["PRIVATE.docx", "--charts", "0"], ["PRIVATE.pptx", "--sheet", "Data"], ["PRIVATE.pdf"],
])
def test_bad_arguments_are_private(capsys, args):
    with pytest.raises(SystemExit) as exc:
        office_check.main(args)
    assert exc.value.code == 2
    assert "PRIVATE" not in capsys.readouterr().err


def test_module_entrypoint(tmp_path):
    path = tmp_path / "PRIVATE.xlsx"
    path.write_bytes(_xlsx())
    result = subprocess.run(
        [sys.executable, "-B", "-m", "birds.office_check", str(path), "--charts", "1"],
        capture_output=True, timeout=30, check=True,
    )
    assert json.loads(result.stdout)["ok"] and not result.stderr
