"""Decks and documents audit (04/12/2026, docs/measures/deck-quality-2026-12-04.md): citations as chips and a
structured Sources slide, a fact said once, key figures only for real figures, no prompt echo, a picture of the
subject or none, clean credits, every part in the .docx with real footnotes, linked sources in the .pptx."""

import io
import zipfile

import pytest

from birds.canvas import citations, dsl, images, layouts, progressive
from birds.harness import crew_checks as cc
from birds.harness import office, router

WIKI = [{"n": 1, "url": "https://fr.wikipedia.org/wiki/Boulogne_(rivi%C3%A8re)",
         "title": "Boulogne (rivière) — Wikipédia", "domain": "fr.wikipedia.org", "licence": "CC BY-SA 4.0"},
        {"n": 2, "url": "https://www.wikidata.org/wiki/Q1", "title": "Boulogne", "domain": "wikidata.org",
         "licence": "CC0"}]  # fmt: skip


def _deck(*blocks):
    return {"kind": "deck", "lang": "fr", "title": "Boulogne", "blocks": list(blocks)}


# ------------------------------------------------------------------ citations


def test_one_source_per_slide_folds_into_the_footer_and_the_sources_slide_has_no_raw_address():
    doc = _deck({"id": "b1", "title": "Situation", "parts": [{"t": "list", "items": ["Elle alimente le lac [1]",
                                                                                     "Elle coule vers l'ouest [2]"]}]})  # fmt: skip
    citations.attach(doc, WIKI)
    b = doc["blocks"][0]
    assert b["cite"] == [1] and b["parts"][0]["items"] == ["Elle alimente le lac", "Elle coule vers l'ouest"]
    src = doc["blocks"][-1]
    assert citations.is_sources(src) and "http" not in " ".join(src["parts"][0]["items"])
    # Wikidata folds into its Wikipédia page: one source, the site says both
    assert len(doc["sources"]) == 1 and doc["sources"][0]["site"] == "Wikipédia · Wikidata"
    assert doc["sources"][0]["title"] == "Boulogne (rivière)"


def test_empty_and_repeated_markers_go():
    doc = _deck({"id": "b1", "title": "A", "parts": [{"t": "list", "items": ["Un fait [ ] [1] [1]", "Autre [x]"]}]},
                {"id": "b2", "title": "B", "parts": [{"t": "list", "items": ["Encore [1]"]}]})  # fmt: skip
    citations.attach(doc, WIKI[:1])
    text = " ".join(" ".join(p.get("items") or []) for b in doc["blocks"] for p in b["parts"])
    assert "[ ]" not in text and "[1] [1]" not in text


def test_validate_keeps_role_cite_and_sources():
    doc = _deck({"id": "b1", "title": "A", "cite": [1], "parts": [{"t": "text", "text": "Un fait."}]},
                {"id": "b2", "title": "Sources", "role": "sources", "parts": [{"t": "list", "items": ["Boulogne"]}]})
    doc["sources"] = [{"n": 1, "title": "Boulogne", "site": "Wikipédia", "url": "https://fr.wikipedia.org/wiki/B"},
                      {"n": 2, "title": "Bad", "url": "javascript:alert(1)"}]  # fmt: skip
    out = dsl.validate(doc)
    assert out["blocks"][0]["cite"] == [1] and out["blocks"][1]["role"] == "sources"
    # an address that is not http(s) never reaches a link: the source stays, its link goes
    assert [(x["n"], bool(x["url"])) for x in out["sources"]] == [(1, True), (2, False)]


def test_inline_runs_read_a_citation_after_a_word_or_a_full_stop():
    runs = office.inline_runs("Un fait [2] et la fin.[3]")
    assert ("cite", "2") in runs and ("cite", "3") in runs
    assert office.plain("Un fait [2]") == "Un fait [2]"
    assert not [r for r in office.inline_runs("[1](https://x.org)") if r[0] == "cite"]  # a Markdown link stays a link


# ------------------------------------------------------------------ key figures


@pytest.mark.parametrize("item,ok", [
    ({"value": "1 895 k€", "label": "Chiffre d'affaires"}, True),
    ({"value": "1789", "label": "Prise de la Bastille"}, False),  # a year is a date, not a key figure
    ({"value": "1", "label": "Elle alimente le lac [ ]"}, False),  # a citation read as a figure
    ({"value": "France", "label": "Pays"}, False),
])  # fmt: skip
def test_a_key_figure_is_a_real_figure(item, ok):
    assert dsl.figure_ok(item) is ok


