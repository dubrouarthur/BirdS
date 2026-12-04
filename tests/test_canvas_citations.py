"""Numbered sources of a deck or a document (``birds/canvas/citations.py``): the hook a research step plugs into."""

from birds.canvas import citations

READ = [{"n": 4, "url": "https://www.insee.fr/a", "title": "Insee, emploi", "domain": "insee.fr"},
        {"n": 7, "url": "https://ec.europa.eu/b", "title": "Eurostat", "domain": "ec.europa.eu"},
        {"n": 9, "url": "https://x.org/c", "title": "Jamais cité", "domain": "x.org"}]  # fmt: skip


def test_a_deck_numbers_its_sources_by_first_citation_and_ends_with_a_sources_slide():
    doc = {"kind": "deck", "blocks": [
        {"id": "b1", "title": "Emploi", "parts": [{"t": "list", "items": ["7,3 % en 2024 [7]", "Hausse [4] [12]"]}]},
        {"id": "b2", "title": "Suite", "parts": [{"t": "text", "text": "Comme vu [7]."}]},
    ]}  # fmt: skip
    cited = citations.attach(doc, READ)
    assert [(s["n"], s["title"]) for s in cited] == [(1, "Eurostat"), (2, "Insee, emploi")]
    assert doc["blocks"][0]["parts"][0]["items"] == ["7,3 % en 2024 [1]", "Hausse [2]"]  # [12]: nobody read it
    # a slide citing one source only: the chip folds into its footer line (block.cite), no « [1] » in the text
    assert doc["blocks"][1]["parts"][0]["text"] == "Comme vu." and doc["blocks"][1]["cite"] == [1]
    assert doc["blocks"][-1]["title"] == "Sources" and doc["blocks"][-1]["role"] == "sources"
    # the Sources slide: title — site, numbered by the list, never a raw address (the links live in doc.sources)
    assert doc["blocks"][-1]["parts"][0] == {"t": "list", "ordered": True,
                                             "items": ["Eurostat — ec.europa.eu", "Insee, emploi — insee.fr"]}  # fmt: skip
    assert [(x["n"], x["url"]) for x in doc["sources"]] == [(1, "https://ec.europa.eu/b"), (2, "https://www.insee.fr/a")]


def test_a_document_gets_footnote_calls_and_its_notes():
    doc = {"kind": "doc", "blocks": [{"id": "b1", "title": "A", "parts": [{"t": "text", "text": "Un fait [4]."}]}]}
    cited = citations.attach(doc, READ)
    assert doc["blocks"][0]["parts"][0]["text"] == "Un fait[^1]."
    assert doc["footnotes"] == [{"n": "1", "text": "Insee, emploi — insee.fr", "url": "https://www.insee.fr/a"}]
    assert len(cited) == 1 and "Sources" not in [b["title"] for b in doc["blocks"]]
