"""A list paragraph keeps one bullet: the mark the file map shows is Word's, not text (audit 16/12/2026, DOC-4)."""

import io

from docx import Document

from birds.canvas import officemap


def _doc():
    doc = Document()
    doc.add_paragraph("Points clés")
    doc.add_paragraph("Ouverture de l'agence de Nantes.", style="List Bullet")
    doc.add_paragraph("Premier jalon.", style="List Number")
    doc.add_paragraph("- tiret voulu", style="List Bullet")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _texts(data):
    return [p.text for p in Document(io.BytesIO(data)).paragraphs]


def test_set_text_does_not_store_the_bullet_the_map_shows():
    shown = {item["id"]: item for item in officemap.items_of(_doc(), "r.docx")[1]}
    assert shown["p2"]["marker"] == "• " and shown["p3"]["marker"] == "1. "
    out, log = officemap.apply(_doc(), "r.docx", [
        {"op": "set_text", "id": "p2", "text": "• Eröffnung der Niederlassung Nantes."},
        {"op": "set_text", "id": "p3", "text": "1. Erster Meilenstein."},
        {"op": "set_text", "id": "p1", "text": "- Kernpunkte"},
    ])
    assert out is not None and not any(line.startswith("refused") for line in log)
    texts = _texts(out)
    assert texts[1] == "Eröffnung der Niederlassung Nantes."
    assert texts[2] == "Erster Meilenstein."
    assert texts[0] == "- Kernpunkte"  # not a list paragraph: the text is the person's
    assert Document(io.BytesIO(out)).paragraphs[1].style.name == "List Bullet"


def test_a_mark_already_in_the_text_is_kept():
    out, _ = officemap.apply(_doc(), "r.docx", [{"op": "set_text", "id": "p4", "text": "- gewollter Strich"}])
    assert _texts(out)[3] == "- gewollter Strich"
