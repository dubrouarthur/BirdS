"""Round-trip record counts, native tables, sources and notes on multi-slide layouts."""

import pytest
from pptx import Presentation

from birds.canvas.birddeck import Deck, DeckError

MESSAGE = "Réexaminer les prévisions en avril"
NOTE = "À présenter au comité en mars."
SOURCE = "Données régionales"
TITLE = "Ouverture des agences"


def build(folder, layout, n):
    deck = Deck(TITLE, folder=str(folder))
    deck.cover()
    labels = [f"Agence {i:02d}" for i in range(1, n + 1)]
    kw = dict(notes=NOTE, source=SOURCE)
    if layout == "table":
        deck.table(TITLE, ["Nom", "Rang"], [[label, i] for i, label in enumerate(labels)], message=MESSAGE, **kw)
    elif layout == "compare":
        deck.compare(TITLE, ["Mai", "Juin"], [[label, i, i + 1] for i, label in enumerate(labels)], message=MESSAGE, **kw)
    elif layout == "timeline":
        deck.timeline(TITLE, [(str(2000 + i), label) for i, label in enumerate(labels)], **kw)
    elif layout == "steps":
        deck.steps(TITLE, labels, message=MESSAGE, **kw)
    elif layout == "closing":
        deck.closing(TITLE, labels, call=MESSAGE, **kw)
    else:
        deck.kpis(TITLE, [(str(i + 1), label) for i, label in enumerate(labels)], message=MESSAGE, **kw)
    deck.save(sources_slide=False)
    return deck, labels


@pytest.mark.parametrize(
    "layout,n",
    [("kpis", 9), ("table", 17), ("table", 7), ("compare", 13), ("timeline", 13), ("steps", 11), ("closing", 9)],
)
def test_balanced_continuations_keep_native_content_in_order(tmp_path, layout, n):
    deck, labels = build(tmp_path, layout, n)
    slides = list(Presentation(tmp_path / "out.pptx").slides)[1:]
    assert len(slides) == (2 if n == 7 else 3)
    assert not deck.slides[1].get("continuation") and all(p["continuation"] for p in deck.slides[2:])
    received = []
    counts = []
    for i, slide in enumerate(slides):
        assert slide.shapes.title.text == TITLE
        notes = slide.notes_slide.notes_text_frame.text
        assert (NOTE in notes) == (i == 0) and SOURCE in notes
        text = [shape.text for shape in slide.shapes if shape.has_text_frame]
        assert text.count(MESSAGE) == int(layout != "timeline" and i == len(slides) - 1)
        assert any(SOURCE in s for s in text)
        if layout in ("compare", "table"):
            (grid,) = [s.table for s in slide.shapes if s.has_table]
            headers = [c.text for c in grid.rows[0].cells]
            assert headers == (["Nom", "Rang"] if layout == "table" else ["", "Mai", "Juin"])
            page = [row.cells[0].text for row in list(grid.rows)[1:]]
        else:
            page = [s for s in text if s in labels]
        assert len(page) >= 2
        counts.append(len(page))
        received.extend(page)
    assert max(counts) - min(counts) <= 1
    assert received == labels
    if layout in ("steps", "closing"):
        role = "index" if layout == "closing" else "step-number"
        numbers = [int(b["text"]) for s in deck.slides[1:] for b in s["boxes"] if b["role"] == role]
        assert numbers == list(range(1, n + 1))


def test_wrapped_rows_are_measured_before_breaking_a_table(tmp_path):
    deck = Deck(TITLE, folder=str(tmp_path))
    deck.cover()
    rows = [[f"Agence {i}", "Le service assure le suivi de la demande tout au long du mois. " * 3]
            for i in range(6)]
    deck.table(TITLE, ["Nom", "Mission"], rows, message=MESSAGE)
    deck.save()
    assert len(deck.slides) >= 3
    assert sum(len(s["data"]) for s in deck.slides[1:]) == len(rows)
    for slide in deck.slides[1:]:
        table = next(b for b in slide["boxes"] if b["role"] == "table")
        assert table["pt"] >= 14 and table["y"] + table["h"] < 6.9


def test_safety_limit_never_publishes_a_truncated_deck(tmp_path):
    with pytest.raises(DeckError, match="30 content slides"):
        build(tmp_path, "table", 241)
    assert not (tmp_path / "out.pptx").exists()
