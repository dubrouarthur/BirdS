"""make_deck `add`: one slide added to a delivered deck without retyping its script (production, 16/12/2026: « ajoute
un graphique des commandes par région » rewrote the whole script and ended on a syntax error, nothing delivered)."""

import io
from pathlib import Path

import pytest
from pptx import Presentation

from birds.harness import deckcode, guard
from tests.fixtures.local_runner import office_runner
from tests.test_deckcode import SCRIPT, _ctx, _Run

cfg = office_runner

ORDERS = 'd.chart("Commandes par région", "bar", ["Ouest", "Sud", "Est", "Nord"], {"Commandes": [1350, 1120, 980, 640]})'


def _calls(code):
    return [line.split("(")[0] for line in code.splitlines() if line.startswith("d.")]


def test_new_lines_go_before_the_closing_slide_by_default():
    code = deckcode._insert(SCRIPT, ORDERS)
    assert _calls(code) == ["d.cover", "d.big_number", "d.kpis", "d.chart", "d.steps", "d.two_columns", "d.chart",
                            "d.closing", "d.save"]
    assert code.replace(ORDERS + "\n", "") == SCRIPT  # nothing of the delivered script is retyped


def test_after_slide_places_the_block_and_drops_what_the_model_repeats():
    sent = "```python\nfrom birddeck import Deck\n" + ORDERS + "\nd.save()\n```"
    code = deckcode._insert(SCRIPT, sent, 2)
    assert _calls(code)[:4] == ["d.cover", "d.big_number", "d.chart", "d.kpis"]
    assert code.count("d.save()") == 1 and code.count("from birddeck import Deck") == 1
    # a slide number past the end, or the closing slide's own: before the closing slide, never after it
    for after in (40, 8, 7):
        assert _calls(deckcode._insert(SCRIPT, ORDERS, after))[-3:] == ["d.chart", "d.closing", "d.save"]


def test_an_unknown_title_or_a_repeated_closing_never_gives_two_endings():
    """Review 16/12/2026: a slide placed after the closing one, a second closing slide."""
    manifest = {"slides": [{"title": t} for t in ("a", "b", "Titre qui n'est pas dans le script", "d", "e")]}
    code = deckcode._insert(SCRIPT, ORDERS + '\nd.closing("Fin")\nd.save()', 3, manifest)
    assert _calls(code)[-3:] == ["d.chart", "d.closing", "d.save"] and _calls(code).count("d.closing") == 1
    in_function = "from birddeck import Deck\ndef build():\n    d = Deck('T')\n    d.cover('T', 's')\n    d.save()\nbuild()\n"
    with pytest.raises(guard.ToolError, match="send the whole `code`"):
        deckcode._insert(in_function, ORDERS)


def test_slide_numbers_follow_the_delivered_slides_when_a_list_spans_two():
    manifest = {"slides": [{"title": t} for t in (
        "Résultats du trimestre", "Un trimestre record", "Les indicateurs clés", "Les indicateurs clés (suite)",
        "Le CA progresse", "Objectifs 2027", "Ce qui a porté le trimestre", "À retenir")]}
    code = deckcode._insert(SCRIPT, ORDERS, 5, manifest)
    calls = _calls(code)
    assert calls[calls.index("d.steps") - 1] == "d.chart" and calls[calls.index("d.steps") - 2] == "d.chart"


@pytest.mark.parametrize(("sent", "said"), [
    ('d.chart("Commandes", "bar", [', "add: syntax error line 1"),
    ("print('rien')", "add: give the new slide as d.<layout>"),
    ('d.cover(kicker="x")', "add: give the new slide as d.<layout>"),
])
def test_a_block_that_is_no_slide_is_refused_with_an_example(sent, said):
    with pytest.raises(guard.ToolError) as refused:
        deckcode._insert(SCRIPT, sent)
    assert said in str(refused.value)


def test_schema_and_context_offer_add():
    props = deckcode.schema()["function"]["parameters"]["properties"]
    assert props["add"]["type"] == "string" and props["after_slide"]["type"] == "integer"
    assert "`add`" in deckcode.GUIDE
    assert "add" in deckcode.CONTEXT["fr"] and "after_slide" in deckcode.CONTEXT["en"]


def test_a_chart_slide_is_added_as_the_next_version_and_the_other_slides_stay(cfg, tmp_path):
    ctx = _ctx(cfg, tmp_path)
    deckcode.run(None, {"code": SCRIPT}, _Run(), ctx)
    name = Path(ctx.files[0]).name
    before = [s.shapes.title.text_frame.text for s in Presentation(io.BytesIO((tmp_path / ctx.files[0]).read_bytes())).slides]
    ctx2 = _ctx(cfg, tmp_path, "ajoute un graphique des commandes par région")
    ctx2.deck_native = True
    text = deckcode.run(None, {"path": name, "add": ORDERS, "after_slide": 4}, _Run(), ctx2)
    assert "version 2" in text and ctx2.files[0].endswith("-v2.pptx")
    deck = Presentation(io.BytesIO((tmp_path / ctx2.files[0]).read_bytes()))
    titles = [s.shapes.title.text_frame.text for s in deck.slides]
    assert titles == [*before[:4], "Commandes par région", *before[4:]]
    charts = [sh.chart for sh in deck.slides[4].shapes if getattr(sh, "has_chart", False) and sh.has_chart]
    assert len(charts) == 1
    assert list(charts[0].plots[0].categories) == ["Ouest", "Sud", "Est", "Nord"]
    assert list(charts[0].plots[0].series[0].values) == [1350, 1120, 980, 640]
    # without path, the conversation's newest deck is the one meant
    ctx3 = _ctx(cfg, tmp_path, "ajoute un tableau des régions")
    ctx3.deck_native = True
    text = deckcode.run(None, {"add": 'd.table("Régions", ["Région", "Commandes"], [["Ouest", "1 350"], ["Nord", "640"]])'},
                        _Run(), ctx3)
    assert "version 3" in text