def test_settle_kpi_turns_the_rest_into_points_and_keeps_their_markers():
    parts = dsl.settle_kpi({"t": "kpi", "items": [{"value": "42 %", "label": "Part [1]"},
                                                  {"value": "France", "label": "Pays [1]"},
                                                  {"value": "1789", "label": "année de la prise"}]})  # fmt: skip
    assert parts[0]["t"] == "kpi" and [k["value"] for k in parts[0]["items"]] == ["42 %"]
    assert parts[1] == {"t": "list", "ordered": False, "items": ["Pays : France [1]", "1789 : année de la prise"]}
    assert not any("[ ]" in x for x in parts[1]["items"])


def test_derived_figures_count_as_figures_of_the_request():
    ask = "| Trimestre | CA (k€) |\n|---|---|\n| T1 | 412 |\n| T2 | 455 |\n| T3 | 498 |\n| T4 | 530 |"
    got = cc.derived_figures(ask)
    assert 1895 in got and 473.75 in got and any(abs(x - 28.6) < 0.1 for x in got)  # sum, mean, growth %


# ------------------------------------------------------------------ the text of a slide


def test_an_instruction_or_a_plan_intent_never_reaches_the_page():
    grams = progressive.prompt_grams("fr")
    intents = {"montrer l'appartenance au bassin de la loire"}
    block = {"parts": [{"t": "list", "items": ["Montrer l'appartenance au bassin de la Loire",
                                               "La Boulogne se jette dans le lac de Grand-Lieu [1]"]}]}  # fmt: skip
    assert progressive.drop_echo(block, intents, grams) == 1
    assert block["parts"][0]["items"] == ["La Boulogne se jette dans le lac de Grand-Lieu [1]"]


def test_a_fact_is_said_once_on_the_slide_that_speaks_of_it():
    fact = "Elle est située dans les départements de la Loire-Atlantique et de la Vendée"
    doc = _deck({"id": "b1", "title": "Présentation", "parts": [{"t": "list", "items": [fact, "Une rivière"]}]},
                {"id": "b2", "title": "Situation", "parts": [{"t": "list", "items": [fact + " [1]"]}]},
                {"id": "b3", "title": "Chiffres", "parts": [{"t": "list", "items": [
                    "Le chiffre d'affaires passe de 412 à 530 k€", "Chiffre d'affaires annuel de 1 895 k€"]}]})  # fmt: skip
    assert progressive.dedupe_across(doc) == 1
    assert doc["blocks"][0]["parts"][0]["items"] == ["Une rivière"]
    assert doc["blocks"][1]["parts"][0]["items"] == [fact + " [1]"]
    assert len(doc["blocks"][2]["parts"][0]["items"]) == 2  # another figure is another fact


def test_each_half_of_a_split_slide_has_its_own_title():
    steps = {"t": "steps", "items": [{"title": "Source", "text": "Vendée"}, {"title": "Lac", "text": "Grand-Lieu"}]}
    doc = _deck({"id": "b1", "title": "Bassin de la Loire", "parts": [{"t": "list", "items": ["Un", "Deux"]}, steps]})
    layouts.split(doc)
    titles = [b["title"] for b in doc["blocks"]]
    assert len(titles) >= 2 and len(set(titles)) == len(titles)


# ------------------------------------------------------------------ pictures


def test_a_picture_of_a_namesake_is_refused():
    terms = images.subject_terms({"title": "Boulogne (rivière)", "description": "cours d'eau français"},
                                 lines=["Elle alimente le lac de Grand-Lieu en Vendée"])  # fmt: skip
    assert not images.on_subject("Boulogne-sur-Mer, le port", terms)
    assert not images.on_subject("The Hotel Christol, Boulogne Art, France", terms)
    assert not images.on_subject("Eutrophisation d'un lac", terms)
    assert images.on_subject("Boulogne river near Grand-Lieu", terms)


def test_a_credit_is_short_and_whole():
    raw = "Lac_de_Grand-Lieu.jpg: Pymouss derivative work: F. Lamiot (talk) — CC BY-SA 3.0 — Wikimedia via Openverse"
    assert images.tidy_credit(raw) == "Pymouss, F. Lamiot — CC BY-SA 3.0 — Wikimedia Commons"


