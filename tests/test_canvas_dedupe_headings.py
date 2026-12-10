"""The same heading written twice in a document (measured live on Bird 35B Fast, 10/12/2026, docs_session_eval s1-t3:
« 6. Sources » then « Sources », and « Conséquences pour le lecteur » both under « Perspectives » and as section 5,
same text). Structural checks only: a heading that merely shares a name keeps its place."""

from __future__ import annotations

from birds.canvas import docops, docx_out, dsl

SAME = ("Pour les décideurs publics, opérateurs et investisseurs, ces perspectives offrent des opportunités de "
        "développement économique et de transition énergétique.")  # fmt: skip


def doc(blocks):
    return {"kind": "doc", "title": "Éolien en mer", "lang": "fr", "blocks": blocks}


def test_a_section_whose_first_sub_heading_is_its_own_title():
    d = doc([{"id": "b1", "title": "6. Sources", "parts": [{"t": "heading", "text": "Sources", "level": 2},
                                                            {"t": "text", "text": "Trois sources."}]}])  # fmt: skip
    assert docops.dedupe_headings(d)
    assert d["blocks"][0]["parts"] == [{"t": "text", "text": "Trois sources."}]


def test_a_sub_part_copied_as_a_section_goes_from_the_other_section():
    d = doc([
        {"id": "b4", "title": "Perspectives", "parts": [
            {"t": "list", "items": ["Technologiques : des éoliennes plus grandes."]},
            {"t": "heading", "text": "Conséquences pour le lecteur", "level": 3},
            {"t": "text", "text": SAME}]},
        {"id": "b5", "title": "Conséquences pour le lecteur", "parts": [{"t": "text", "text": SAME}]},
    ])  # fmt: skip
    assert docops.dedupe_headings(d)
    assert [p["t"] for p in d["blocks"][0]["parts"]] == ["list"]
    assert d["blocks"][1]["parts"] == [{"t": "text", "text": SAME}]


def test_a_sub_heading_that_only_shares_the_name_stays():
    d = doc([
        {"id": "b1", "title": "Contexte", "parts": [
            {"t": "text", "text": "Le marché croît."},
            {"t": "heading", "text": "Exemple concret", "level": 3},
            {"t": "text", "text": "Le parc de Fécamp produit depuis 2024."}]},
        {"id": "b2", "title": "Exemple concret", "parts": [{"t": "text", "text": "Alpha Ventus en Allemagne, 2010."}]},
    ])  # fmt: skip
    assert docops.dedupe_headings(d) == []
    assert len(d["blocks"][0]["parts"]) == 3


def test_a_new_document_loses_the_sub_heading_named_like_a_section_but_keeps_its_text():
    d = doc([
        {"id": "b1", "title": "Introduction", "parts": [
            {"t": "text", "text": "L'éolien en mer progresse."},
            {"t": "heading", "text": "Conclusion", "level": 3},
            {"t": "text", "text": "La suite du rapport détaille les parcs."}]},
        {"id": "b8", "title": "8. Conclusion", "parts": [{"t": "text", "text": "Une filière en croissance."}]},
    ])  # fmt: skip
    assert docops.dedupe_headings(dsl.clone(d)) == []  # an edit keeps it (the person may have written it)
    assert docops.dedupe_headings(d, new=True)
    assert [p["t"] for p in d["blocks"][0]["parts"]] == ["text", "text"]


def test_the_guard_of_an_edit_removes_the_copy():
    base = doc([{"id": "b4", "title": "Perspectives", "parts": [{"t": "text", "text": "Des éoliennes plus grandes."}]}])
    new = doc([
        {"id": "b4", "title": "Perspectives", "parts": [
            {"t": "text", "text": "Des éoliennes plus grandes."},
            {"t": "heading", "text": "Conséquences pour le lecteur", "level": 3},
            {"t": "text", "text": SAME}]},
        {"id": "b5", "title": "Conséquences pour le lecteur", "parts": [{"t": "text", "text": SAME}]},
    ])  # fmt: skip
    g = docops.guard(base, new, "Ajoute une section sur les conséquences pour le lecteur")
    assert [p["t"] for p in g.doc["blocks"][0]["parts"]] == ["text"]
    assert any("copied" in r for r in g.repaired)


def test_the_docx_says_sources_once_under_a_sources_section(tmp_path):
    from docx import Document

    d = dsl.validate(doc([
        {"id": "b1", "title": "Introduction", "parts": [{"t": "text", "text": "L'éolien en mer progresse [^1]."}]},
        {"id": "b2", "title": "Sources", "parts": [{"t": "text", "text": "Le document s'appuie sur une source."}]},
    ]))  # fmt: skip
    d["footnotes"] = [{"n": 1, "text": "Éolienne en mer — Wikipédia", "url": "https://fr.wikipedia.org/wiki/Eolienne"}]
    out = tmp_path / "d.docx"
    docx_out.build(out, d, [])
    heads = [p.text for p in Document(str(out)).paragraphs if p.style.name.startswith("Heading")]
    assert sum(h.split(". ", 1)[-1].strip().lower() == "sources" for h in heads) == 1, heads


GROWS = "La production croît chaque année avec les nouveaux parcs."


def test_a_restyle_puts_the_sections_it_added_back_as_sub_parts():
    """« Passe tout le document dans un ton plus formel » (live s1-t3): the sub-headings of a section came back as
    new sections; they are put back under it, and a second copy of a section goes."""
    text = "La capacité installée progresse selon les sources officielles du ministère."
    enjeux = {"id": "b2", "title": "Enjeux", "parts": [{"t": "text", "text": "Des enjeux techniques et sociaux."}]}
    base = doc([{"id": "b1", "title": "État des lieux", "parts": [
        {"t": "text", "text": text}, {"t": "heading", "text": "Production", "level": 3},
        {"t": "text", "text": GROWS}]}, enjeux])  # fmt: skip
    new = doc([{"id": "b1", "title": "État des lieux", "parts": [{"t": "text", "text": text}]},
               {"id": "b6", "title": "Production", "parts": [{"t": "text", "text": GROWS}]}, dict(enjeux),
               {"id": "b7", "title": "Production", "parts": [{"t": "text", "text": GROWS}]}])  # fmt: skip
    g = docops.guard(base, new, "Passe tout le document dans un ton plus formel.")
    assert [b["id"] for b in g.doc["blocks"]] == ["b1", "b2"]
    assert [p["t"] for p in g.doc["blocks"][0]["parts"]] == ["text", "heading", "text"]
    assert sum(p.get("text") == "Production" for b in g.doc["blocks"] for p in b["parts"]) == 1
    asked = docops.guard(base, new, "Ajoute une section Production")  # a section asked for stays one
    assert "b6" in [b["id"] for b in asked.doc["blocks"]]
