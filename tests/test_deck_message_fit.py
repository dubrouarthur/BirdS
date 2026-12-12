"""Full-width table recommendations stay editable and readable at presentation size."""

import pytest
from pptx import Presentation

from birds.canvas import birddeck


def _report(folder, layout, message):
    deck = birddeck.Deck("Bilan commercial", folder=str(folder))
    deck.cover()
    rows = [["Visites", 56, 68], ["Demandes", 15, 20]]
    if layout == "table":
        deck.table("Suivi des clients", ["Indicateur", "T2", "T3"], rows, message=message)
    else:
        deck.compare("Suivi des clients", ["T2", "T3"], rows, message=message)
    deck.save()


@pytest.mark.parametrize("layout", ["table", "compare"])
def test_full_width_recommendation_fits_in_two_lines(tmp_path, layout):
    message = ("Au quatrième trimestre, renforcer les visites des clients réguliers et faire le point "
               "chaque vendredi sur les demandes en attente avec les équipes commerciales.")
    assert len(message.split()) == 24
    _report(tmp_path, layout, message)
    slide = Presentation(tmp_path / "out.pptx").slides[1]
    table = next(s for s in slide.shapes if s.has_table)
    box = next(s for s in slide.shapes if s.has_text_frame and s.text == message)
    size = box.text_frame.paragraphs[0].runs[0].font.size.pt
    assert size >= 20
    assert box.top >= table.top + table.height
    assert birddeck.text_height([message], box.width.inches, size, True) <= box.height.inches


@pytest.mark.parametrize("layout", ["table", "compare"])
def test_same_word_count_still_fails_if_too_wide(tmp_path, layout):
    message = " ".join(["renouvellements"] * 24)
    with pytest.raises(birddeck.DeckError, match="message text .* does not fit .* at 20 pt"):
        _report(tmp_path, layout, message)
    assert not (tmp_path / "out.pptx").exists()
