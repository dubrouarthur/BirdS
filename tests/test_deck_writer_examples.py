"""Exercise the actual make_deck examples and bibliographies in editable presentations."""

import ast
import json

import pytest
from PIL import Image
from pptx import Presentation

from birds.canvas import birddeck
from birds.harness import deckcode, deckrender


def test_every_make_deck_example_accepts_its_own_arguments_and_exports(tmp_path):
    description = deckcode.schema()["function"]["description"]
    block = description.split("from birddeck import Deck\n", 1)[1].split("\nd.save()\n", 1)[0] + "\nd.save()"
    assert not deckcode.check("from birddeck import Deck\n" + block)
    pictures = []
    for n, colour in enumerate(("green", "blue"), 1):
        image = f"img{n}"
        Image.new("RGB", (450, 340), colour).save(tmp_path / f"{image}.png")
        pictures.append({"id": image, "file": f"{image}.png"})
    (tmp_path / "images.json").write_text(json.dumps(pictures))
    # Bind the one example variable, title. The remaining values are literals straight from the tool.
    deck = None
    for stmt in ast.parse(block).body:
        call = stmt.value
        title = f"Mobilité et transports du secteur {stmt.lineno}"
        args = [title if isinstance(a, ast.Name) and a.id == "title" else ast.literal_eval(a) for a in call.args]
        kwargs = {k.arg: ast.literal_eval(k.value) for k in call.keywords}
        if isinstance(stmt, ast.Assign):
            assert call.func.id == "Deck" and deck is None
            deck = birddeck.Deck(*args, **kwargs, folder=str(tmp_path))
        else:
            assert call.func.value.id == "d" and not call.func.attr.startswith("_")
            getattr(deck, call.func.attr)(*args, **kwargs)
    manifest = json.loads((tmp_path / "deck.json").read_text())
    path = tmp_path / "out.pptx"
    assert len(Presentation(path).slides) == len(manifest["slides"]) >= 20
    assert not deckcode.package_problems(path.read_bytes())
    assert not deckrender.check(path.read_bytes(), manifest, [], suggestions=[])


def _transport(folder, count, detailed):
    deck = birddeck.Deck("Les mobilités en Provence", theme="tide", folder=str(folder))
    deck.cover()
    for n in range(1, count + 1):
        title = ("Mobilité urbaine et transition énergétique, dossier documentaire sur les transports collectifs"
                 if detailed else "Mobilité")
        root = ("https://example.org/observatoire-de-la-mobilite/transports-collectifs/parcs-relais/plans-et-bilans/"
                if detailed else "https://example.org/")
        deck.source(n, f"{title} · tome {n}", f"{root}{n}/")
    for n in range(1, count + 1, 3):
        deck.timeline(f"Évolution des dessertes du secteur {n}",
                      [("1963", "Premier itinéraire"), ("2019", "Ligne express")],
                      source=list(range(n, min(n + 3, count + 1))), notes="Vérifier le périmètre.")
    return deck


@pytest.mark.parametrize("count,detailed", [(19, False), (12, True)])
def test_source_pages_preserve_every_title_and_address_in_order(tmp_path, count, detailed):
    deck = _transport(tmp_path, count, detailed)
    deck.save()
    manifest = json.loads((tmp_path / "deck.json").read_text())
    path = tmp_path / "out.pptx"
    assert not deckrender.check(path.read_bytes(), manifest, [], suggestions=[])
    source_pages = [s for s in manifest["slides"] if s["layout"] == "sources"]
    assert len(source_pages) >= 2 and all(s.get("continuation") for s in source_pages[1:])
    pages = list(Presentation(path).slides)[-len(source_pages):]
    entries = [p.text for slide in pages for s in slide.shapes if s.has_text_frame
               for p in s.text_frame.paragraphs if p.text.startswith("[")]
    assert entries == [f"[{n}] {src['title']} — {src['url']}" for n, src in deck.sources.items()]


@pytest.mark.parametrize("index", [True, False])
def test_long_titles_leave_the_last_source_visible_and_complete_in_notes(tmp_path, index):
    deck = _transport(tmp_path, 3, True)
    deck.save(sources_slide=index)
    slides = Presentation(tmp_path / "out.pptx").slides
    assert len(slides) == (3 if index else 2)
    text = " ".join(s.text for s in slides[1].shapes if s.has_text_frame)
    notes = slides[1].notes_slide.notes_text_frame.text
    assert "Vérifier le périmètre." in notes
    for n, src in deck.sources.items():
        assert f"[{n}]" in text
        assert src["title"] in notes and src["url"] in notes


@pytest.mark.parametrize("version,heading,title", [
    (10, "La flatterie a un prix", "La flatterie a un prix"),
    (10, "", "Jean de La Fontaine, Fables"),
    (9, "La flatterie a un prix", "Jean de La Fontaine, Fables"),
])
def test_quoted_author_does_not_replace_an_explicit_heading_in_new_decks(tmp_path, monkeypatch, version, heading, title):
    monkeypatch.setattr(birddeck, "ART_VERSION", version)
    deck = birddeck.Deck("Le Corbeau et le Renard", folder=str(tmp_path))
    deck.cover()
    deck.quote("Tout flatteur vit aux dépens de celui qui l’écoute.", "Jean de La Fontaine", role="Fables",
               title=heading)
    deck.save()
    slide = Presentation(tmp_path / "out.pptx").slides[1]
    assert slide.shapes.title.text == title
    assert [s.text for s in slide.shapes if s.has_text_frame].count("Jean de La Fontaine, Fables") == 1
    if version == 10 and heading:
        assert "Jean de La Fontaine, Fables" in slide.notes_slide.notes_text_frame.text