# ------------------------------------------------------------------ pasted text is content


def test_text_pasted_after_a_partir_de_ce_texte_is_content():
    ask = "Fais une présentation à partir de ce texte : il faut ajouter des outils et modifier les réunions."
    assert router.own_words(ask) == "Fais une présentation à partir de ce texte"
    assert router.own_words("ajoute une diapo sur les outils") is None


# ------------------------------------------------------------------ exports


def _docx(doc):
    from birds.canvas import docx_out

    buf = io.BytesIO()
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "a.docx"
        stats = docx_out.build(path, doc, [])
        buf.write(path.read_bytes())
    return stats, zipfile.ZipFile(buf)


def test_a_document_draws_every_part_and_its_sources_are_real_footnotes():
    doc = {"kind": "doc", "lang": "fr", "title": "Télétravail", "blocks": [
        {"id": "b1", "title": "Contexte", "parts": [{"t": "text", "text": "En 2023, 22 % des salariés [1]."}]},
        {"id": "b2", "title": "Méthode", "parts": [{"t": "steps", "items": [{"title": "Négocier", "text": "un accord"}]},
                                                   {"t": "cards", "items": [{"title": "Équiper", "text": "un poste"}]},
                                                   {"t": "compare", "columns": [{"title": "Avantages", "items": ["Trajets"]},
                                                                               {"title": "Risques", "items": ["Isolement"]}]}]},
    ]}  # fmt: skip
    citations.attach(doc, [{"n": 1, "url": "https://dares.travail-emploi.gouv.fr/x", "title": "Le télétravail en 2023",
                            "domain": "dares.travail-emploi.gouv.fr"}])  # fmt: skip
    stats, z = _docx(dsl.validate(doc))
    body = z.read("word/document.xml").decode()
    for word in ("Négocier", "Équiper", "Avantages", "Isolement"):
        assert word in body
    assert "w:footnoteReference" in body and stats["footnotes"] == 1
    notes = z.read("word/footnotes.xml").decode()
    assert "Le télétravail en 2023" in notes and "w:hyperlink" in notes


def test_a_deck_export_links_its_sources_and_draws_no_card_initial():
    from pptx import Presentation

    from birds.canvas import deck_pptx

    doc = _deck({"id": "b1", "title": "Situation", "parts": [{"t": "list", "items": ["Elle alimente le lac [1]"]}]},
                {"id": "b2", "title": "Repères", "layout": "cards", "parts": [{"t": "cards", "items": [
                    {"title": "Source", "text": "Près de Vendée"}, {"title": "Embouchure", "text": "Lac"},
                    {"title": "Bassin", "text": "Loire"}]}]})  # fmt: skip
    citations.attach(doc, WIKI)
    doc = dsl.validate(doc)
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "a.pptx"
        deck_pptx.build(path, doc, [])
        prs = Presentation(str(path))
    links = [r.hyperlink.address for s in prs.slides for sh in s.shapes if sh.has_text_frame
             for p in sh.text_frame.paragraphs for r in p.runs if r.hyperlink.address]  # fmt: skip
    assert doc["sources"][0]["url"] in links  # the footer « Source : … » and the Sources slide
    cards = prs.slides[2]
    assert not [sh for sh in cards.shapes if sh.has_text_frame and len(sh.text_frame.text.strip()) == 1]


def test_a_picture_not_found_leaves_no_empty_panel_in_the_pptx():
    import tempfile
    from pathlib import Path

    from birds.canvas import deck_pptx

    doc = dsl.validate(_deck({"id": "b1", "title": "Situation", "layout": "image-right", "parts": [
        {"t": "list", "items": ["Elle est située en Loire-Atlantique et en Vendée"]},
        {"t": "image", "query": "Boulogne", "missing": True}]}))  # fmt: skip
    assert any(p.get("missing") for p in doc["blocks"][0]["parts"])  # the preview keeps « Image à ajouter »
    with tempfile.TemporaryDirectory() as d:
        drawn = deck_pptx.build(Path(d) / "a.pptx", doc, [])["layouts"]
    assert not drawn[1].startswith("image")  # the file draws the text, never a pale empty panel
