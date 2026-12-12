"""Check the exact contents of targeted Office reads, including the public MCP tool schema."""

import hashlib
import re
from io import BytesIO

import pytest
from openpyxl import Workbook
from pptx import Presentation

from birds.canvas import officemap
from birds.engine import catalog, execute
from birds.harness import agentfirst, guard, repair
from birds.harness.tools import files
from tests.test_engine_execute import fresh, world
from tests.test_office_edit_tools import ctx_for, pptx_bytes, xlsx_bytes


def test_targeting_skips_deck_wide_scan_and_keeps_real_ids_and_notes(monkeypatch):
    data = pptx_bytes()
    full = officemap.outline(data, "plan.pptx")
    monkeypatch.setattr(officemap, "bird_look", lambda _: pytest.fail("unnecessary palette scan"))
    page = officemap.outline(data, "plan.pptx", slide=3, limit=2)
    assert page["items"] == [it for it in full["items"] if it["id"].split(".")[0] == "s3"]
    assert page["next"] == 2 and "next page: start=2" in page["text"]
    rest = officemap.outline(data, "plan.pptx", slide=3, start=page["next"])
    assert "[s3.notes] notes: Insister sur le budget" in rest["text"]
    assert "Plants" in rest["text"] and "end of the slide" in rest["text"]
    with pytest.raises(ValueError, match="from 1 to 3"):
        officemap.outline(data, "plan.pptx", slide=4)


@pytest.mark.parametrize(("path", "make", "target", "included", "outside"), [
    ("plan.pptx", pptx_bytes, {"slide": 3}, "[s3.notes] notes: Insister sur le budget", "Plan stratégique"),
    ("ventes.xlsx", xlsx_bytes, {"sheet": "Ventes", "range": "B3:C3"}, "[Ventes!B3] 2000", "Janvier"),
])
def test_read_only_mcp_attachment_can_target_without_obtaining_write_access(path, make, target, included, outside):
    store, ex, token, rec = world(["read_file"], "Lis la sélection.")
    before = ex.tools(rec)
    assert "slide" not in catalog.find(before, "read_attachment").schema["properties"]
    data = make()
    rec = execute.attach(store, rec, path, data)
    after = ex.tools(rec)
    assert [t.name for t in after] == [t.name for t in before]
    reader = catalog.find(after, "read_attachment")
    assert reader.read_only and set(target) <= reader.schema["properties"].keys()
    result = ex.call(rec, "read_attachment", {"path": path, **target}, "focused")
    assert result.status == "done" and included in result.text and outside not in result.text
    revision = "base_revision=v1-" + hashlib.sha256(data).hexdigest()
    assert revision in result.text
    full = ex.call(fresh(store, token), "read_attachment", {"path": path}, "full")
    assert outside in full.text and revision in full.text and len(full.text) > len(result.text)


@pytest.mark.parametrize("focus", [
    {"range": "B3"}, {"sheet": "Ventes"}, {"sheet": "Ventes", "range": "B3", "slide": 1},
    {"slide": 0}, {"slide": False}, {"slide": None}, {"slide": 1.5}, {"slide": 1, "pages": "1"},
])
def test_bad_target_never_silently_discloses_the_full_map_or_leaks_into_next_call(tmp_path, focus):
    ctx = ctx_for(tmp_path)
    (tmp_path / "plan.pptx").write_bytes(pptx_bytes())
    args = agentfirst.take_extra("read_file", {"path": "plan.pptx", **focus}, ctx)
    with pytest.raises(guard.ToolError):
        files.read_file(args, ctx)
    assert not ctx.read_start and not ctx.read_focus
    # A rejected call may also fail validation before reaching the tool.
    agentfirst.take_extra("read_file", {"start": 2, "slide": 3}, ctx)
    args = agentfirst.take_extra("read_file", {"path": "plan.pptx"}, ctx)
    assert "Plan stratégique" in files.read_file(args, ctx)


def test_sheet_spaces_in_consecutive_calls_are_significant():
    def key(name):
        return repair.canonical("read_file", {"path": "Ventes.xlsx", "sheet": name, "range": "B2"})

    assert len({key("A B"), key("A  B"), key(" A B")}) == 3


def _read_until(data, name, target, required):
    """Include the real MCP framing and every page needed to see the last requested item."""
    rel = ".bird_made/0001/" + name
    store, ex, token, rec = world(["read_file"], "Lis la sélection.", mode="work-docs", web="off",
                                  context={"office_revision": rel})
    rec = execute.attach(store, rec, rel, data)
    start, size = 0, 0
    for call in range(1, 10):
        out = ex.call(rec, "read_attachment", {"path": name, "start": start, **target}, f"read{call}")
        assert out.status == "done" and "base_revision=v1-" + hashlib.sha256(data).hexdigest() in out.text
        size += len(out.text)
        if required in out.text:
            return size, call
        cursor = re.search(r"next page: start=(\d+)", out.text)
        assert cursor and int(cursor[1]) > start
        start = int(cursor[1])
        rec = fresh(store, token)
    pytest.fail("the requested content was never reached")


@pytest.mark.parametrize("ext", ["pptx", "xlsx"])
def test_target_read_volume(ext):
    buf = BytesIO()
    if ext == "pptx":
        deck = Presentation()
        for n in range(1, 13):
            slide = deck.slides.add_slide(deck.slide_layouts[1])
            slide.shapes.title.text = f"Point de vente {n} · Résultats trimestriels"
            slide.placeholders[1].text = (
                f"Le volume progresse de {n} unités par rapport au trimestre précédent.\n"
                "Les ventes en boutique restent la première source de revenus.\n"
                "Il reste à valider les objectifs du prochain trimestre avec les équipes."
            )
            slide.notes_slide.notes_text_frame.text = f"Revoir les résultats du point de vente {n} avec la direction."
        deck.save(buf)
        target, required = {"slide": 12}, "Revoir les résultats du point de vente 12"
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "Ventes"
        ws.append(["Produit", "Quantité", "Prix unitaire", "Total"])
        for n in range(2, 121):
            ws.append([f"Produit {n}", n, 5, f"=B{n}*C{n}"])
        wb.save(buf)
        target, required = {"sheet": "Ventes", "range": "B118:D120"}, "=B120*C120 (= 600)"
    name = "Bilan." + ext
    full, reads = _read_until(buf.getvalue(), name, {}, required)
    scoped, count = _read_until(buf.getvalue(), name, target, required)
    print(f"{ext}: {full} chars in {reads} call(s), targeted {scoped} chars in {count} call(s)")
    assert count == 1 and scoped < full / 3
