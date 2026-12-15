"""A single sales table and an implicit Deck constructor work without a repair loop."""
from __future__ import annotations

import base64
import csv
import io
import zipfile
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook
from pptx import Presentation

from birds.web import kpi_data, kpi_turn


def zipped(*paths):
    raw = io.StringIO()
    writer = csv.writer(raw)
    writer.writerow(["Region", "Country", "Item Type", "Sales Channel", "Order Priority", "Order Date", "Order ID",
                     "Ship Date", "Units Sold", "Unit Price", "Unit Cost", "Total Revenue", "Total Cost", "Total Profit"])
    for i in range(1, 101):
        writer.writerow(["Europe" if i % 2 else "Asia", "Paris", "Food", "Online", "M", "2/2/2010", 100000000 + i,
                         "2/3/2010", i, 17.85, 7.8, f"{i*17.85:.2f}", f"{i*7.8:.2f}", f"{i*10.05:.2f}"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path in paths:
            z.writestr(path, raw.getvalue())
    return buf.getvalue()


def test_kpi_archive_reopens_both_artifacts():
    events = []
    ctx = SimpleNamespace(emit=events.append, max_inline_file_bytes=1_000_000, check=lambda: None)
    attachment = dict(name="archive-4-.zip", content=base64.b64encode(zipped("sales.csv")).decode(),
                      encoding="base64", fresh=True)
    prompt = "Crée un tableau de bord KPI à partir de ce fichier et prépare les diapositives."
    request = SimpleNamespace(messages=[dict(content=prompt)], attachments=[attachment], resume=None,
                              agent_slice=None, agent_plan=None, studio=False, repo=False, images=[],
                              redo=False, agent_notes="", work_steer="")
    assert kpi_turn.try_run(request, ctx)
    assert ctx.local_kpi_only
    slides, book = events[0]["files"]
    deck = Presentation(io.BytesIO(base64.b64decode(slides["data"])))
    assert any(s.has_chart for slide in deck.slides for s in slide.shapes)
    raw = base64.b64decode(book["data"])
    sheet = load_workbook(io.BytesIO(raw), data_only=True).active
    assert sheet["B7"].value == 90142.50
    assert sheet["C7"].value == 39390
    assert sheet["D7"].value == 50752.50
    assert sheet["E7"].value == pytest.approx(50752.50 / 90142.50)
    assert len(sheet._charts) == 1
    assert load_workbook(io.BytesIO(raw)).active["D7"].data_type == "f"
    assert "€" not in events[0]["content"]

    for instruction, ext in (("Crée une présentation KPI à partir de ce fichier.", "pptx"),
                             ("Crée un tableur KPI à partir de ce fichier.", "xlsx"),
                             ("Crée une présentation KPI à partir du tableur.", "pptx")):
        events.clear()
        request.messages = [dict(content=instruction)]
        assert kpi_turn.try_run(request, ctx)
        assert [f["name"] for f in events[0]["files"]] == ["Bird-KPI." + ext]
        if ext == "xlsx":
            assert "présentation" not in events[0]["content"]


@pytest.mark.parametrize("names", [("a.csv", "b.tsv"), ("../sales.csv",), ("inner.zip",), ("/a.csv",)])
def test_bad_sales_archive(names):
    with pytest.raises(kpi_data._Error):
        kpi_data.analyze("data.zip", zipped(*names))


@pytest.mark.parametrize("previous", [None, {"art_version": 8}])
def test_deck_constructor_available_without_explicit_import(tmp_path, monkeypatch, previous):
    from pathlib import Path

    from birds.canvas import birddeck
    from birds.harness import deckcode

    monkeypatch.chdir(tmp_path)
    (tmp_path / "birddeck.py").write_bytes(Path(birddeck.__file__).read_bytes())
    code = 'd = Deck("France et Japon", lang="fr")\nd.cover(kicker="Partenariats")\nd.save()'
    exec(deckcode._runnable(code, previous), {})
    assert len(Presentation(str(tmp_path / "out.pptx")).slides) == 1
