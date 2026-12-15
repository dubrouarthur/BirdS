"""One quarterly correction in chat must agree in the table, plot and embedded workbook."""

import io
import re
from types import SimpleNamespace

import pytest
from lxml import etree as ET
from openpyxl import load_workbook
from pptx import Presentation

from birds.canvas import officemap, pptx_charts
from birds.canvas.birddeck import Deck
from birds.harness import deckcode, guard, officetools
from birds.harness.config import Config, Context
from tests.test_native_chart_copy import BOOK, CHART
from tests.test_native_chart_edit import _chart
from tests.test_native_slides import _package, _parts


@pytest.fixture(scope="module")
def original(tmp_path_factory):
    root = tmp_path_factory.mktemp("chart")
    d = Deck("Pilotage", folder=str(root))
    d.cover()
    d.chart("Ventes", "column", ["T1", "T2", "T3", "T4"],
            {"Ventes": [120000, 135000, 160000, 195000], "Objectif": [110000, 150000, 155000, 185000]},
            unit="€ HT")
    d.save(sources_slide=False)
    raw = (root / "out.pptx").read_bytes()
    return deckcode.embed(raw, "never run this", {"fp": deckcode.fingerprint(raw)})


def _assert_updated(raw, expected=145000):
    data = _parts(raw)
    sheet = load_workbook(io.BytesIO(data[BOOK])).active
    assert sheet["B3"].value == expected and sheet["C3"].value == 150000
    chart, = (shape.chart for shape in Presentation(io.BytesIO(raw)).slides[1].shapes if shape.has_chart)
    assert chart.series[0].values == (120000, expected, 160000, 195000)
    assert chart.series[1].values == (110000, 150000, 155000, 185000)
    native = _chart(raw)
    assert native["chartEditable"] and native["chart"]["unit"] == "€ HT"
    assert native["chart"]["dataTable"] and native["chart"]["series"][0]["values"][1] == expected
    assert deckcode.embedded(raw) is None


def _script(raw, *, cell=None, cache=None):
    parts = _parts(raw)
    if cell is not None:  # As in production: openpyxl saves inline strings instead of shared strings.
        book = load_workbook(io.BytesIO(parts[BOOK]))
        book.active["B3"] = cell
        f = io.BytesIO()
        book.save(f)
        parts[BOOK] = f.getvalue()
    if cache is not None:
        chart = ET.fromstring(parts[CHART])
        chart.find(".//{*}ser/{*}val/{*}numRef/{*}numCache/{*}pt[@idx='1']/{*}v").text = str(cache)
        parts[CHART] = ET.tostring(chart)
    return _package(parts)


def test_typed_chart_edit_works_without_a_script_and_updates_the_change_report(tmp_path, original):
    path = tmp_path / "Pilotage.pptx"
    path.write_bytes(original)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    outline = officetools.read_map(ctx, path, 1, {1: path}, focus={"slide": 2})
    key = re.search(r"\[(s2\.\d+!B3)\] Ventes · T2 = 135000", outline)[1]
    result = officetools.edit(None, {"path": path.name, "operations": [
        {"op": "set_value", "id": key, "value": 145000},
        {"op": "set_text", "id": "s2.notes", "text": "Bilan révisé."},
    ]}, SimpleNamespace(lang="fr", flagged=False), ctx)
    assert "Ventes · T2 = 135000" in result and "Ventes · T2 = 145000" in result
    assert path.read_bytes() == original
    revised = (tmp_path / "bird_out" / "Pilotage-v2.pptx").read_bytes()
    _assert_updated(revised)
    assert Presentation(io.BytesIO(revised)).slides[1].notes_slide.notes_text_frame.text == "Bilan révisé."


@pytest.mark.parametrize("changed", ["cell", "cache"])
def test_one_sided_script_update_checked_before_publication(tmp_path, original, changed):
    src = tmp_path / "Pilotage.pptx"
    src.write_bytes(original)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    edited = _script(original, **{changed: 145000})
    assert not _chart(edited).get("chartEditable")  # Do not let an ordinary open guess which side to trust.
    entry, text = officetools.deliver(ctx, src, 1, {1: src}, original, edited, [], "script", "fr")
    assert entry["delivered"] and entry["report"]["counts"] == {"changed": 1, "added": 0, "removed": 0}
    assert "Ventes · T2 = 145000" in text
    revised = (tmp_path / entry["path"]).read_bytes()
    _assert_updated(revised)
    if changed == "cell":
        assert _parts(revised)[BOOK] == _parts(edited)[BOOK]
    assert pptx_charts.reconcile(original, revised) == revised


def test_script_with_conflicting_edits_cannot_publish(tmp_path, original):
    src = tmp_path / "Pilotage.pptx"
    src.write_bytes(original)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    edited = _script(original, cell=145000, cache=140000)
    with pytest.raises(guard.ToolError, match="conflicting changes"):
        officetools.deliver(ctx, src, 1, {1: src}, original, edited, [], "script", "fr")
    assert not ctx.files and src.read_bytes() == original


@pytest.mark.parametrize("value", ["=1+1", None, True, 10**13, -2])
def test_bad_value_cannot_change_a_chart(original, value):
    oid, = pptx_charts.values(original)
    revised, log = officemap.apply(original, "Pilotage.pptx", [
        {"op": "set_value", "id": f"{oid}!B3", "value": value}
    ])
    assert revised is None and "axis limits" in log[-1]


def test_numerically_equal_rewrite_does_not_create_a_version(original):
    out = _script(original, cell=135000)
    assert pptx_charts.reconcile(original, out) == out
    assert officemap.report(original, out, "Pilotage.pptx")["same"]


def test_stale_input_is_not_silently_modified(original):
    bad = _script(original, cell=125000)
    assert not pptx_charts.values(bad)
    assert "set_value" not in officemap.outline(bad, "Pilotage.pptx")["text"]
    assert _chart(original)["chartEditable"]


def test_unrelated_title_edit_keeps_a_preexisting_disagreement(original):
    stale = _script(original, cell=145000)
    deck = Presentation(io.BytesIO(stale))
    title = next(shape for shape in deck.slides[0].shapes if shape.has_text_frame and shape.text == "Pilotage")
    title.text = "Pilotage révisé"
    buf = io.BytesIO()
    deck.save(buf)
    after = buf.getvalue()
    assert pptx_charts.reconcile(stale, after) == after
    assert not pptx_charts.values(after)
    assert not officemap.report(stale, after, "Pilotage.pptx")["same"]


@pytest.mark.parametrize("changes", [{"cell": 146000}, {"cache": 136000}, {"cell": 147000, "cache": 136000}])
def test_preexisting_disagreement_does_not_authorise_a_new_one(original, changes):
    stale = _script(original, cell=145000)
    with pytest.raises(ValueError, match="conflicting changes"):
        pptx_charts.reconcile(stale, _script(stale, **changes))


@pytest.mark.parametrize("changes", [{"cell": -2}, {"cache": -2}, {"cell": -2, "cache": -2}])
def test_script_cannot_move_a_value_below_the_visible_axis(original, changes):
    with pytest.raises(ValueError, match="axis limits"):
        pptx_charts.reconcile(original, _script(original, **changes))
